# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier verification (Landing P4b: spec 3.8, 3.5 with D6 / D9 / D10, 11; instructions-26122522, re-review fixes
instructions-26122601 and instructions-26122602).

The "Verificado" badge of the public page states that ENFA reviewed the carrier's RFC and its SICT (federal) permit.
It is available on every plan, Gratis included, and never derives from the plan (D6 / D9): the landing reads only
Supplier.custom_verificacion_estado (P2 N8). The carrier uploads two PRIVATE documents (tax certificate, permit
document), gives its RFC and permit number and sends the request; Operaciones verifies or rejects in the Desk.
The documents are private Files attached to the Supplier: never served by the landing, a snapshot or a guest
endpoint; only the badge is public. Verification is independent from the page review (aprobar never verifies,
verificar never publishes).

State machine of custom_verificacion_estado: Sin verificar → En revisión (enviar) → Verificado (verificar) or
Rechazado (rechazar); Verificado → Rechazado with a reason (revocar: the staff withdraw a verification, owner
approved). The reviewers act only on a request En revisión (a Supplier Verificado for revocar) and only on the
version they opened (the Supplier's `modified` stamp travels with the Desk call, F1). Any change to the reviewed data
(RFC, name, permit number, either document) by anyone puts it back to Sin verificar: validar_supplier
(Supplier.validate), the portal endpoints that write those fields, supplier_renombrado (a rename changes the name
without validate, F4) and the File hooks (a verification File made public, repointed, moved or deleted, F3).

The verification Files are protected on the server: whoever Frappe lets read them keeps reading (the uploading
carrier as owner, the staff), but only Operaciones / System Manager may create, change, share or delete them
(permiso_archivo, has_permission hook for File). The hook judges the row as stored and as sent (a request may move
the file out of its field in the same call) and covers any File that shares the URL or the bytes (content hash) of a
verification document: Frappe gives a second upload of the same bytes the same URL and disk file and, when any row
with that content changes is_private, moves the file and rewrites file_url / is_private on all of them directly in
the database; archivo_verificacion_cambiado then resets every Supplier whose documents share that content.

Only Operaciones / System Manager change the state fields on a Supplier save (server guard, a new Supplier included)
and a save that sets Verificado — an insert too — needs the four items and records who / when; the portal endpoints
write the state with db.set_value after their own checks. The permit type is what the carrier declares
(tipo_permiso): there is no SICT registry to check numbers against. A PDF that only restricts printing or editing
(owner password, empty user password) opens without a password and is accepted; one that needs a password to open is
refused with a clear message."""

import io
import re

import frappe
from frappe import _
from frappe.core.doctype.file.utils import decode_file_content, get_content_hash
from frappe.utils import cstr, escape_html, format_datetime, get_datetime, get_fullname, now_datetime
from PIL import Image, ImageFile
from pypdf import PasswordType, PdfReader

from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos

ROLES_REVISION = {"Operaciones", "System Manager"}
ESTADOS = ("Sin verificar", "En revisión", "Verificado", "Rechazado")
ESTADO_INICIAL = "Sin verificar"
EN_REVISION = "En revisión"
CAMPOS_DOCUMENTO = {
	"custom_constancia_fiscal": _("Constancia de situación fiscal"),
	"custom_permiso_sict_documento": _("Documento del permiso SICT"),
}
CAMPOS_ESTADO = ("custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en")
# a change to any of these, by whoever, sends the verification back to the start (spec 3.8)
CAMPOS_REVISADOS = ("tax_id", "supplier_name", "custom_permiso_sict_numero", *CAMPOS_DOCUMENTO)
# a change to any of these on a verification File is a document change (F3)
CAMPOS_ARCHIVO = ("file_url", "is_private", "attached_to_doctype", "attached_to_name", "attached_to_field")
PTYPES_LECTURA = ("read", "select")
MAX_DOCUMENTO_BYTES = 5 * 1024 * 1024
MAX_PERMISO = 60
MAX_MOTIVO = 2000
TIPOS_PERMISO = ("SICT", "Estatal", "Local")  # only SICT (federal) qualifies; the others are refused with a clear message
PRIVADO_PREFIJO = "/private/files/"
# SAT format: 3 letters (company, 12 chars) or 4 (person, 13 chars), 6 digits of date, 3-char homoclave
RFC = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$")
FIRMAS_DOCUMENTO = (("pdf", b"%PDF-"), ("jpg", b"\xff\xd8\xff"), ("png", b"\x89PNG\r\n\x1a\n"))
MENSAJE_PERMISO_SICT = "Se requiere permiso SICT (federal): los permisos estatales o locales no califican para la verificación."
MENSAJE_RFC_DISTINTO = "El RFC registrado no coincide con el que indicas; no se guardó ningún cambio. Contacta al personal de ENFA para corregirlo."
MENSAJE_DANADO = "El documento está dañado o incompleto; vuelve a exportarlo e inténtalo de nuevo."
MENSAJE_CIFRADO = "El PDF está protegido con contraseña; sube una copia sin contraseña."


# --- rules ---------------------------------------------------------------------------------------------------------


def es_staff(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(frappe.get_roles(user)) & ROLES_REVISION)


def normalizar_rfc(valor):
	"""Upper case, without spaces or hyphens (what the SAT prints with separators)."""
	return re.sub(r"[\s\-]", "", cstr(valor)).upper()


def rfc_valido(valor):
	rfc = normalizar_rfc(valor)
	return bool(rfc) and len(rfc) in (12, 13) and bool(RFC.match(rfc))


def tipo_documento(contenido):
	"""pdf / jpg / png from the file's own bytes (never the extension), or None."""
	for extension, firma in FIRMAS_DOCUMENTO:
		if contenido.startswith(firma):
			return extension
	return None


def documento_legible(contenido, extension):
	"""The bytes parse as what their signature says: "ok", "cifrado" (a PDF that needs a password to open) or "danado"
	(a PDF pypdf cannot open, an image Pillow cannot fully decode). A PDF that only restricts printing or editing
	(owner password, empty user password) opens with the empty password and is "ok". Checked before the File insert,
	so a damaged upload is a clear 400 here and never a 500 later (Frappe parses PDFs when it stores them)."""
	if extension == "pdf":
		try:
			lector = PdfReader(io.BytesIO(contenido), strict=False)
			if lector.is_encrypted:
				try:
					abierto = lector.decrypt("") != PasswordType.NOT_DECRYPTED
				except Exception:
					abierto = False
				if not abierto:
					return "cifrado"
			if len(lector.pages) < 1:
				return "danado"
			lector.pages[0].get("/Type")  # parses the first page object
			return "ok"
		except Exception:
			return "danado"
	anterior = ImageFile.LOAD_TRUNCATED_IMAGES
	ImageFile.LOAD_TRUNCATED_IMAGES = False
	try:
		with Image.open(io.BytesIO(contenido)) as imagen:
			imagen.verify()
		with Image.open(io.BytesIO(contenido)) as imagen:
			imagen.load()
		return "ok"
	except Exception:
		return "danado"
	finally:
		ImageFile.LOAD_TRUNCATED_IMAGES = anterior


def documento_privado(url):
	"""True when the stored value is a private upload (/private/files/...) whose File row exists."""
	url = cstr(url).strip()
	if not url.startswith(PRIVADO_PREFIJO) or ".." in url:
		return False
	return bool(frappe.db.exists("File", {"file_url": url, "is_private": 1}))


def faltantes(sup):
	"""The items still missing or invalid for a verification: the four of spec 3.8, in Spanish."""
	faltan = []
	if not rfc_valido(sup.get("tax_id")):
		faltan.append(_("RFC válido (12 o 13 caracteres)"))
	if not documento_privado(sup.get("custom_constancia_fiscal")):
		faltan.append(CAMPOS_DOCUMENTO["custom_constancia_fiscal"])
	if not " ".join(cstr(sup.get("custom_permiso_sict_numero")).split()):
		faltan.append(_("Número de permiso SICT"))
	if not documento_privado(sup.get("custom_permiso_sict_documento")):
		faltan.append(CAMPOS_DOCUMENTO["custom_permiso_sict_documento"])
	return faltan


def mismo_instante(a, b):
	"""Two datetimes agree; when either side lacks microseconds (a Desk value), the comparison is at second level."""
	da, db = get_datetime(a), get_datetime(b)
	if not da or not db:
		return False
	if da.microsecond and db.microsecond:
		return da == db
	return da.replace(microsecond=0) == db.replace(microsecond=0)


def es_archivo_verificacion(doc):
	return (doc.get("attached_to_doctype") == "Supplier") and (doc.get("attached_to_field") or "") in CAMPOS_DOCUMENTO


def _normal(valor):
	if valor in (None, "", 0):
		return None
	return str(valor).strip()


def _interno():
	return bool(frappe.flags.in_patch or frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.verificacion_interna)


def reiniciar(supplier):
	"""Back to Sin verificar, who / when cleared (db-level, no Supplier.validate round trip)."""
	estado = frappe.db.get_value("Supplier", supplier, "custom_verificacion_estado")
	if estado is None:
		return False  # no such Supplier (a cascade after its deletion)
	if (estado or ESTADO_INICIAL) == ESTADO_INICIAL:
		return False
	frappe.db.set_value(
		"Supplier",
		supplier,
		{"custom_verificacion_estado": ESTADO_INICIAL, "custom_verificado_por": None, "custom_verificado_en": None},
	)
	return True


# --- Supplier hooks --------------------------------------------------------------------------------------------------


def _estado(d):
	return _normal(d.get("custom_verificacion_estado")) or ESTADO_INICIAL


def validar_supplier(doc, method=None):
	"""Supplier.validate (hooks.py): (1) only Operaciones / System Manager change the verification state fields on a
	save (the portal endpoints write them with db.set_value after their own checks), a new Supplier included: it is
	compared with the initial state, so a non-staff insert cannot set the state fields (re-review 2); (2) a change to
	the reviewed data (RFC, name, permit number, either document) by anyone puts the verification back to Sin
	verificar and clears who / when; (3) a save that sets Verificado — an insert too — needs the four items and records
	who / when (re-review note, re-review 2). Patches, installs and migrates are left alone."""
	if _interno() or doc.flags.verificacion_interna:
		return
	antes = doc.get_doc_before_save()
	nuevo = antes is None
	if nuevo:
		antes = frappe._dict(custom_verificacion_estado=ESTADO_INICIAL)  # what a new Supplier is compared with
	cambio_estado = _estado(doc) != _estado(antes) or any(
		_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_ESTADO if c != "custom_verificacion_estado"
	)
	if cambio_estado and not es_staff():
		frappe.throw(_("El estado de verificación solo lo cambia Operaciones."), frappe.PermissionError)
	estado = _estado(doc)
	if not nuevo and estado != ESTADO_INICIAL and any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_REVISADOS):
		doc.custom_verificacion_estado = ESTADO_INICIAL
		doc.custom_verificado_por = None
		doc.custom_verificado_en = None
		frappe.msgprint(
			_("Cambiaron datos revisados (RFC, nombre, permiso o documentos): la verificación vuelve a «Sin verificar»."),
			indicator="orange",
		)
		return
	if estado == "Verificado" and _estado(antes) != "Verificado":
		faltan = faltantes(doc)
		if faltan:
			frappe.throw(_("No se puede verificar; falta: {0}.").format(", ".join(faltan)), DatosInvalidos)
		doc.custom_verificado_por = doc.custom_verificado_por or frappe.session.user
		doc.custom_verificado_en = doc.custom_verificado_en or now_datetime()
		doc.custom_verificacion_motivo = None


