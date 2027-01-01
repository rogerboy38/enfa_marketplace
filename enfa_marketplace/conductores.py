# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Conductores (P7, landing spec 16; instructions-26122617, D8). ERPNext's standard Driver is the record: a carrier
(Supplier) owns its drivers through Driver.transporter, and an owner-operator (hombre-camión) registers himself as a
Driver of his own Supplier. The app adds two Custom Fields by patch (custom_rfc and custom_apto_medico_vence, the
EXPIRY DATE of the medical fitness only: the medical document is health data and is never stored), the links
Viaje.conductor and Carta Porte.conductor (DocType JSON) and ENFA Settings.exigir_conductor.

Rules (spec 16.4):
- a driver can be assigned to a trip only when he belongs to the trip's awarded carrier, is Active and neither his
  licence nor his medical fitness is expired or undated; a date within DIAS_AVISO days only warns;
- the rules run when Viaje.conductor changes (new assignment): trips without a driver and trips whose driver's dates
  expired after the assignment still save (conductor is optional on existing trips);
- Carta Porte takes the trip's driver and, when it names one, it must be the trip's;
- with ENFA Settings.exigir_conductor on, a trip awarded after the switch-on (exigir_conductor_desde) cannot move past
  Adjudicado without a driver: api.transportista.avanzar_estado_operativo raises ErrorEstado("conductor_requerido") on
  the portal and on WhatsApp alike, for every later state (moves may skip steps);
- driver data never reaches a public page, the public API or the customer's pages, and the driver's status never
  touches the carrier's Verificado badge (D6). Licence categories (16.3): B, C, E with their validity in years;
  ERPNext keeps the category class as free text, the app accepts only these three."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, date_diff, formatdate, get_datetime, getdate, now_datetime, today

DIAS_AVISO = 30
ESTADO_ACTIVO = "Active"
ESTADOS_DRIVER = ("Active", "Suspended", "Left")
ESTADO_ADJUDICADO = "Adjudicado"
ERROR_CONDUCTOR_REQUERIDO = "conductor_requerido"
AVISO_SIN_CONDUCTOR = "sin_conductor"  # review F4: the move went on without a driver (setting off, or trip exempt)
ETIQUETAS_ESTADO = {"Active": "Activo", "Suspended": "Suspendido", "Left": "Baja"}  # ERPNext values, Spanish labels (review note)
# licence categories of spec 16.3: class → (description, validity in years)
CATEGORIAS = {
	"B": ("Carga federal, salvo doble articulado y materiales peligrosos", 4),
	"C": ("Camiones de dos y tres ejes (rabón, tortón), sin materiales peligrosos", 4),
	"E": ("Doble articulado o materiales peligrosos", 2),
}
# the two dated requirements: (fieldname, label). The medical one is a date only: the document is never stored.
CAMPOS_FECHA = (("expiry_date", "Licencia"), ("custom_apto_medico_vence", "Apto médico"))
CAMPOS_CONDUCTOR = (
	"name", "full_name", "status", "transporter", "cell_number", "license_number", "issuing_date", "expiry_date",
	"custom_rfc", "custom_apto_medico_vence",
)


class ConductorRequerido(frappe.ValidationError):
	"""Review F1: the /viajes-abiertos buttons (portal.actualizar_estado_viaje) refuse a move without the required driver."""


def etiqueta_estado(status):
	return ETIQUETAS_ESTADO.get(status, status)


def mensaje_conductor_requerido():
	return _("Asigna un conductor al viaje antes de avanzar (selector «Conductor» de la sección 8 de Operación).")


def mensaje_conductor_no_valido():
	"""Review F3: one text for "does not exist" and "not yours": Driver ids are sequential, so a name in the message would
	let a carrier list other carriers' drivers."""
	return _("Conductor no válido: elige uno de tus conductores.")


def catalogo_categorias():
	return [{"clase": clase, "descripcion": descripcion, "anos": anos} for clase, (descripcion, anos) in CATEGORIAS.items()]


def _alerta(campo, etiqueta, nivel, mensaje, fecha):
	return {"campo": campo, "etiqueta": etiqueta, "nivel": nivel, "mensaje": mensaje, "fecha": str(fecha) if fecha else None}


