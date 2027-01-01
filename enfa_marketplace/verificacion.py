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
(permiso_archivo, has_permission hook for File). Frappe derives the DISK file from pieces of a File URL — the last
segment for a move (handle_is_private_changed) or a delete (file_manager.delete_file, thumbnail_url included), the
prefix for a read — so the same file has many spellings (/private/files//x.pdf, /private/files/./x.pdf, a trailing
slash, an escape, a remote-looking URL) and an ordinary File of any user can reach a certificate through its
file_url or thumbnail_url. Hence (re-review 3): a user without Desk access (a portal carrier, Guest) never changes,
deletes or shares a File row through the API (the portal's own endpoints work with ignore_permissions); anyone may
still create a File and Desk users outside Operaciones may change theirs, unless the File touches a verification
document — attached to one of the two fields as stored or as sent, the disk file name derived from its file_url or
thumbnail_url (however spelled) or its bytes (content hash) belong to a verification document, or a URL is not in
normal form; and every File URL must be in its normal form for everyone (validar_archivo, File.validate hook).
archivo_verificacion_cambiado resets every Supplier whose documents share the disk file name or the content of a
File that changes is_private, file_url or thumbnail_url, or is deleted, whoever did it.

Only Operaciones / System Manager change the state fields on a Supplier save (server guard, a new Supplier included)
and a save that sets Verificado — an insert too — needs the four items and records who / when; the portal endpoints
write the state with db.set_value after their own checks. The permit type is what the carrier declares
(tipo_permiso): there is no SICT registry to check numbers against. A PDF that only restricts printing or editing
(owner password, empty user password) opens without a password and is accepted; one that needs a password to open is
refused with a clear message."""

import io
import os
import re
from urllib.parse import unquote

import frappe
from frappe import _
from frappe.core.doctype.file.utils import decode_file_content, get_content_hash
from frappe.utils import cstr, escape_html, format_datetime, get_datetime, get_fullname, now_datetime
from frappe.utils.file_manager import get_files_path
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
CAMPOS_ARCHIVO = ("file_url", "thumbnail_url", "is_private", "attached_to_doctype", "attached_to_name", "attached_to_field")
CAMPOS_DISCO = ("file_url", "thumbnail_url")  # the two URLs Frappe turns into a disk file (move, delete, read)
PTYPES_LECTURA = ("read", "select")
# Frappe's own URL_PREFIXES: a remote (or API) URL is not a disk file
URL_REMOTA = ("http://", "https://", "/api/method/")
# the one normal spelling of a local File URL: /files/<segments> or /private/files/<segments>, every segment non-empty,
# no slash at the end, no backslash, no control character (\x00-\x1f, \x7f); spaces inside a name are ordinary (Frappe
# keeps them: "Factura enero 2026.pdf"); "." / ".." segments and whitespace at a segment's ends are checked apart.
# \Z, not $: "$" would also match before a trailing newline (re-review 4, instructions-26122604).
URL_LOCAL = re.compile(r"^/(?:private/)?files/(?:[^/\\\x00-\x1f\x7f]+/)*[^/\\\x00-\x1f\x7f]+\Z")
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
	"""True when the stored value is a private upload (/private/files/...) in normal form whose File row exists and
	whose file is on disk (Frappe deletes and moves disk files by the last segment of ANY File URL, so a row can
	outlive its file; a missing file counts as a missing document, re-review 3)."""
	url = cstr(url).strip()
	if not url.startswith(PRIVADO_PREFIJO) or not url_normal(url):
		return False
	if not frappe.db.exists("File", {"file_url": url, "is_private": 1}):
		return False
	return os.path.exists(get_files_path(*url[len(PRIVADO_PREFIJO) :].split("/"), is_private=True))


def url_normal(url):
	"""A File URL in its one normal spelling. Local: /files/<name> or /private/files/<name> (sub-folders as plain
	segments), every segment non-empty and neither "." nor "..", no trailing slash, no backslash, no control
	character, no whitespace at a segment's start or end (spaces inside a name are ordinary: "Factura enero 2026.pdf"),
	nothing left to unquote (Frappe unquotes on insert). Remote and API URLs (Frappe's URL_PREFIXES) are not disk
	files and pass as they are, so does an empty value. Frappe resolves the disk file from pieces of the URL (the
	last segment for a move or a delete, the prefix for a read), so any other spelling of the same file is refused
	instead of normalised (re-review 3, whitespace rule re-review 4)."""
	url = cstr(url)
	if not url or url.startswith(URL_REMOTA):
		return True
	if unquote(url) != url or not URL_LOCAL.match(url):
		return False
	return all(segmento not in (".", "..") and segmento == segmento.strip() for segmento in url.split("/"))


def nombres_disco(url):
	"""The disk file names Frappe can derive from a File URL, however it is spelled: its last segment (a move,
	handle_is_private_changed) and its last segment after stripping slashes (a delete, file_manager.delete_file),
	after unquoting (an insert). Empty for an empty URL."""
	url = unquote(cstr(url)).strip()
	if not url:
		return set()
	return {nombre for nombre in (url.split("/")[-1], url.strip("/").rsplit("/", 1)[-1]) if nombre}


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


CAMPOS_IDENTIDAD = ("attached_to_doctype", "attached_to_name", "attached_to_field", "file_url", "thumbnail_url", "content_hash")


def acceso_desk(user):
	"""Frappe's own test, User.has_desk_access: one of the roles ASSIGNED to the user has desk_access (the implicit
	All / Guest roles never count, which is why frappe.get_roles is not used here). Guest and unknown users never."""
	if user == "Administrator":
		return True
	if not user or user == "Guest":
		return False
	try:
		return bool(frappe.get_cached_doc("User", user).has_desk_access())
	except frappe.DoesNotExistError:
		frappe.clear_last_message()
		return False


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


def suppliers_con_documento(nombres=(), hashes=()):
	"""The Suppliers with a verification document (a File row on one of the two fields) whose disk file name (the
	last segment of its URL) or content hash is among these."""
	nombres = tuple({n for n in nombres if n})
	hashes = tuple({h for h in hashes if h})
	condiciones, valores = [], {"campos": tuple(CAMPOS_DOCUMENTO)}
	if nombres:
		condiciones.append("substring_index(file_url, '/', -1) in %(nombres)s")
		valores["nombres"] = nombres
	if hashes:
		condiciones.append("content_hash in %(hashes)s")
		valores["hashes"] = hashes
	if not condiciones:
		return set()
	filas = frappe.db.sql(
		"select distinct attached_to_name from `tabFile` where attached_to_doctype = 'Supplier' "
		f"and attached_to_field in %(campos)s and ({' or '.join(condiciones)})",
		valores,
	)
	return {fila[0] for fila in filas if fila[0]}


def toca_verificacion(doc):
	"""True when the File, as sent or as stored, is a verification document, derives a verification document's disk
	file name from its file_url or thumbnail_url (however spelled: Frappe moves and deletes by the last segment),
	carries a verification document's bytes (content hash; computed here for a new upload), or spells a URL outside
	its normal form (re-review 2 and 3). Such a File is as sensitive as the document itself."""
	filas = _filas(doc)
	if any(es_archivo_verificacion(f) for f in filas):
		return True
	if any(not url_normal(f.get(c)) for f in filas for c in CAMPOS_DISCO):
		return True
	nombres, hashes = set(), set()
	for f in filas:
		for c in CAMPOS_DISCO:
			nombres |= nombres_disco(f.get(c))
		hashes.add(f.get("content_hash"))
	if not doc.get("name") or doc.get("__islocal"):
		hashes.add(_hash_contenido(doc))
	return bool(suppliers_con_documento(nombres, hashes))


def permiso_archivo(doc, ptype=None, user=None, **kwargs):
	"""has_permission hook for File (hooks.py). Reads keep Frappe's rules (the uploading carrier reads its documents as
	their owner, the staff through the Desk); Operaciones / System Manager keep every right. A user without Desk
	access (a portal carrier, Guest) never changes, deletes or shares a File row through the API — the portal's own
	endpoints work with ignore_permissions (re-review 3). Anyone may still create a File, and Desk users outside
	Operaciones may change theirs, unless the File touches a verification document (toca_verificacion: attached to
	one of the two fields as stored or as sent, a disk file name or bytes of a verification document behind its
	file_url / thumbnail_url, or a URL outside its normal form). Controller hooks can only deny: True means no
	objection."""
	if ptype in PTYPES_LECTURA:
		return True
	user = user or frappe.session.user
	if es_staff(user):
		return True
	if ptype != "create" and not acceso_desk(user):
		return False
	return not toca_verificacion(doc)


def validar_archivo(doc, method=None):
	"""File.validate (hooks.py, re-review 3): file_url and thumbnail_url must be in their normal form (url_normal),
	for everyone: Frappe derives the disk file from pieces of the URL, so /private/files//x.pdf, /private/files/./x.pdf,
	a trailing slash or an escape reach a file the text does not name. Frappe's own rows are always normal (it
	unquotes on insert and builds the URLs itself); patches, installs and migrates are left alone."""
	if _interno() or doc.get("is_folder"):
		return
	for campo in CAMPOS_DISCO:
		if not url_normal(doc.get(campo)):
			frappe.throw(
				_("La URL del archivo no tiene la forma normal (/files/nombre o /private/files/nombre): {0}").format(cstr(doc.get(campo))),
				DatosInvalidos,
			)


def archivo_verificacion_cambiado(doc, method=None):
	"""File on_update / on_trash (hooks.py). A verification document's own row changed (made public, URL or
	thumbnail repointed, moved to another document or field) or deleted, whoever did it → its Supplier back to Sin
	verificar (F3). Any File that changes is_private, file_url or thumbnail_url, or is deleted, and that derives a
	verification document's disk file name from one of those URLs (before or after the change, however spelled) or
	carries its bytes → every Supplier whose documents share that disk file or content goes back to Sin verificar
	(re-review 2 and 3): Frappe moves and deletes disk files by the last segment of ANY File URL and rewrites every
	row with the same content when one of them changes is_private, all without the certificate's own hooks. Moving
	such a copy to another document or field touches no disk file and resets nothing. The portal's own replacement
	sets frappe.flags.verificacion_interna (its upload already reset the state)."""
	if _interno():
		return
	objetivo = set()
	if es_archivo_verificacion(doc):
		objetivo.add(doc.attached_to_name)
	nombres, hashes = set(), {doc.get("content_hash")}
	for c in CAMPOS_DISCO:
		nombres |= nombres_disco(doc.get(c))
	if method == "on_trash":
		cambiado = True
	else:
		antes = doc.get_doc_before_save()
		if antes is None:
			return  # a new row touches no disk file; the Supplier save that references it resets through validar_supplier
		if es_archivo_verificacion(antes):
			objetivo.add(antes.attached_to_name)
		cambiado = any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_ARCHIVO)
		if any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in (*CAMPOS_DISCO, "is_private")):
			for c in CAMPOS_DISCO:
				nombres |= nombres_disco(antes.get(c))
			hashes.add(antes.get("content_hash"))
		else:
			nombres, hashes = set(), set()  # a move between documents or fields leaves the disk file alone
	if not cambiado:
		return
	objetivo |= suppliers_con_documento(nombres, hashes)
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
