"""Carrier portal API: the awarded carrier reports the operational state of its trip (instructions-26121901).

Auth is the portal session, as everywhere else on /transportista (portal.require_party("Supplier")): the caller must be
the Supplier of the trip's accepted Cotizacion Transportista. Business errors come back as {"error": code, ...}
(HTTP 200), the same shape as the WhatsApp channel; no_autorizado is HTTP 403.
"""

import frappe
from frappe.utils import cstr, getdate

from enfa_marketplace.portal import require_party


class ErrorEstado(Exception):
	def __init__(self, codigo, **datos):
		super().__init__(codigo)
		self.datos = {"error": codigo, **datos}


@frappe.whitelist(methods=["POST"])
def actualizar_estado_operativo(viaje, estado, nota=None):
	"""Move the trip's estado_operativo forward (same state = no-op) and log the change with the optional nota.
	Returns {ok, viaje, estado_operativo, status, actualizado}."""
	try:
		return _actualizar(cstr(viaje).strip(), cstr(estado).strip(), cstr(nota).strip() or None)
	except ErrorEstado as e:
		if e.datos["error"] == "no_autorizado":
			frappe.local.response.http_status_code = 403
		return e.datos


def transportista_adjudicado(viaje):
	"""The Supplier of the trip's accepted bid (Cotizacion Transportista.status = Aceptada), or None."""
	return frappe.db.get_value("Cotizacion Transportista", {"viaje": viaje, "status": "Aceptada"}, "transportista")


def _actualizar(viaje, estado, nota):
	try:
		transportista = require_party("Supplier")
	except frappe.PermissionError:
		raise ErrorEstado("no_autorizado") from None
	if not viaje or not frappe.db.exists("Viaje", viaje):
		raise ErrorEstado("viaje_no_encontrado")
	if transportista != transportista_adjudicado(viaje):
		raise ErrorEstado("no_autorizado")

	doc = frappe.get_doc("Viaje", viaje, for_update=True)
	estados = doc.estados_operativos()
	if estado not in estados:
		raise ErrorEstado("estado_invalido", estado=estado, estados=estados)
	actual = doc.estado_operativo or estados[0]
	if doc.status == "Cancelado" or estados.index(estado) < estados.index(actual):
		raise ErrorEstado("transicion_invalida", estado_actual=actual, estado_solicitado=estado)
	if estado != doc.estado_operativo:
		doc.estado_operativo = estado
		doc.flags.nota_estado_operativo = nota
		doc.flags.ignore_permissions = True
		doc.save()
	ultimo = doc.bitacora_operativa[-1].fecha if doc.bitacora_operativa else doc.modified
	return {
		"ok": True,
		"viaje": doc.name,
		"estado_operativo": doc.estado_operativo,
		"status": doc.status,
		"actualizado": str(ultimo),
	}


def viajes_adjudicados(transportista):
	"""The carrier's awarded trips (not cancelled), newest first, with the forward states it may still choose."""
	viajes = frappe.get_all(
		"Viaje",
		filters={"transportista": transportista, "cotizacion_aceptada": ["is", "set"], "status": ["!=", "Cancelado"]},
		fields=["name", "origen", "destino", "fecha", "status", "estado_operativo"],
		order_by="fecha desc, creation desc",
		limit=50,
	)
	estados = frappe.get_meta("Viaje").get_field("estado_operativo").options.split("\n")
	estados = [e for e in estados if e]
	for v in viajes:
		actual = v.estado_operativo or estados[0]
		v.estado_operativo = actual
		v.fecha_txt = getdate(v.fecha).strftime("%d/%m/%Y") if v.fecha else ""
		v.siguientes = estados[estados.index(actual) + 1 :] if actual in estados else []
	return viajes