def supplier_renombrado(doc, method=None, old=None, new=None, merge=False):
	"""Supplier.after_rename (hooks.py): a rename changes the reviewed name without a validate (ERPNext writes
	supplier_name with db_set), so the verification goes back to Sin verificar here (F4)."""
	if _interno():
		return
	reiniciar(doc.name)


# --- File hooks (the verification documents) -----------------------------------------------------------------------------


CAMPOS_IDENTIDAD = ("attached_to_doctype", "attached_to_name", "attached_to_field", "file_url", "content_hash")


def _hash_contenido(doc):
	"""The content hash of a File being created from bytes: Frappe computes it after the permission check (in
	before_insert), so the hook computes it here to recognise a second upload of a verification document's bytes. Best
	effort (None when there is nothing to hash); the checks on the stored row at write / delete time are exact."""
	if doc.get("content_hash"):
		return doc.content_hash
	contenido = doc.get("content")
	if not contenido:
		return None
	try:
		if doc.get("decode") and isinstance(contenido, str):
			contenido = decode_file_content(contenido)
		return get_content_hash(contenido)
	except Exception:
		return None


def _filas(doc):
	"""The File as sent and, for an existing row, as stored: a request may send another field, document or URL than
	the stored ones (moving the file out of its field in the same call, re-review 2), so both sides are judged."""
	filas = [doc]
	if doc.get("name") and not doc.get("__islocal"):
		almacenado = frappe.db.get_value("File", doc.name, list(CAMPOS_IDENTIDAD), as_dict=True)
		if almacenado:
			filas.append(almacenado)
	return filas


