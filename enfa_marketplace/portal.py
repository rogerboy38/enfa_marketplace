"""Portal helpers: map the logged-in website user to their Customer / Supplier and serve their own data only."""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, now_datetime

from enfa_marketplace import comisiones, conductores


CAMPO_MULTI = "custom_permitir_multi_transportista"  # Supplier (policy) and Portal User row (override)
MENSAJE_MULTI = {
	"Supplier": "Su usuario está vinculado a más de un transportista. Contacte a ENFA.",
	"Customer": "Su usuario está vinculado a más de un cliente. Contacte a ENFA.",
}


class ParteAmbigua(frappe.PermissionError):
	"""The user has Portal User rows on several parties and nothing says which one acts: 403 with a clear message."""


def partes_del_usuario(party_type, user=None):
	"""Parties (Customer or Supplier names) whose Portal Users table lists the user, in name order; [] for Guest."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return []
	return frappe.get_all(
		"Portal User", filters={"parenttype": party_type, "user": user}, pluck="parent", order_by="parent asc", distinct=True
	)


def multi_permitido(supplier, user=None):
	"""L3 hybrid rule (instructions-26123009, Q2): the user's Portal User row on this Supplier decides when it says
	Sí or No; an empty row inherits Supplier.custom_permitir_multi_transportista (0 by default). Sites not yet
	migrated to the fields answer False."""
	user = user or frappe.session.user
	if frappe.db.has_column("Portal User", CAMPO_MULTI):
		fila = frappe.db.get_value(
			"Portal User", {"parenttype": "Supplier", "parent": supplier, "user": user}, CAMPO_MULTI
		)
		if fila in ("Sí", "No"):
			return fila == "Sí"
	if frappe.db.has_column("Supplier", CAMPO_MULTI):
		return bool(cint(frappe.db.get_value("Supplier", supplier, CAMPO_MULTI)))
	return False


def lanzar_ambiguedad(party_type):
	frappe.throw(_(MENSAJE_MULTI.get(party_type, MENSAJE_MULTI["Supplier"])), ParteAmbigua)


def get_party(party_type, user=None):
	"""Customer or Supplier the user acts for: the party whose Portal Users table lists the user, else None.

	Only staff edits Portal Users. The former fallback through Contact links was removed (instructions-26122420):
	stock Frappe lets every signed-in user create its own Contact linked to any Supplier or Customer, so it would
	have made anyone "the party" for /operacion saves, carrier bids, customer trips and landing previews. Users who
	were linked only through a Contact get None until staff adds them to the party's Portal Users.

	A user with rows on several parties gets ParteAmbigua (403 with a clear message) here, where no slug says which
	party acts (instructions-26123009); the per-slug pages resolve it through api.portal.supplier_del_usuario."""
	partes = partes_del_usuario(party_type, user)
	if not partes:
		return None
	if len(partes) > 1:
		lanzar_ambiguedad(party_type)
	return partes[0]


def require_party(party_type):
	party = get_party(party_type)
	if not party:
		label = _("cliente") if party_type == "Customer" else _("transportista")
		frappe.throw(
			_("Su usuario no está vinculado a un {0} de ENFA. Contacte a ENFA.").format(label), frappe.PermissionError
		)
	return party


def cotizaciones_cerradas(fecha_limite):
	"""Same rule as Viaje.cotizaciones_cerradas, for list rows: the bid deadline is set and has passed."""
	return bool(fecha_limite) and get_datetime(fecha_limite) <= now_datetime()


@frappe.whitelist()
def viajes_abiertos_options():
	"""Cotizar Viaje options: open trips still taking bids (past the deadline the form would refuse them)."""
	require_party("Supplier")
	rows = frappe.get_all(
		"Viaje",
		filters={"status": "Abierto"},
		fields=["name", "origen", "destino", "fecha", "tipo_de_unidad", "fecha_limite_cotizacion"],
		order_by="fecha asc",
	)
	return [
		{"value": r.name, "label": f"{r.name} · {r.origen} → {r.destino} · {r.fecha} · {r.tipo_de_unidad or ''}"}
		for r in rows
		if not cotizaciones_cerradas(r.fecha_limite_cotizacion)
	]


@frappe.whitelist()
def mis_vehiculos_options():
	transportista = require_party("Supplier")
	rows = frappe.get_all(
		"Vehicle", filters={"custom_transportista": transportista}, fields=["name", "make", "model"], order_by="name"
	)
	return [{"value": r.name, "label": f"{r.name} · {r.make} {r.model}"} for r in rows]


@frappe.whitelist(methods=["POST"])
def aceptar_cotizacion(cotizacion):
	"""Customer accepts a carrier bid for one of their own trips. Returns the price-guard note, if any."""
	cliente = require_party("Customer")
	cot = frappe.get_doc("Cotizacion Transportista", cotizacion)
	if frappe.db.get_value("Viaje", cot.viaje, "cliente") != cliente:
		frappe.throw(_("Esta cotización no corresponde a uno de sus viajes."), frappe.PermissionError)
	cot.flags.ignore_permissions = True
	return {"viaje": cot.viaje, "aviso": cot.aceptar()}


@frappe.whitelist()
def comision_para_tarifa(tarifa, viaje=None):
	"""Carrier portal: the platform fee on a bid (shown before bidding). Reseller trips carry no platform fee: the
	carrier sells the freight to the trip's Company and invoices it the tarifa. With
	Configuracion Plataforma.mostrar_comision_transportista off, nothing but {"mostrar": false}."""
	transportista = require_party("Supplier")
	if not comisiones.mostrar_comision_transportista():
		return {"mostrar": False}
	if viaje and frappe.db.get_value("Viaje", viaje, "tier") == comisiones.TIER_RESELLER:
		return {"mostrar": True, "modelo": comisiones.MODELO_RESELLER, "porcentaje": 0, "comision": 0, "neto": flt(tarifa)}
	porcentaje = comisiones.porcentaje_comision_viaje(viaje, transportista) if viaje else comisiones.porcentaje_comision_vigente()
	comision = comisiones.monto_comision(tarifa, porcentaje)
	return {
		"mostrar": True,
		"modelo": comisiones.MODELO_MARKETPLACE,
		"porcentaje": porcentaje,
		"comision": comision,
		"neto": flt(tarifa) - comision,
	}


# carrier-driven tracking steps of the older portal buttons. Cancelado stays with ENFA / the Desk; Cerrado is reached by
# the carrier through api.cierre.cerrar_viaje (Phase 2B-1) or by staff in the Desk (Ruling 4, instructions-26123010).
TRANSICIONES_TRANSPORTISTA = {"Asignado": "En Transito", "En Transito": "Entregado"}


@frappe.whitelist(methods=["POST"])
def actualizar_estado_viaje(viaje, status):
	"""Carrier marks its own assigned trip En Transito, then Entregado (8.1 step 8)."""
	transportista = require_party("Supplier")
	doc = frappe.get_doc("Viaje", viaje)
	if doc.transportista != transportista:
		frappe.throw(_("Este viaje no está asignado a usted."), frappe.PermissionError)
	if TRANSICIONES_TRANSPORTISTA.get(doc.status) != status:
		frappe.throw(_("No se puede pasar el viaje de {0} a {1}.").format(_(doc.status), _(status)))
	if conductores.conductor_requerido(doc):
		# P7 (spec 16.4; review F1): the driver rule of api.transportista.avanzar_estado_operativo on the older buttons too
		frappe.throw(conductores.mensaje_conductor_requerido(), conductores.ConductorRequerido)
	doc.status = status
	doc.flags.ignore_permissions = True
	doc.save()
	return doc.status


def tasa_iva_informativa():
	return flt(frappe.db.get_single_value("Configuracion Plataforma", "porcentaje_iva_informativo"))


def con_iva(monto, tasa):
	"""LIVA 18-J fr. I: the offered price, its IVA and the total, shown separately (the transporter's IVA)."""
	iva = round(flt(monto) * tasa / 100, 2)
	return {"iva": iva, "total": flt(monto) + iva}


def viajes_del_cliente(cliente):
	"""The customer's own trips, plus Consolidado trips that carry one of its Sales Orders (tracking only)."""
	campos = ["name", "origen", "destino", "fecha", "tipo_de_unidad", "status", "precio_cliente", "moneda", "cliente",
	          "cotizacion_aceptada", "precio_estimado", "distancia_km", "fuente_estimado", "transportista",
	          "consolidado", "fecha_entrega", "cfdi_transportista_uuid"]
	viajes = frappe.get_all("Viaje", filters={"cliente": cliente}, fields=campos, order_by="fecha desc")
	consolidados = frappe.get_all(
		"Sales Order",
		filters={"customer": cliente, "custom_viaje": ["is", "set"], "docstatus": ["<", 2]},
		pluck="custom_viaje",
	)
	propios = {v.name for v in viajes}
	extra = [n for n in set(consolidados) if n not in propios]
	if extra:
		viajes += frappe.get_all(
			"Viaje", filters={"name": ["in", extra], "consolidado": 1}, fields=campos, order_by="fecha desc"
		)
	tasa = tasa_iva_informativa()
	folios = dict(
		frappe.get_all(
			"Cotizacion Flete",
			filters={"viaje": ["in", [v.name for v in viajes] or [""]], "custom_folio_publico": ["is", "set"]},
			fields=["viaje", "custom_folio_publico"],
			as_list=True,
		)
	)
	for v in viajes:
		v.es_propio = v.cliente == cliente
		v.folio = folios.get(v.name) if v.es_propio else None
		v.tasa_iva = tasa
		v.update({f"precio_{k}": val for k, val in con_iva(v.precio_cliente, tasa).items()})
		v.cotizaciones = []
		if v.es_propio:
			# the customer sees each offer's final price (precio_cliente), its IVA and total; never the carrier's
			# tarifa field or the platform commission (Bunny review 2026-12-14)
			v.cotizaciones = frappe.get_all(
				"Cotizacion Transportista",
				filters={"viaje": v.name, "status": ["in", ["Enviada", "Aceptada"]]},
				fields=["name", "transportista", "precio_cliente", "moneda", "status", "observaciones"],
				order_by="precio_cliente asc",
			)
			for c in v.cotizaciones:
				c.update(con_iva(c.precio_cliente, tasa))
	return viajes


def viajes_para_transportista(transportista):
	viajes = frappe.get_all(
		"Viaje",
		filters={"status": "Abierto"},
		fields=["name", "origen", "destino", "fecha", "tipo_de_unidad", "distancia_km", "carga", "fecha_limite_cotizacion"],
		order_by="fecha asc",
	)
	mias = {
		r.viaje: r
		for r in frappe.get_all(
			"Cotizacion Transportista",
			filters={"transportista": transportista},
			fields=["name", "viaje", "tarifa", "comision_estimada", "status"],
		)
	}
	for v in viajes:
		v.mi_cotizacion = mias.get(v.name)
		v.cerrado = cotizaciones_cerradas(v.fecha_limite_cotizacion)
		v.cierre = get_datetime(v.fecha_limite_cotizacion).strftime("%d/%m/%Y %H:%M") if v.fecha_limite_cotizacion else ""
	mis_cotizaciones = sorted(mias.values(), key=lambda r: r.name, reverse=True)
	return viajes, mis_cotizaciones


def viajes_asignados(transportista):
	"""The carrier's won trips that are still moving or recently delivered, with the next tracking step."""
	viajes = frappe.get_all(
		"Viaje",
		filters={"transportista": transportista, "status": ["in", ["Asignado", "En Transito", "Entregado"]]},
		fields=["name", "origen", "destino", "fecha", "status", "tarifa", "comision_monto", "moneda", "cliente"],
		order_by="fecha asc",
	)
	for v in viajes:
		v.siguiente = TRANSICIONES_TRANSPORTISTA.get(v.status)
		v.neto = flt(v.tarifa) - flt(v.comision_monto)
	return viajes
