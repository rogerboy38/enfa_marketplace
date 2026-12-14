"""Portal helpers: map the logged-in website user to their Customer / Supplier and serve their own data only."""

import frappe
from frappe import _


def get_party(party_type, user=None):
	"""Customer or Supplier linked to the user (Portal Users table first, then Contact links)."""
	user = user or frappe.session.user
	if user == "Guest":
		return None
	party = frappe.db.get_value("Portal User", {"parenttype": party_type, "user": user}, "parent")
	if party:
		return party
	rows = frappe.db.sql(
		"""select dl.link_name from `tabContact` c
		join `tabDynamic Link` dl on dl.parent = c.name and dl.parenttype = 'Contact'
		where c.user = %s and dl.link_doctype = %s limit 1""",
		(user, party_type),
	)
	return rows[0][0] if rows else None


def require_party(party_type):
	party = get_party(party_type)
	if not party:
		label = _("cliente") if party_type == "Customer" else _("transportista")
		frappe.throw(
			_("Su usuario no está vinculado a un {0} de ENFA. Contacte a ENFA.").format(label), frappe.PermissionError
		)
	return party


@frappe.whitelist()
def viajes_abiertos_options():
	require_party("Supplier")
	rows = frappe.get_all(
		"Viaje",
		filters={"status": "Abierto"},
		fields=["name", "origen", "destino", "fecha", "tipo_de_unidad"],
		order_by="fecha asc",
	)
	return [
		{"value": r.name, "label": f"{r.name} · {r.origen} → {r.destino} · {r.fecha} · {r.tipo_de_unidad or ''}"}
		for r in rows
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
	"""Customer accepts a carrier quote for one of their own trips."""
	cliente = require_party("Customer")
	cot = frappe.get_doc("Cotizacion Transportista", cotizacion)
	if frappe.db.get_value("Viaje", cot.viaje, "cliente") != cliente:
		frappe.throw(_("Esta cotización no corresponde a uno de sus viajes."), frappe.PermissionError)
	cot.flags.ignore_permissions = True
	cot.aceptar()
	return cot.viaje


def viajes_del_cliente(cliente):
	viajes = frappe.get_all(
		"Viaje",
		filters={"cliente": cliente},
		fields=["name", "origen", "destino", "fecha", "tipo_de_unidad", "status", "precio_cliente", "moneda",
		        "cotizacion_aceptada", "precio_estimado", "distancia_km", "fuente_estimado"],
		order_by="fecha desc",
	)
	for v in viajes:
		v.cotizaciones = frappe.get_all(
			"Cotizacion Transportista",
			filters={"viaje": v.name, "status": ["in", ["Enviada", "Aceptada"]]},
			fields=["name", "transportista", "vehiculo", "tarifa", "precio_cliente", "moneda", "status", "observaciones"],
			order_by="tarifa asc",
		)
	return viajes


def viajes_para_transportista(transportista):
	viajes = frappe.get_all(
		"Viaje",
		filters={"status": "Abierto"},
		fields=["name", "origen", "destino", "fecha", "tipo_de_unidad", "distancia_km", "carga"],
		order_by="fecha asc",
	)
	mias = {
		r.viaje: r
		for r in frappe.get_all(
			"Cotizacion Transportista",
			filters={"transportista": transportista},
			fields=["name", "viaje", "tarifa", "status"],
		)
	}
	for v in viajes:
		v.mi_cotizacion = mias.get(v.name)
	mis_cotizaciones = sorted(mias.values(), key=lambda r: r.name, reverse=True)
	return viajes, mis_cotizaciones