def suppliers_con_documento(urls=(), hashes=()):
	"""The Suppliers with a verification document (a File row on one of the two fields) sharing any of these URLs or
	content hashes."""
	o_filtros = []
	if urls := [u for u in set(urls) if u]:
		o_filtros.append(["file_url", "in", urls])
	if hashes := [h for h in set(hashes) if h]:
		o_filtros.append(["content_hash", "in", hashes])
	if not o_filtros:
		return set()
	return set(
		frappe.get_all(
			"File",
			filters={"attached_to_doctype": "Supplier", "attached_to_field": ["in", list(CAMPOS_DOCUMENTO)]},
			or_filters=o_filtros,
			pluck="attached_to_name",
		)
	)


def toca_verificacion(doc):
	"""True when the File is a verification document as sent or as stored, or shares its URL or its bytes (content
	hash) with one: Frappe gives a second upload of the same bytes the same URL and disk file and, when any row with
	that content changes is_private, moves the file and rewrites file_url / is_private on all of them directly in the
	database (re-review 2), so a copy is as sensitive as the document itself."""
	filas = _filas(doc)
	if any(es_archivo_verificacion(f) for f in filas):
		return True
	hashes = {f.get("content_hash") for f in filas}
	if not doc.get("name") or doc.get("__islocal"):
		hashes.add(_hash_contenido(doc))
	return bool(suppliers_con_documento(urls={f.get("file_url") for f in filas}, hashes=hashes))


