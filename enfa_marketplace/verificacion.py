# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier verification (Landing P4b: spec 3.8, 3.5 with D6 / D9 / D10, 11; instructions-26122522).

The "Verificado" badge of the public page states that ENFA reviewed the carrier's RFC and its SICT (federal) permit.
It is available on every plan, Gratis included, and never derives from the plan (D6 / D9): the landing reads only
Supplier.custom_verificacion_estado (P2 N8). The carrier uploads two PRIVATE documents (tax certificate, permit
document), gives its RFC and permit number and sends the request; Operaciones verifies or rejects in the Desk.
The documents are private Files attached to the Supplier: never served by the landing, a snapshot or a guest
endpoint; only the badge is public. Verification is independent from the page review (aprobar never verifies,
verificar never publishes).

State machine of custom_verificacion_estado: Sin verificar → En revisión (enviar) → Verificado (verificar) or
Rechazado (rechazar). Any change to the reviewed data (RFC, name, permit number, either document) by anyone puts it
back to Sin verificar (validar_supplier, Supplier.validate hook, plus the portal endpoints that write those fields).
Only Operaciones / System Manager change the state fields on a Supplier save (server guard); the portal endpoints
write them with db.set_value after their own checks."""

import re

import frappe
from frappe import _
from frappe.utils import cstr, now_datetime

from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos

ROLES_REVISION = {"Operaciones", "System Manager"}
ESTADOS = ("Sin verificar", "En revisión", "Verificado", "Rechazado")
ESTADO_INICIAL = "Sin verificar"
CAMPOS_DOCUMENTO = {
	"custom_constancia_fiscal": _("Constancia de situación fiscal"),
	"custom_permiso_sict_documento": _("Documento del permiso SICT"),
}
CAMPOS_ESTADO = ("custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en")
# a change to any of these, by whoever, sends the verification back to the start (spec 3.8)
CAMPOS_REVISADOS = ("tax_id", "supplier_name", "custom_permiso_sict_numero", *CAMPOS_DOCUMENTO)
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


def _normal(valor):
	if valor in (None, "", 0):
		return None
	return str(valor).strip()


# --- Supplier.validate hook ----------------------------------------------------------------------------------------


def validar_supplier(doc, method=None):
	"""Supplier.validate (hooks.py): (1) only Operaciones / System Manager change the verification state fields on a
	save (the portal endpoints write them with db.set_value after their own checks); (2) a change to the reviewed
	data (RFC, name, permit number, either document) by anyone puts the verification back to Sin verificar and clears
	who / when. Patches, installs and migrates are left alone."""
	if frappe.flags.in_patch or frappe.flags.in_install or frappe.flags.in_migrate or doc.flags.verificacion_interna:
		return
	antes = doc.get_doc_before_save()
	if antes is None:
		if _normal(doc.get("custom_verificacion_estado")) not in (None, ESTADO_INICIAL) and not es_staff():
			frappe.throw(_("El estado de verificación solo lo cambia Operaciones."), frappe.PermissionError)
		return
	if not es_staff() and any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_ESTADO):
		frappe.throw(_("El estado de verificación solo lo cambia Operaciones."), frappe.PermissionError)
	estado = _normal(doc.get("custom_verificacion_estado")) or ESTADO_INICIAL
	if estado != ESTADO_INICIAL and any(_normal(doc.get(c)) != _normal(antes.get(c)) for c in CAMPOS_REVISADOS):
		doc.custom_verificacion_estado = ESTADO_INICIAL
		doc.custom_verificado_por = None
		doc.custom_verificado_en = None
		frappe.msgprint(
			_("Cambiaron datos revisados (RFC, nombre, permiso o documentos): la verificación vuelve a «Sin verificar»."),
			indicator="orange",
		)


# --- carrier side (called by api.landing with the Supplier already resolved) -----------------------------------------


def guardar_documento(supplier, campo, file_url, anterior=None):
	"""Point the Supplier field at the new private upload, send the verification back to Sin verificar (a document
	changed) and drop the previous upload of that field when it was ours and is no longer referenced."""
	frappe.db.set_value(
		"Supplier",
		supplier,
		{
			campo: file_url,
			"custom_verificacion_estado": ESTADO_INICIAL,
			"custom_verificado_por": None,
			"custom_verificado_en": None,
		},
	)
	anterior = cstr(anterior).strip()
	if anterior and anterior != file_url and anterior.startswith(PRIVADO_PREFIJO):
		for nombre in frappe.get_all(
			"File",
			filters={"file_url": anterior, "attached_to_doctype": "Supplier", "attached_to_name": supplier, "is_private": 1},
			pluck="name",
		):
			frappe.delete_doc("File", nombre, ignore_permissions=True)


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
			"custom_verificacion_estado": "En revisión",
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


def verificar(supplier):
	"""Operaciones / System Manager: the four items present and valid → Verificado, who / when stamped, motivo
	cleared. Never touches the page (Pagina Transportista) nor its estado."""
	exigir_revisor()
	sup = frappe.db.get_value(
		"Supplier",
		supplier,
		["tax_id", "custom_constancia_fiscal", "custom_permiso_sict_numero", "custom_permiso_sict_documento"],
		as_dict=True,
	)
	if not sup:
		frappe.throw(_("Transportista no encontrado."), frappe.DoesNotExistError)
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


def rechazar(supplier, motivo):
	"""Operaciones / System Manager: Rechazado with a required reason the carrier reads in the portal."""
	exigir_revisor()
	motivo = " ".join(cstr(motivo).split())
	if not motivo:
		frappe.throw(_("Indica el motivo del rechazo."), DatosInvalidos)
	if not frappe.db.exists("Supplier", supplier):
		frappe.throw(_("Transportista no encontrado."), frappe.DoesNotExistError)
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
				"File", {"file_url": url, "is_private": 1}, ["file_name", "creation"], as_dict=True, order_by="creation desc"
			)
		documentos[campo] = {
			"etiqueta": etiqueta,
			"cargado": bool(fila),
			"nombre": fila.file_name if fila else "",
			"fecha": frappe.utils.format_datetime(fila.creation) if fila else "",
		}
	return {
		"estado": estado,
		"motivo": (sup.get("custom_verificacion_motivo") or "") if estado == "Rechazado" else "",
		"rfc": cstr(sup.get("tax_id")).strip(),
		"rfc_bloqueado": bool(cstr(sup.get("tax_id")).strip()),
		"permiso": cstr(sup.get("custom_permiso_sict_numero")).strip(),
		"verificado_en": frappe.utils.format_datetime(sup.custom_verificado_en) if sup.get("custom_verificado_en") else "",
		"documentos": documentos,
		"tipos_permiso": list(TIPOS_PERMISO),
		"max_mb": MAX_DOCUMENTO_BYTES // (1024 * 1024),
		"max_permiso": MAX_PERMISO,
		"estados": list(ESTADOS),
	}
