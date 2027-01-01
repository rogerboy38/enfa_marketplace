# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Portal endpoints for the carrier's drivers (P7, landing spec 16.4; instructions-26122617): the "Conductores" section
of /transportista/<slug>/operacion lists, creates and edits the session carrier's own Driver records and assigns one
to an awarded trip. The owner is api.portal.supplier_del_usuario (PermissionError for a guest, for a user without a
carrier and for another carrier's slug). ERPNext's Driver grants nothing to portal users, so reads filter by
transporter and writes run with ignore_permissions after the owner check. No driver login in this version; the
medical fitness is a date only (never a file); nothing here is ever rendered on a public page."""

import json

import frappe
from frappe import _
from frappe.utils import add_years, cstr, getdate

from enfa_marketplace import conductores
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.api.transportista import ErrorEstado, viaje_del_transportista
from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp
from enfa_marketplace.verificacion import normalizar_rfc, rfc_valido

MAX_NOMBRE = 140
MAX_LICENCIA = 40
NAMING_SERIES = "HR-DRI-.YYYY.-"  # ERPNext's Driver series
CAMPOS_FECHA_FORM = (
	("issuing_date", "Expedición de la licencia"),
	("expiry_date", "Vencimiento de la licencia"),
	("custom_apto_medico_vence", "Vencimiento del apto médico"),
)


class DatosInvalidos(frappe.ValidationError):
	http_status_code = 400


def _texto(valor, maximo):
	if isinstance(valor, str):
		_codificable(valor)
	return " ".join(cstr(valor).split())[:maximo]


def _codificable(valor, etiqueta="datos"):
	"""R2 (instructions-26123103): a lone surrogate (a broken JSON escape) in an id or a text is a 400 here, not a 500 in
	MariaDB or in the JSON encoder of an error message that would echo it."""
	from enfa_marketplace.gastos import codificable

	return codificable(valor, etiqueta)


def _sin_texto_roto(d):
	"""Every text of the driver form (ids, names, dates, the categories) is checked before any of it reaches a query or an
	error message (R2, instructions-26123103)."""
	for valor in d.values():
		for texto in ([valor] if isinstance(valor, str) else valor if isinstance(valor, list) else []):
			if isinstance(texto, str):
				_codificable(texto)
			elif isinstance(texto, dict):
				for anidado in texto.values():
					if isinstance(anidado, str):
						_codificable(anidado)


def _fecha(valor, etiqueta):
	valor = cstr(valor).strip()
	if not valor:
		return None
	try:
		return getdate(valor)
	except Exception:
		frappe.throw(_("{0}: fecha no válida.").format(etiqueta), DatosInvalidos)


def _json(valor):
	if isinstance(valor, (dict, list)):
		return valor
	try:
		return json.loads(cstr(valor) or "{}")
	except ValueError:
		frappe.throw(_("Datos no válidos."), DatosInvalidos)


def fila(doc):
	"""A driver as the portal shows it to its own carrier: fields, licence categories and alerts; never a document."""
	d = frappe._dict({campo: doc.get(campo) for campo in conductores.CAMPOS_CONDUCTOR})
	for campo in ("issuing_date", "expiry_date", "custom_apto_medico_vence"):
		d[campo] = str(d[campo]) if d[campo] else None
	d.categorias = [
		{
			"clase": r.get("class"),
			"descripcion": r.description,
			"emision": str(r.issuing_date) if r.issuing_date else None,
			"vence": str(r.expiry_date) if r.expiry_date else None,
		}
		for r in (doc.get("driving_license_category") or [])
	]
	d.alertas = conductores.alertas(doc)
	d.estado_etiqueta = conductores.etiqueta_estado(d.status)  # review note: Activo / Suspendido / Baja
	d.bloqueado = any(a["nivel"] == "bloquea" for a in d.alertas)
	return d


def lista(supplier):
	nombres = frappe.get_all("Driver", filters={"transporter": supplier}, pluck="name", order_by="full_name asc")
	return [fila(frappe.get_doc("Driver", nombre)) for nombre in nombres]


def resumen(supplier):
	return {
		"conductores": lista(supplier),
		"categorias": conductores.catalogo_categorias(),
		"dias_aviso": conductores.DIAS_AVISO,
		"estados": [{"valor": e, "etiqueta": conductores.etiqueta_estado(e)} for e in conductores.ESTADOS_DRIVER],
	}


@frappe.whitelist()
def listar_conductores(slug=None):
	"""The session carrier's drivers with their alerts, the licence categories and the warning window."""
	return resumen(supplier_del_usuario(slug))


@frappe.whitelist(methods=["POST"])
def guardar_conductor(slug=None, datos=None):
	"""Create (no `name`) or edit (own `name`) a driver of the session carrier. `datos` is JSON: full_name (required),
	status (Active / Suspended / Left), cell_number (E.164), custom_rfc, license_number, issuing_date, expiry_date,
	custom_apto_medico_vence (dates) and categorias [{clase B / C / E, emision, vence}] (a category without `vence`
	gets emision + its validity). Returns the saved row with its alerts."""
	supplier = supplier_del_usuario(slug)
	d = _json(datos)
	if not isinstance(d, dict):
		frappe.throw(_("Datos no válidos."), DatosInvalidos)
	_sin_texto_roto(d)
	nombre = cstr(d.get("name")).strip()
	if nombre:
		if frappe.db.get_value("Driver", nombre, "transporter") != supplier:
			frappe.throw(_("Ese conductor no es de su transportista."), frappe.PermissionError)
		doc = frappe.get_doc("Driver", nombre)
	else:
		doc = frappe.new_doc("Driver")
		doc.naming_series = NAMING_SERIES
		doc.transporter = supplier
	doc.full_name = _texto(d.get("full_name"), MAX_NOMBRE)
	if not doc.full_name:
		frappe.throw(_("Escribe el nombre completo del conductor."), DatosInvalidos)
	estado = cstr(d.get("status")).strip() or conductores.ESTADO_ACTIVO
	if estado not in conductores.ESTADOS_DRIVER:
		frappe.throw(_("Estado no válido."), DatosInvalidos)
	doc.status = estado
	telefono = normalizar_whatsapp(d.get("cell_number"))
	if telefono and not E164.match(telefono):
		frappe.throw(_("Teléfono: use formato E.164 con +, por ejemplo +5215512345678."), DatosInvalidos)
	doc.cell_number = telefono or None
	doc.license_number = _texto(d.get("license_number"), MAX_LICENCIA) or None
	for campo, etiqueta in CAMPOS_FECHA_FORM:
		doc.set(campo, _fecha(d.get(campo), etiqueta))
	rfc = normalizar_rfc(d.get("custom_rfc"))
	if rfc and not rfc_valido(rfc):
		frappe.throw(_("RFC no válido (12 o 13 caracteres)."), DatosInvalidos)
	doc.custom_rfc = rfc or None
	if "categorias" in d:
		# review F5: a class sent without its date keys keeps the stored dates (the old form sent only the class); a sent
		# value, even empty, replaces them, and an empty expiry is recomputed from the issuing date + validity
		previas = {r.get("class"): r for r in (doc.get("driving_license_category") or [])}
		doc.set("driving_license_category", [])
		for c in d.get("categorias") or []:
			c = c if isinstance(c, dict) else {"clase": c}
			clase = cstr(c.get("clase")).strip().upper()
			if clase not in conductores.CATEGORIAS:
				frappe.throw(_("Categoría de licencia no válida: {0}. Use B, C o E.").format(clase or "?"), DatosInvalidos)
			descripcion, anos = conductores.CATEGORIAS[clase]
			previa = previas.get(clase)
			emision = _fecha(c.get("emision"), _("Expedición de la categoría {0}").format(clase)) if "emision" in c else (previa.issuing_date if previa else None)
			vence = _fecha(c.get("vence"), _("Vencimiento de la categoría {0}").format(clase)) if "vence" in c else (previa.expiry_date if previa else None)
			if emision and not vence:
				vence = add_years(emision, anos)
			doc.append(
				"driving_license_category",
				{"class": clase, "description": descripcion, "issuing_date": emision, "expiry_date": vence},
			)
	doc.flags.ignore_permissions = True
	doc.save()
	return fila(doc)


@frappe.whitelist(methods=["POST"])
def asignar_conductor(slug=None, viaje=None, conductor=None):
	"""Assign one of the carrier's drivers to its awarded trip (empty `conductor` clears it). The rules of spec 16.4
	run in Viaje.validate (own driver, Active, dated and current licence and medical fitness); the warnings of the
	next 30 days come back in `avisos`."""
	supplier = supplier_del_usuario(slug)
	for valor, etiqueta in ((viaje, "viaje"), (conductor, "conductor")):
		if isinstance(valor, str):
			_codificable(valor, etiqueta)
	try:
		doc = viaje_del_transportista(cstr(viaje).strip(), supplier)
	except ErrorEstado:
		frappe.throw(_("Viaje no encontrado o de otro transportista."), frappe.PermissionError)
	if doc.status in ("Cerrado", "Cancelado"):
		# review note (Cancelado) and Ruling 4 extension (Cerrado, instructions-26123011): the carrier is read-only on a
		# closed or cancelled trip, the driver included; staff changes a driver there only in the Desk
		frappe.throw(_("El viaje está {0}: no admite cambios de conductor.").format(_(doc.status).lower()), DatosInvalidos)
	conductor = cstr(conductor).strip() or None
	if conductor and frappe.db.get_value("Driver", conductor, "transporter") != supplier:
		# review F3: one text for "not yours" and "does not exist", before the link check could name the id
		frappe.throw(conductores.mensaje_conductor_no_valido())
	doc.conductor = conductor
	doc.flags.ignore_permissions = True
	doc.save()
	return {
		"ok": True,
		"viaje": doc.name,
		"conductor": doc.conductor,
		"nombre": conductores.nombre_conductor(doc.conductor) if doc.conductor else None,
		"avisos": list(doc.flags.get("avisos_conductor") or []),
	}