def permiso_archivo(doc, ptype=None, user=None, **kwargs):
	"""has_permission hook for File (hooks.py). A verification document — and any File sharing its URL or its bytes —
	keeps Frappe's read rules (the uploading carrier reads it as its owner, the staff through the Desk) but only
	Operaciones / System Manager may create, change, share or delete it, judged on the row as stored and as sent: the
	owner carrier cannot make it public, repoint its URL, move it out of its field or delete it once uploaded, nor
	through a second copy of the same bytes (F3, re-review 2). Controller hooks can only deny: True means no objection."""
	if ptype in PTYPES_LECTURA:
		return True
	if not toca_verificacion(doc):
		return True
	return es_staff(user)


def archivo_verificacion_cambiado(doc, method=None):
	"""File on_update / on_trash (hooks.py). A verification document's own row changed (made public, URL repointed,
	moved to another document or field) or deleted, whoever did it → its Supplier back to Sin verificar (F3). A File
	sharing the bytes or the URL of verification documents changed its is_private → Frappe moved the shared disk file
	and rewrote file_url / is_private on every row with that content directly in the database
	(update_existing_file_docs), so those rows changed without their own hooks: every Supplier whose documents share
	the content goes back to Sin verificar (re-review 2). Deleting such a copy leaves the disk file (Frappe keeps it
	while a row shares the content) and resets nothing. The portal's own replacement sets
	frappe.flags.verificacion_interna (its upload already reset the state)."""
	if _interno():
		return
	objetivo = set()
	if es_archivo_verificacion(doc):
		objetivo.add(doc.attached_to_name)
	if method == "on_trash":
		cambiado = True
	else:
		antes = doc.get_doc_before_save()
		if antes is None:
			return  # a new row: the Supplier save that references it resets through validar_supplier
		if es_archivo_verificacion(antes):
			objetivo.add(antes.attached_to_name)
		cambiado = any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_ARCHIVO)
		if _normal(doc.get("is_private")) != _normal(antes.get("is_private")):
			objetivo |= suppliers_con_documento(
				urls={antes.get("file_url"), doc.get("file_url")}, hashes={antes.get("content_hash"), doc.get("content_hash")}
			)
	if not cambiado:
		return
	for supplier in objetivo:
		if supplier:
			reiniciar(supplier)


# --- carrier side (called by api.landing with the Supplier already resolved) -----------------------------------------


def guardar_documento(supplier, campo, archivo):
	"""Point the Supplier field at the new private upload, send the verification back to Sin verificar (a document
	changed) and drop the previous File rows OF THIS FIELD only: the same bytes uploaded for both documents share one
	URL and one disk file (Frappe's content hash), so a URL-based delete would take the other field's row and its file
	with it (F2). The disk file stays while another row shares its content."""
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			campo: archivo.file_url,
			"custom_verificacion_estado": ESTADO_INICIAL,
			"custom_verificado_por": None,
			"custom_verificado_en": None,
		},
	)
	previos = frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": "Supplier",
			"attached_to_name": supplier,
			"attached_to_field": campo,
			"name": ["!=", archivo.name],
		},
		pluck="name",
	)
	frappe.flags.verificacion_interna = True
	try:
		for nombre in previos:
			frappe.delete_doc("File", nombre, ignore_permissions=True)
	finally:
		frappe.flags.verificacion_interna = False


