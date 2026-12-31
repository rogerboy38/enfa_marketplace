"""Carrier portal API: the awarded carrier reports the operational state of its trip (instructions-26121901).

Auth is the portal session, as everywhere else on /transportista: the caller must be the Supplier of the trip's
accepted Cotizacion Transportista. The carrier is resolved by api.portal.supplier_del_usuario (instructions-26123102:
the optional `slug` lets a user with several carriers say which one acts, and System Manager act by slug; without a
slug the single carrier of the user, as before). Business errors come back as {"error": code, ...} (HTTP 200), the
same shape as the WhatsApp channel; no_autorizado and multi_transportista are HTTP 403. A lone surrogate (a broken JSON
escape) in `viaje`, `estado`, `nota` or `slug` is a 400 (R2, instructions-26123103), never a 500 further down.

The trip lookup and the forward-only move (viaje_del_transportista, avanzar_estado_operativo) are the single
implementation shared with the WhatsApp wrapper api.whatsapp.actualizar_estado_operativo_carrier (Task 4,
instructions-26122004), which only differs in how the carrier is identified (phone instead of session).
"""

import frappe
from frappe import _
from frappe.utils import cstr, getdate

from enfa_marketplace import conductores
from enfa_marketplace.portal import ParteAmbigua


class ErrorEstado(Exception):
	def __init__(self, codigo, **datos):
		super().__init__(codigo)
		self.datos = {"error": codigo, **datos}


@frappe.whitelist(methods=["POST"])
def actualizar_estado_operativo(viaje, estado, nota=None, slug=None):
	"""Move the trip's estado_operativo forward (same state = no-op) and log the change with the optional nota.
	`slug` (instructions-26123102): the carrier a user with several carriers acts for; optional otherwise.
	Returns {ok, viaje, estado_operativo, status, actualizado, avisos}."""
	from enfa_marketplace.gastos import codificable

	for valor, etiqueta in ((viaje, "viaje"), (estado, "estado"), (nota, "nota")):
		if isinstance(valor, str):
			codificable(valor, etiqueta)  # R2 (instructions-26123103): a lone surrogate → 400, not a 500 (the slug: supplier_del_usuario)
	try:
		return _actualizar(cstr(viaje).strip(), cstr(estado).strip(), cstr(nota).strip() or None, slug)
	except ErrorEstado as e:
		if e.datos["error"] in ("no_autorizado", "multi_transportista"):
			frappe.local.response.http_status_code = 403
		return e.datos


def transportista_actuante(slug=None):
	"""The carrier the session user acts for, as api.portal.supplier_del_usuario resolves it (own carrier; with several
	carriers the slug's one when the L3 rule allows, else multi_transportista; System Manager by slug; Guest or a user
	without a carrier → no_autorizado)."""
	from enfa_marketplace.api.portal import supplier_del_usuario

	try:
		return supplier_del_usuario(slug)
	except ParteAmbigua as e:
		# several carriers and no slug (or a slug the L3 rule refuses): a 403 that says why (instructions-26123009)
		raise ErrorEstado("multi_transportista", mensaje=str(e)) from None
	except frappe.PermissionError:
		raise ErrorEstado("no_autorizado") from None


def transportista_adjudicado(viaje):
	"""The Supplier of the trip's accepted bid (Cotizacion Transportista.status = Aceptada), or None."""
	return frappe.db.get_value("Cotizacion Transportista", {"viaje": viaje, "status": "Aceptada"}, "transportista")


def viaje_del_transportista(viaje, transportista):
	"""The trip, locked for update, when it exists and its accepted bid is this carrier's; otherwise
	viaje_no_encontrado / no_autorizado (an unawarded trip is nobody's)."""
	if not viaje or not frappe.db.exists("Viaje", viaje):
		raise ErrorEstado("viaje_no_encontrado")
	if not transportista or transportista != transportista_adjudicado(viaje):
		raise ErrorEstado("no_autorizado")
	return frappe.get_doc("Viaje", viaje, for_update=True)


def avanzar_estado_operativo(doc, estado, nota=None, origen=None):
	"""The one forward-only move, shared by the portal method and the WhatsApp wrapper. `estado` is a canonical
	state (estado_invalido lists them); an earlier state, or any move on a cancelled trip, is transicion_invalida;
	the same state is a no-op without a log row. A change is saved with the nota (trimmed, None when empty) and the
	origen (channel / phone context) for the bitácora row. Returns the ordered states."""
	estados = doc.estados_operativos()
	if estado not in estados:
		raise ErrorEstado("estado_invalido", estado=estado, estados=estados)
	actual = doc.estado_operativo or estados[0]
	if doc.status == "Cancelado" or estados.index(estado) < estados.index(actual):
		raise ErrorEstado("transicion_invalida", estado_actual=actual, estado_solicitado=estado)
	doc.flags.avisos_movimiento = []
	if estado != doc.estado_operativo:
		# P7 (spec 16.4): with ENFA Settings.exigir_conductor on, a trip awarded after the switch-on needs a driver for
		# every move past Adjudicado (moves may skip steps); the same code answers the portal and the WhatsApp wrapper
		if estados.index(estado) > estados.index(conductores.ESTADO_ADJUDICADO) and conductores.conductor_requerido(doc):
			raise ErrorEstado(conductores.ERROR_CONDUCTOR_REQUERIDO, viaje=doc.name, estado_solicitado=estado)
		# review F4: a move allowed without a driver (setting off, or trip exempt) carries a warning for the caller
		doc.flags.avisos_movimiento = conductores.aviso_sin_conductor(doc, estado)
		doc.estado_operativo = estado
		doc.flags.nota_estado_operativo = cstr(nota).strip() or None
		doc.flags.origen_estado_operativo = origen
		doc.flags.ignore_permissions = True
		doc.save()
	return estados


def _actualizar(viaje, estado, nota, slug=None):
	transportista = transportista_actuante(slug)
	doc = viaje_del_transportista(viaje, transportista)
	avanzar_estado_operativo(doc, estado, nota)
	ultimo = doc.bitacora_operativa[-1].fecha if doc.bitacora_operativa else doc.modified
	return {
		"ok": True,
		"viaje": doc.name,
		"estado_operativo": doc.estado_operativo,
		"status": doc.status,
		"actualizado": str(ultimo),
		"avisos": list(doc.flags.get("avisos_movimiento") or []),  # review F4
	}


def viajes_adjudicados(transportista):
	"""The carrier's awarded trips (not cancelled), newest first, with the forward states it may still choose."""
	viajes = frappe.get_all(
		"Viaje",
		filters={"transportista": transportista, "cotizacion_aceptada": ["is", "set"], "status": ["!=", "Cancelado"]},
		fields=["name", "origen", "destino", "fecha", "status", "estado_operativo", "conductor"],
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
		v.conductor_nombre = conductores.nombre_conductor(v.conductor) if v.conductor else None  # P7
		v.aviso_conductor = _("Sin conductor asignado") if (v.siguientes and not v.conductor) else None  # review F4
	return viajes
