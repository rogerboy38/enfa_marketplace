# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Closing flow of a trip by its carrier, endpoints skeleton (Phase 2B-1, instructions-26123009; PR #21 review fixes
and rulings, instructions-26123010). No UI here.

- Documents: evidencias (photos, PDF), the carrier's factura (PDF / XML, a file only: the financial state follows the
  Purchase Invoice, finanzas.py) and others, as rows of `Viaje.documentos` (child Documento Viaje) whose file is a
  private File attached to the trip. Upload and download go through these endpoints with an ownership check: the
  carrier reaches its own awarded trips only; another carrier → 403. D4: the file name is sanitised before it is
  stored (no path, no HTML, no URL-breaking characters) and each row links its exact File (`archivo_file`), so a
  download never searches by URL: two rows with the same bytes, on the same trip or on another, each reach their own
  File. Frappe's `upload_file` still refuses carriers (no write on Viaje); a File insert through `frappe.client.insert`
  is not blocked by Frappe for signed-in users (older than this PR; ticket in spec 16.7).
- Closing: `cerrar_viaje` moves a delivered trip (status Entregado) to Cerrado once it has at least one evidencia and
  the incidencias answer: No, or Sí with the tree Faltante de origen / Devolución / Rechazo (Daño / Código cambiado /
  Sobrante / Otro) / Otro. Ruling 3 (option C): the free-text `incidencia_detalle` is required only for Otro (top level
  or under Rechazo); `incidencia_comentario` is optional and always kept, with or without incidencias. Ruling 4: the
  closer is recorded in `cerrado_por`; `cerrado_por_transportista_en` is stamped only when a carrier closes (a System
  Manager closing by slug leaves it empty and gets a timeline note); after Cerrado or Cancelado the carrier only reads
  and downloads. Cerrado keeps its Desk semantics (viaje.py validate_cierre)."""

import base64
import mimetypes
import os
import re
from xml.etree import ElementTree

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cstr, now

from enfa_marketplace import verificacion
from enfa_marketplace.api.gastos import anotar_correccion, es_staff, verificar_editable, viaje_propio
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos
from enfa_marketplace.gastos import texto

TIPOS = ("Evidencia", "Factura", "Otro")
EXTENSIONES = {
	"Evidencia": (".pdf", ".jpg", ".jpeg", ".png"),
	"Factura": (".pdf", ".xml"),
	"Otro": (".pdf", ".jpg", ".jpeg", ".png", ".xml"),
}
MAX_BYTES = 5 * 1024 * 1024
MAX_NOMBRE = 140  # characters: File.file_name and Documento Viaje.nombre_archivo are varchar(140)
MAX_NOMBRE_BYTES = 200  # bytes: the disk allows 255 and Frappe appends a 6-character hash on a name collision (N3)
MAX_DOCUMENTOS = 30  # rows per trip (instructions-26123102): a dozen delivery photos, the facturas and a few others, 5 MB each
INCIDENCIA_SI, INCIDENCIA_NO = "Sí", "No"
TIPOS_INCIDENCIA = ("Faltante de origen", "Devolución", "Rechazo", "Otro")
TIPOS_RECHAZO = ("Daño", "Código cambiado", "Sobrante", "Otro")
ESTADO_CERRABLE = "Entregado"
CAMPO_FILE = "archivo_file"
_ETIQUETAS_HTML = re.compile(r"<[^>]*>")
_PROHIBIDOS = re.compile(r"[<>&\"'`\x00-\x1f\x7f]")
_SEPARADORES = re.compile(r"[/\\%?#:*|]")


def _fila(d):
	return {"name": d.name, "tipo": d.tipo, "nombre_archivo": d.nombre_archivo, "nota": d.nota, "subido_en": d.subido_en}


def nombre_seguro(nombre):
	"""D4: a file name the row, the disk and a page can carry. Backslashes become slashes and only the last path
	segment stays; HTML tags, HTML-significant and control characters are removed; URL-breaking characters become
	`_`; spaces collapse; the extension is lower-cased and the stem is cut so the name fits MAX_NOMBRE characters and
	MAX_NOMBRE_BYTES bytes (N3: long accented or emoji names are truncated by bytes, never a 500 from the disk); an
	empty stem becomes "documento". Returns "" when nothing usable remains (no extension)."""
	nombre = _ETIQUETAS_HTML.sub("", cstr(nombre or "").replace("\\", "/").strip())
	nombre = os.path.basename(nombre)
	nombre = _SEPARADORES.sub("_", _PROHIBIDOS.sub("", nombre))
	nombre = re.sub(r"\s+", " ", nombre).strip()
	raiz, punto, ext = nombre.rpartition(".")  # not splitext: ".pdf" alone must keep its extension
	ext = ext.strip().lower()
	if not punto or not re.fullmatch(r"[a-z0-9]{1,10}", ext):
		return ""
	raiz = (raiz.strip(" ._") or "documento")[: MAX_NOMBRE - len(ext) - 1]
	while len(raiz.encode("utf-8")) > MAX_NOMBRE_BYTES - len(ext) - 1:
		raiz = raiz[:-1]
	return (raiz.strip(" ._") or "documento") + "." + ext


def validar_contenido(contenido, ext):
	"""The bytes must be what the name says and must open (the P4b rule of verificacion.py): Frappe parses PDFs when
	it stores them, so a damaged or encrypted file is refused here with a 400 instead of failing later."""
	if ext == ".xml":
		try:
			ElementTree.fromstring(contenido)
		except ElementTree.ParseError:
			frappe.throw(_("El XML no es válido."), DatosInvalidos)
		return
	tipo = verificacion.tipo_documento(contenido)
	esperado = {".pdf": "pdf", ".jpg": "jpg", ".jpeg": "jpg", ".png": "png"}[ext]
	if tipo != esperado:
		frappe.throw(_("El contenido del archivo no corresponde a su extensión ({0}).").format(ext), DatosInvalidos)
	estado = verificacion.documento_legible(contenido, tipo)
	if estado == "cifrado":
		frappe.throw(_("El PDF está cifrado: suba uno que abra sin contraseña."), DatosInvalidos)
	if estado != "ok":
		frappe.throw(_("El archivo está dañado o no se puede abrir."), DatosInvalidos)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def documentos_viaje(viaje, slug=None):
	"""The trip's documents (no file URL: downloads go through descargar_documento_viaje)."""
	doc, _t = viaje_propio(viaje, slug)
	return {
		"viaje": doc.name,
		"status": doc.status,
		"editable": doc.status not in ("Cerrado", "Cancelado"),
		"documentos": [_fila(d) for d in (doc.get("documentos") or [])],
		"tipos": list(TIPOS),
		"extensiones": {t: list(e) for t, e in EXTENSIONES.items()},
		"max_mb": MAX_BYTES // (1024 * 1024),
		"maximo": MAX_DOCUMENTOS,
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def subir_documento_viaje(viaje, tipo, nombre_archivo, contenido_base64, nota=None, slug=None):
	"""Attach a private file to the carrier's own trip as a Documento Viaje row linked to its exact File. A Factura
	changes no financial state. Cerrado / Cancelado: carrier 400, staff with a note (Ruling 4). MAX_DOCUMENTOS rows per
	trip (instructions-26123102): the next upload → 400."""
	doc, _t = viaje_propio(viaje, slug)
	correccion = verificar_editable(doc, "agregar documentos")
	if len(doc.get("documentos") or []) >= MAX_DOCUMENTOS:
		frappe.throw(_("Este viaje ya tiene el máximo de {0} documentos.").format(MAX_DOCUMENTOS), DatosInvalidos)
	tipo = texto(tipo, 20, "tipo") or ""
	if tipo not in TIPOS:
		frappe.throw(_("Tipo de documento no válido."), DatosInvalidos)
	nota = texto(nota, 500, "nota")
	nombre = nombre_seguro(texto(nombre_archivo, 1000, "nombre del archivo"))
	ext = os.path.splitext(nombre)[1].lower()
	if not nombre or ext not in EXTENSIONES[tipo]:
		frappe.throw(_("Archivo no permitido para {0}: use {1}.").format(tipo, ", ".join(EXTENSIONES[tipo])), DatosInvalidos)
	if contenido_base64 is not None and not isinstance(contenido_base64, str):
		frappe.throw(_("El contenido del archivo no es válido."), DatosInvalidos)
	try:
		contenido = base64.b64decode(contenido_base64 or "", validate=True)
	except Exception:
		frappe.throw(_("El contenido del archivo no es válido."), DatosInvalidos)
	if not contenido:
		frappe.throw(_("El archivo está vacío."), DatosInvalidos)
	if len(contenido) > MAX_BYTES:
		frappe.throw(_("El archivo supera el máximo de {0} MB.").format(MAX_BYTES // (1024 * 1024)), DatosInvalidos)
	validar_contenido(contenido, ext)
	archivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": nombre,
			"is_private": 1,
			"content": contenido,
			"attached_to_doctype": "Viaje",
			"attached_to_name": doc.name,
		}
	).insert(ignore_permissions=True)
	fila = doc.append(
		"documentos",
		{
			"tipo": tipo,
			"archivo": archivo.file_url,
			CAMPO_FILE: archivo.name,
			"nombre_archivo": nombre,
			"nota": nota,
			"subido_por": frappe.session.user,
			"subido_en": now(),
		},
	)
	doc.flags.ignore_permissions = True
	doc.save()
	if correccion:
		anotar_correccion(doc, _("Documento agregado"))
	return {"ok": True, "documento": _fila(fila), "estado_financiero_transportista": doc.estado_financiero_transportista}


def _archivo_de_fila(doc, d):
	"""The File of a Documento Viaje row: its exact link (D4), or, for a row written before the link existed, the
	File attached to this trip at the row's URL. Always verified to be attached to this trip."""
	archivo = None
	if d.get(CAMPO_FILE) and frappe.db.exists("File", d.get(CAMPO_FILE)):
		archivo = frappe.get_doc("File", d.get(CAMPO_FILE))
	elif d.get("archivo"):
		nombre = frappe.db.get_value(
			"File", {"file_url": d.archivo, "attached_to_doctype": "Viaje", "attached_to_name": doc.name}, "name"
		)
		archivo = frappe.get_doc("File", nombre) if nombre else None
	if not archivo or archivo.attached_to_doctype != "Viaje" or archivo.attached_to_name != doc.name:
		frappe.throw(_("Documento no encontrado."), frappe.DoesNotExistError)
	return archivo


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def descargar_documento_viaje(viaje, fila, slug=None):
	"""Send one document of the carrier's own trip; the File is read through the row's exact link, never by a URL
	from the client. Allowed after the trip is closed (Ruling 4: reads stay open)."""
	doc, _t = viaje_propio(viaje, slug)
	filas = [d for d in (doc.get("documentos") or []) if d.name == fila]
	if not filas:
		frappe.throw(_("Documento no encontrado."), frappe.DoesNotExistError)
	d = filas[0]
	archivo = _archivo_de_fila(doc, d)
	frappe.local.response.filename = d.nombre_archivo or archivo.file_name
	frappe.local.response.filecontent = archivo.get_content()
	frappe.local.response.type = "download"
	frappe.local.response.content_type = mimetypes.guess_type(d.nombre_archivo or "")[0] or "application/octet-stream"


def validar_incidencias(hubo, tipo, rechazo, detalle, comentario=None):
	"""The incidencias answer: No, or Sí with its tree completed; the detail is required only for Otro (top level or
	under Rechazo); the comment is optional and kept either way (Ruling 3). Returns the clean values."""
	hubo = texto(hubo, 10, "incidencias") or ""
	comentario = texto(comentario, 1000, "comentario")
	if hubo not in (INCIDENCIA_SI, INCIDENCIA_NO):
		frappe.throw(_("Indique si hubo incidencias (Sí / No)."), DatosInvalidos)
	if hubo == INCIDENCIA_NO:
		return {
			"hubo_incidencias": INCIDENCIA_NO,
			"incidencia_tipo": None,
			"incidencia_rechazo_tipo": None,
			"incidencia_detalle": None,
			"incidencia_comentario": comentario,
		}
	tipo = texto(tipo, 60, "tipo de incidencia") or ""
	if tipo not in TIPOS_INCIDENCIA:
		frappe.throw(_("Indique el tipo de incidencia."), DatosInvalidos)
	rechazo = texto(rechazo, 60, "tipo de rechazo")
	if tipo == "Rechazo":
		if rechazo not in TIPOS_RECHAZO:
			frappe.throw(_("Indique el tipo de rechazo."), DatosInvalidos)
	else:
		rechazo = None
	detalle = texto(detalle, 1000, "detalle")
	if (tipo == "Otro" or rechazo == "Otro") and not detalle:
		frappe.throw(_("Describa la incidencia (el detalle es obligatorio para «Otro»)."), DatosInvalidos)
	return {
		"hubo_incidencias": INCIDENCIA_SI,
		"incidencia_tipo": tipo,
		"incidencia_rechazo_tipo": rechazo,
		"incidencia_detalle": detalle,
		"incidencia_comentario": comentario,
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def cerrar_viaje(
	viaje,
	hubo_incidencias,
	incidencia_tipo=None,
	incidencia_rechazo_tipo=None,
	incidencia_detalle=None,
	incidencia_comentario=None,
	slug=None,
):
	"""Close the carrier's own delivered trip: requires at least one evidencia and the incidencias answer. Records
	who closed; a carrier's close stamps cerrado_por_transportista_en, a staff close (System Manager by slug) does
	not and leaves a timeline note (Ruling 4)."""
	doc, _t = viaje_propio(viaje, slug)
	if doc.status != ESTADO_CERRABLE:
		frappe.throw(_("Solo se cierra un viaje Entregado; este viaje está {0}.").format(_(doc.status)), DatosInvalidos)
	if not any(d.tipo == "Evidencia" for d in (doc.get("documentos") or [])):
		frappe.throw(_("Suba al menos una evidencia de entrega antes de cerrar el viaje."), DatosInvalidos)
	valores = validar_incidencias(hubo_incidencias, incidencia_tipo, incidencia_rechazo_tipo, incidencia_detalle, incidencia_comentario)
	staff = es_staff()
	doc.update(valores)
	doc.cerrado_por = frappe.session.user
	doc.cerrado_por_transportista_en = None if staff else now()
	doc.status = "Cerrado"
	doc.flags.ignore_permissions = True
	doc.save()
	if staff:
		doc.add_comment(
			"Info", _("Viaje cerrado por staff desde el panel ({0}); no cuenta como cierre del transportista.").format(frappe.session.user)
		)
	return {
		"ok": True,
		"viaje": doc.name,
		"status": doc.status,
		"fecha_cierre": str(doc.fecha_cierre),
		"cerrado_por": doc.cerrado_por,
		"cerrado_por_transportista_en": str(doc.cerrado_por_transportista_en) if doc.cerrado_por_transportista_en else None,
		**valores,
	}