def categorias_de(conductor):
	"""The driver's licence-category rows as (clase, issuing_date, expiry_date): from the Document when one is given, else
	by the driver's name (validar_asignacion works on a dict of fields)."""
	if isinstance(conductor, Document):
		filas = conductor.get("driving_license_category") or []
	else:
		nombre = conductor.get("name")
		if not nombre:
			return []
		filas = frappe.get_all(
			"Driving License Category",
			filters={"parenttype": "Driver", "parent": nombre},
			fields=["class", "issuing_date", "expiry_date"],
			order_by="idx asc",
		)
	return [frappe._dict(clase=r.get("class"), issuing_date=r.get("issuing_date"), expiry_date=r.get("expiry_date")) for r in filas]


def alertas(conductor, hoy=None):
	"""The driver's dated requirements (dict or Document): a missing or past date blocks ("bloquea"), a date within
	DIAS_AVISO days warns ("aviso"). [{campo, etiqueta, nivel, mensaje, fecha}] in field order."""
	hoy = getdate(hoy or today())
	salida = []
	for campo, etiqueta in CAMPOS_FECHA:
		valor = conductor.get(campo)
		if not valor:
			salida.append(_alerta(campo, etiqueta, "bloquea", _("{0}: sin fecha de vencimiento").format(etiqueta), None))
			continue
		fecha = getdate(valor)
		dias = date_diff(fecha, hoy)
		if dias < 0:
			salida.append(_alerta(campo, etiqueta, "bloquea", _("{0}: venció el {1}").format(etiqueta, formatdate(fecha)), fecha))
		elif dias <= DIAS_AVISO:
			salida.append(_alerta(campo, etiqueta, "aviso", _("{0}: vence en {1} días ({2})").format(etiqueta, dias, formatdate(fecha)), fecha))
	# review note: an expired licence category blocks even when the licence's own date is valid; within DIAS_AVISO it
	# warns. A category without an expiry date is not judged here (the portal fills it from the issuing date + validity).
	for k in categorias_de(conductor):
		if not k.expiry_date:
			continue
		fecha = getdate(k.expiry_date)
		dias = date_diff(fecha, hoy)
		etiqueta = _("Categoría {0}").format(k.clase)
		if dias < 0:
			salida.append(_alerta(f"categoria_{k.clase}", etiqueta, "bloquea", _("{0}: venció el {1}").format(etiqueta, formatdate(fecha)), fecha))
		elif dias <= DIAS_AVISO:
			salida.append(_alerta(f"categoria_{k.clase}", etiqueta, "aviso", _("{0}: vence en {1} días ({2})").format(etiqueta, dias, formatdate(fecha)), fecha))
	return salida


def bloqueos(conductor, hoy=None):
	return [a for a in alertas(conductor, hoy) if a["nivel"] == "bloquea"]


def avisos(conductor, hoy=None):
	return [a for a in alertas(conductor, hoy) if a["nivel"] == "aviso"]


def datos_conductor(nombre):
	if not nombre:
		return None
	return frappe.db.get_value("Driver", nombre, list(CAMPOS_CONDUCTOR), as_dict=True)


def nombre_conductor(nombre):
	return (frappe.db.get_value("Driver", nombre, "full_name") if nombre else None) or nombre


def validar_asignacion(transportista, conductor, hoy=None):
	"""Spec 16.4: the driver must be the carrier's, Active, with licence and medical fitness dated and current.
	Raises ValidationError in Spanish; returns the warnings (dates within DIAS_AVISO days)."""
	d = datos_conductor(conductor)
	if not d or not transportista or d.transporter != transportista:
		frappe.throw(mensaje_conductor_no_valido())  # review F3: no name, same text for "does not exist" and "not yours"
	if d.status != ESTADO_ACTIVO:
		frappe.throw(_("El conductor {0} no está activo ({1}).").format(d.full_name, d.status))
	bloqueado = bloqueos(d, hoy)
	if bloqueado:
		frappe.throw(_("No se puede asignar a {0}: {1}.").format(d.full_name, "; ".join(b["mensaje"] for b in bloqueado)))
	return avisos(d, hoy)


def validar_conductor_viaje(doc):
	"""Viaje.validate: the assignment rules apply only when the driver changes (a trip saved for any other reason keeps
	its driver even if his dates expired since); clearing the driver is always allowed. The warnings of a new assignment
	are left in doc.flags.avisos_conductor for the caller."""
	doc.flags.avisos_conductor = []
	if not doc.conductor:
		return
	antes = doc.get_doc_before_save()
	if antes and antes.conductor == doc.conductor:
		return
	doc.flags.avisos_conductor = validar_asignacion(doc.transportista, doc.conductor)


