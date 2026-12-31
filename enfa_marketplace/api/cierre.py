# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Closing flow of a trip by its carrier, endpoints skeleton (Phase 2B-1, instructions-26123009). No UI here.

- Documents: evidencias (photos, PDF), the carrier's factura (PDF / XML, a file only: the financial state follows the
  Purchase Invoice, finanzas.py) and others, as rows of `Viaje.documentos` (child Documento Viaje) whose file is a
  private File attached to the trip. Upload and download go through these endpoints with an ownership check: the
  carrier reaches its own awarded trips only; another carrier → 403. The standard File API stays closed to carriers
  (no permission change: a carrier has no write on Viaje, so frappe.handler.upload_file refuses).
- Closing: `cerrar_viaje` moves a delivered trip (status Entregado) to Cerrado once it has at least one evidencia and
  the incidencias answer: No, or Sí with the tree Faltante de origen / Devolución / Rechazo (Daño / Código cambiado /
  Sobrante / Otro) / Otro and a free-text detail. Cerrado keeps its Desk semantics (viaje.py validate_cierre)."""

import base64
import mimetypes
import os
from xml.etree import ElementTree

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now

from enfa_marketplace import verificacion
from enfa_marketplace.api.gastos import viaje_propio

TIPOS = ("Evidencia", "Factura", "Otro")
EXTENSIONES = {
	"Evidencia": (".pdf", ".jpg", ".jpeg", ".png"),
	"Factura": (".pdf", ".xml"),
	"Otro": (".pdf", ".jpg", ".jpeg", ".png", ".xml"),
}
MAX_BYTES = 5 * 1024 * 1024
INCIDENCIA_SI, INCIDENCIA_NO = "Sí", "No"
TIPOS_INCIDENCIA = ("Faltante de origen", "Devolución", "Rechazo", "Otro")
TIPOS_RECHAZO = ("Daño", "Código cambiado", "Sobrante", "Otro")
ESTADO_CERRABLE = "Entregado"


def _fila(d):
	return {"name": d.name, "tipo": d.tipo, "nombre_archivo": d.nombre_archivo, "nota": d.nota, "subido_en": d.subido_en}


def validar_contenido(contenido, ext):
	"""The bytes must be what the name says and must open (the P4b rule of verificacion.py): Frappe parses PDFs when
	it stores them, so a damaged or encrypted file is refused here with a 400 instead of failing later."""
	if ext == ".xml":
		try:
			ElementTree.fromstring(contenido)
		except ElementTree.ParseError:
			frappe.throw(_("El XML no es válido."))
		return
	tipo = verificacion.tipo_documento(contenido)
	esperado = {".pdf": "pdf", ".jpg": "jpg", ".jpeg": "jpg", ".png": "png"}[ext]
	if tipo != esperado:
		frappe.throw(_("El contenido del archivo no corresponde a su extensión ({0}).").format(ext))
	estado = verificacion.documento_legible(contenido, tipo)
	if estado == "cifrado":
		frappe.throw(_("El PDF está cifrado: suba uno que abra sin contraseña."))
	if estado != "ok":
		frappe.throw(_("El archivo está dañado o no se puede abrir."))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def documentos_viaje(viaje, slug=None):
	"""The trip's documents (no file URL: downloads go through descargar_documento_viaje)."""
	doc, _t = viaje_propio(viaje, slug)
	return {"viaje": doc.name, "documentos": [_fila(d) for d in (doc.get("documentos") or [])], "tipos": list(TIPOS)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def subir_documento_viaje(viaje, tipo, nombre_archivo, contenido_base64, nota=None, slug=None):
	"""Attach a private file to the carrier's own trip as a Documento Viaje row. A Factura changes no financial state."""
	doc, _t = viaje_propio(viaje, slug)
	tipo = (tipo or "").strip()
	if tipo not in TIPOS:
		frappe.throw(_("Tipo de documento no válido."))
	nombre = os.path.basename((nombre_archivo or "").strip())[:140]
	ext = os.path.splitext(nombre)[1].lower()
	if not nombre or ext not in EXTENSIONES[tipo]:
		frappe.throw(_("Archivo no permitido para {0}: use {1}.").format(tipo, ", ".join(EXTENSIONES[tipo])))
	try:
		contenido = base64.b64decode(contenido_base64 or "", validate=True)
	except Exception:
		frappe.throw(_("El contenido del archivo no es válido."))
	if not contenido:
		frappe.throw(_("El archivo está vacío."))
	if len(contenido) > MAX_BYTES:
		frappe.throw(_("El archivo supera el máximo de {0} MB.").format(MAX_BYTES // (1024 * 1024)))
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
			"nombre_archivo": nombre,
			"nota": (nota or "").strip()[:500] or None,
			"subido_por": frappe.session.user,
			"subido_en": now(),
		},
	)
	doc.flags.ignore_permissions = True
	doc.save()
	return {"ok": True, "documento": _fila(fila), "estado_financiero_transportista": doc.estado_financiero_transportista}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def descargar_documento_viaje(viaje, fila, slug=None):
	"""Send one document of the carrier's own trip; the File is read through the row, never by URL from the client."""
	doc, _t = viaje_propio(viaje, slug)
	filas = [d for d in (doc.get("documentos") or []) if d.name == fila]
	if not filas:
		frappe.throw(_("Documento no encontrado."), frappe.DoesNotExistError)
	d = filas[0]
	nombre_file = frappe.db.get_value(
		"File", {"file_url": d.archivo, "attached_to_doctype": "Viaje", "attached_to_name": doc.name}, "name"
	)
	if not nombre_file:
		frappe.throw(_("Documento no encontrado."), frappe.DoesNotExistError)
	archivo = frappe.get_doc("File", nombre_file)
	frappe.local.response.filename = d.nombre_archivo or archivo.file_name
	frappe.local.response.filecontent = archivo.get_content()
	frappe.local.response.type = "download"
	frappe.local.response.content_type = mimetypes.guess_type(d.nombre_archivo or "")[0] or "application/octet-stream"


def validar_incidencias(hubo, tipo, rechazo, detalle):
	"""The incidencias answer: No, or Sí with its tree completed. Returns the clean values."""
	hubo = (hubo or "").strip()
	if hubo not in (INCIDENCIA_SI, INCIDENCIA_NO):
		frappe.throw(_("Indique si hubo incidencias (Sí / No)."))
	if hubo == INCIDENCIA_NO:
		return {"hubo_incidencias": INCIDENCIA_NO, "incidencia_tipo": None, "incidencia_rechazo_tipo": None, "incidencia_detalle": None}
	tipo = (tipo or "").strip()
	if tipo not in TIPOS_INCIDENCIA:
		frappe.throw(_("Indique el tipo de incidencia."))
	rechazo = (rechazo or "").strip() or None
	if tipo == "Rechazo":
		if rechazo not in TIPOS_RECHAZO:
			frappe.throw(_("Indique el tipo de rechazo."))
	else:
		rechazo = None
	detalle = (detalle or "").strip()[:1000] or None
	if (tipo == "Otro" or rechazo == "Otro") and not detalle:
		frappe.throw(_("Describa la incidencia."))
	return {"hubo_incidencias": INCIDENCIA_SI, "incidencia_tipo": tipo, "incidencia_rechazo_tipo": rechazo, "incidencia_detalle": detalle}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def cerrar_viaje(viaje, hubo_incidencias, incidencia_tipo=None, incidencia_rechazo_tipo=None, incidencia_detalle=None, slug=None):
	"""Close the carrier's own delivered trip: requires at least one evidencia and the incidencias answer."""
	doc, _t = viaje_propio(viaje, slug)
	if doc.status != ESTADO_CERRABLE:
		frappe.throw(_("Solo se cierra un viaje Entregado; este viaje está {0}.").format(_(doc.status)))
	if not any(d.tipo == "Evidencia" for d in (doc.get("documentos") or [])):
		frappe.throw(_("Suba al menos una evidencia de entrega antes de cerrar el viaje."))
	valores = validar_incidencias(hubo_incidencias, incidencia_tipo, incidencia_rechazo_tipo, incidencia_detalle)
	doc.update(valores)
	doc.cerrado_por_transportista_en = now()
	doc.status = "Cerrado"
	doc.flags.ignore_permissions = True
	doc.save()
	return {"ok": True, "viaje": doc.name, "status": doc.status, "fecha_cierre": str(doc.fecha_cierre), **valores}