def enviar(supplier, rfc, permiso, tipo_permiso=None):
	"""The carrier's request: RFC (12 / 13, SAT format), both documents uploaded, a SICT permit number. tax_id is
	stored only when empty or unchanged; a differing stored RFC stores nothing and tells the carrier to contact staff
	(the RFC may already be in fiscal use). State → En revisión; who / when / motivo cleared."""
	tipo = cstr(tipo_permiso).strip() or "SICT"
	if tipo.upper() != "SICT":
		frappe.throw(_(MENSAJE_PERMISO_SICT), DatosInvalidos)
	rfc = normalizar_rfc(rfc)
	if not rfc_valido(rfc):
		frappe.throw(_("El RFC debe tener 12 o 13 caracteres con el formato del SAT (por ejemplo ABC010101AB1)."), DatosInvalidos)
	permiso = " ".join(cstr(permiso).split()).upper()
	if not permiso:
		frappe.throw(_("Indica el número de permiso SICT."), DatosInvalidos)
	if len(permiso) > MAX_PERMISO:
		frappe.throw(_("El número de permiso supera el máximo de {0} caracteres.").format(MAX_PERMISO), DatosInvalidos)
	sup = frappe.db.get_value(
		"Supplier",
		supplier,
		["tax_id", "custom_constancia_fiscal", "custom_permiso_sict_documento", "custom_verificacion_estado"],
		as_dict=True,
	)
	for campo, etiqueta in CAMPOS_DOCUMENTO.items():
		if not documento_privado(sup.get(campo)):
			frappe.throw(_("Sube el documento: {0}.").format(etiqueta), DatosInvalidos)
	actual = normalizar_rfc(sup.tax_id)
	if actual and actual != rfc:
		frappe.throw(_(MENSAJE_RFC_DISTINTO), DatosInvalidos)
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			"tax_id": sup.tax_id if actual else rfc,
			"custom_permiso_sict_numero": permiso,
			"custom_verificacion_estado": EN_REVISION,
			"custom_verificacion_motivo": None,
			"custom_verificado_por": None,
			"custom_verificado_en": None,
		},
	)
	return resumen(supplier)


# --- staff side ----------------------------------------------------------------------------------------------------


def exigir_revisor():
	if not es_staff():
		frappe.throw(_("Solo Operaciones verifica transportistas."), frappe.PermissionError)


def _solicitud(supplier, accion, modificado, estado_requerido=EN_REVISION):
	"""The Supplier row for a reviewer action: it must exist, be in the required state (En revisión for verificar /
	rechazar, Verificado for revocar; F1) and, when the Desk sends the `modified` it displayed, be the very version
	the reviewer opened (a re-sent or changed request is refused until the form is reloaded, F1)."""
	sup = frappe.db.get_value(
		"Supplier",
		supplier,
		["name", "modified", "tax_id", "custom_constancia_fiscal", "custom_permiso_sict_numero", "custom_permiso_sict_documento", "custom_verificacion_estado"],
		as_dict=True,
	)
	if not sup:
		frappe.throw(_("Transportista no encontrado."), frappe.DoesNotExistError)
	estado = sup.custom_verificacion_estado or ESTADO_INICIAL
	if estado != estado_requerido:
		objeto = _("una solicitud En revisión") if estado_requerido == EN_REVISION else _("un transportista Verificado")
		frappe.throw(_("Solo se puede {0} {1} (estado actual: {2}).").format(accion, objeto, estado), DatosInvalidos)
	if modificado and not mismo_instante(modificado, sup.modified):
		frappe.throw(
			_("La solicitud cambió después de abrirla (última modificación {0}); recarga el formulario antes de {1}.").format(
				format_datetime(sup.modified), accion
			),
			DatosInvalidos,
		)
	return sup


def verificar(supplier, modificado=None):
	"""Operaciones / System Manager: a request En revisión, the version the reviewer opened, the four items present
	and valid → Verificado, who / when stamped, motivo cleared. Never touches the page (Pagina Transportista)."""
	exigir_revisor()
	sup = _solicitud(supplier, _("verificar"), modificado)
	faltan = faltantes(sup)
	if faltan:
		frappe.throw(_("No se puede verificar; falta: {0}.").format(", ".join(faltan)), DatosInvalidos)
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			"custom_verificacion_estado": "Verificado",
			"custom_verificacion_motivo": None,
			"custom_verificado_por": frappe.session.user,
			"custom_verificado_en": now_datetime(),
		},
	)
	return resumen(supplier)