def validar_conductor_carta_porte(doc):
	"""Carta Porte.validate: defaults to the trip's driver; when both name one they must match. A trip without a driver
	(older trips) accepts the carta's own driver only after the assignment rules against the trip's awarded carrier
	(review F2: own, Active, dated and current), checked only when the carta's driver or its trip changes (review N1):
	a saved carta keeps saving when its driver's dates expire or he leaves later, as a trip does."""
	viaje = frappe.db.get_value("Viaje", doc.viaje, ["conductor", "transportista"], as_dict=True) if doc.viaje else None
	del_viaje = viaje.conductor if viaje else None
	if not doc.conductor:
		doc.conductor = del_viaje
		return
	if del_viaje:
		if doc.conductor != del_viaje:
			frappe.throw(
				_("El conductor de la carta porte ({0}) debe ser el del viaje ({1}).").format(
					nombre_conductor(doc.conductor), nombre_conductor(del_viaje)
				)
			)
		return
	# review N1: like validar_conductor_viaje, the carta's own driver is checked only when it is new or changed, or when
	# the carta moves to another trip; spec 16.4 blocks new assignments only, so a saved carta whose driver's licence or
	# medical fitness expired, or who left, since then still saves (staff can correct its other fields)
	antes = doc.get_doc_before_save()
	if antes and antes.conductor == doc.conductor and antes.viaje == doc.viaje:
		return
	validar_asignacion(viaje.transportista if viaje else None, doc.conductor)


def sincronizar_conductor_cartas(doc):
	"""Viaje.on_update (review F2): when the trip's driver is assigned or changed, its cartas porte follow (a carta must
	name the trip's driver). Clearing the trip's driver leaves the cartas as they are: a trip without a driver accepts
	the carta's own."""
	antes = doc.get_doc_before_save()
	if not doc.conductor or (antes and antes.conductor == doc.conductor):
		return
	for carta in frappe.get_all("Carta Porte", filters={"viaje": doc.name}, fields=["name", "conductor"]):
		if carta.conductor != doc.conductor:
			frappe.db.set_value("Carta Porte", carta.name, "conductor", doc.conductor)


def fecha_adjudicacion(doc):
	"""When the trip was awarded: the bitácora row that set Adjudicado (written at the bid's acceptance), or None for
	a trip older than the operational log."""
	for fila in doc.get("bitacora_operativa") or []:
		if fila.estado_nuevo == ESTADO_ADJUDICADO and fila.fecha:
			return get_datetime(fila.fecha)
	return None


def exigencia_desde():
	"""ENFA Settings.exigir_conductor_desde as a datetime, or None when the setting is off or unstamped. An empty
	Single datetime reads back as the sentinel 0001-01-01 through get_single_value, so the value is taken from the
	Single document and anything before 2000 counts as unset."""
	ajustes = frappe.get_doc("ENFA Settings")
	if not cint(ajustes.exigir_conductor) or not ajustes.exigir_conductor_desde:
		return None
	desde = get_datetime(ajustes.exigir_conductor_desde)
	return desde if desde.year >= 2000 else None


def conductor_requerido(doc):
	"""True when ENFA Settings.exigir_conductor is on, the trip has no driver and it was awarded at or after the
	switch-on (exigir_conductor_desde). Trips awarded before, or without an award row, are never held back."""
	if doc.conductor:
		return False
	desde = exigencia_desde()
	adjudicado = fecha_adjudicacion(doc)
	if not desde or not adjudicado:
		return False
	return adjudicado >= desde


def aviso_sin_conductor(doc, estado):
	"""Review F4: a move past Adjudicado without a driver that is allowed (exigir_conductor off, or the trip exempt) comes
	back with a warning for the caller: [{codigo, mensaje}], empty otherwise."""
	estados = doc.estados_operativos()
	if doc.conductor or estado not in estados or estados.index(estado) <= estados.index(ESTADO_ADJUDICADO):
		return []
	return [{"codigo": AVISO_SIN_CONDUCTOR, "mensaje": _("El viaje avanza sin conductor asignado.")}]


def estampar_exigencia(ajustes):
	"""ENFA Settings.validate: switching exigir_conductor on stamps exigir_conductor_desde once (trips awarded from then
	on need a driver to move); switching it off clears the stamp, so a later switch-on starts a new window."""
	if cint(ajustes.exigir_conductor):
		if not ajustes.exigir_conductor_desde:
			ajustes.exigir_conductor_desde = now_datetime()
	else:
		ajustes.exigir_conductor_desde = None