def rechazar(supplier, motivo, modificado=None):
	"""Operaciones / System Manager: a request En revisión, the version the reviewer opened → Rechazado with a
	required reason the carrier reads in the portal."""
	exigir_revisor()
	motivo = " ".join(cstr(motivo).split())
	if not motivo:
		frappe.throw(_("Indica el motivo del rechazo."), DatosInvalidos)
	_solicitud(supplier, _("rechazar"), modificado)
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			"custom_verificacion_estado": "Rechazado",
			"custom_verificacion_motivo": motivo[:MAX_MOTIVO],
			"custom_verificado_por": None,
			"custom_verificado_en": None,
		},
	)
	return resumen(supplier)


def revocar(supplier, motivo, modificado=None):
	"""Operaciones / System Manager withdraw a verification (owner approved, instructions-26122602): a Supplier
	Verificado, on the version the reviewer opened (F1 rule) → Rechazado with a required reason the carrier reads in
	the portal and answers by fixing and re-sending through the normal path (Sin verificar would hide that a decision
	was taken). Who / when: an Info comment by the reviewer on the Supplier's timeline (no new fields, nothing to
	migrate); custom_verificado_por / _en are cleared because nothing is verified any more."""
	exigir_revisor()
	motivo = " ".join(cstr(motivo).split())[:MAX_MOTIVO]
	if not motivo:
		frappe.throw(_("Indica el motivo de la revocación."), DatosInvalidos)
	_solicitud(supplier, _("revocar"), modificado, estado_requerido="Verificado")
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			"custom_verificacion_estado": "Rechazado",
			"custom_verificacion_motivo": motivo,
			"custom_verificado_por": None,
			"custom_verificado_en": None,
		},
	)
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "Supplier",
			"reference_name": supplier,
			"comment_email": frappe.session.user,
			"comment_by": get_fullname(frappe.session.user),
			"content": _("Verificación revocada: {0}").format(escape_html(motivo)),
		}
	).insert(ignore_permissions=True)
	return resumen(supplier)


# --- portal block --------------------------------------------------------------------------------------------------


def resumen(supplier):
	"""What the portal section shows: state, reason (Rechazado only), RFC and permit number, each document's upload
	(file name and date, never the URL: the files are private) and the rules. No URL of a private file leaves here."""
	sup = frappe.db.get_value(
		"Supplier",
		supplier,
		["tax_id", "custom_permiso_sict_numero", "custom_constancia_fiscal", "custom_permiso_sict_documento",
		 "custom_verificacion_estado", "custom_verificacion_motivo", "custom_verificado_en"],
		as_dict=True,
	) or frappe._dict()
	estado = sup.get("custom_verificacion_estado") or ESTADO_INICIAL
	documentos = {}
	for campo, etiqueta in CAMPOS_DOCUMENTO.items():
		url = cstr(sup.get(campo)).strip()
		fila = None
		if documento_privado(url):
			fila = frappe.db.get_value(
				"File",
				{"attached_to_doctype": "Supplier", "attached_to_name": supplier, "attached_to_field": campo, "file_url": url, "is_private": 1},
				["file_name", "creation"],
				as_dict=True,
				order_by="creation desc",
			) or frappe.db.get_value("File", {"file_url": url, "is_private": 1}, ["file_name", "creation"], as_dict=True, order_by="creation desc")
		documentos[campo] = {
			"etiqueta": etiqueta,
			"cargado": bool(fila),
			"nombre": fila.file_name if fila else "",
			"fecha": format_datetime(fila.creation) if fila else "",
		}
	return {
		"estado": estado,
		"motivo": (sup.get("custom_verificacion_motivo") or "") if estado == "Rechazado" else "",
		"rfc": cstr(sup.get("tax_id")).strip(),
		"rfc_bloqueado": bool(cstr(sup.get("tax_id")).strip()),
		"permiso": cstr(sup.get("custom_permiso_sict_numero")).strip(),
		"verificado_en": format_datetime(sup.custom_verificado_en) if sup.get("custom_verificado_en") else "",
		"documentos": documentos,
		"tipos_permiso": list(TIPOS_PERMISO),
		"max_mb": MAX_DOCUMENTO_BYTES // (1024 * 1024),
		"max_permiso": MAX_PERMISO,
		"estados": list(ESTADOS),
	}
