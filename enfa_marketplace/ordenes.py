"""Standard ERPNext orders for an assigned Viaje: Purchase Order to the carrier (cost), Sales Order to the customer (revenue)."""

import frappe
from frappe import _
from frappe.utils import getdate, today


def item_servicio_flete():
	item = frappe.db.get_single_value("ENFA Settings", "item_servicio_flete")
	if not item:
		frappe.throw(_("Configure el Artículo de Servicio de Flete en ENFA Settings."))
	return item


def crear_ordenes(viaje, cotizacion):
	"""Draft PO (carrier tarifa) + draft SO (precio al cliente), linked both ways with the Viaje.

	Runs as Administrator: acceptance can come from a customer's portal user, and ERPNext's
	set_missing_values checks the current user's read permission on the Supplier / Customer.
	"""
	usuario = frappe.session.user
	frappe.set_user("Administrator")
	try:
		return _crear_ordenes(viaje, cotizacion)
	finally:
		frappe.set_user(usuario)


def _crear_ordenes(viaje, cotizacion):
	item = item_servicio_flete()
	company = viaje.company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
		"Global Defaults", "default_company"
	)
	fecha = max(getdate(viaje.fecha), getdate(today()))
	descripcion = _("Flete {0}: {1} → {2} ({3}) · {4}").format(
		viaje.name, viaje.origen, viaje.destino, viaje.fecha, viaje.tipo_de_unidad or ""
	)

	po = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": cotizacion.transportista,
			"company": company,
			"transaction_date": today(),
			"schedule_date": fecha,
			"currency": cotizacion.moneda,
			"custom_viaje": viaje.name,
			"items": [
				{"item_code": item, "qty": 1, "rate": cotizacion.tarifa, "schedule_date": fecha,
				 "description": descripcion}
			],
		}
	)
	po.set_missing_values()
	po.insert(ignore_permissions=True)

	so = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": viaje.cliente,
			"company": company,
			"transaction_date": today(),
			"delivery_date": fecha,
			"currency": cotizacion.moneda,
			"custom_viaje": viaje.name,
			"items": [
				{"item_code": item, "qty": 1, "rate": cotizacion.precio_cliente, "delivery_date": fecha,
				 "description": descripcion}
			],
		}
	)
	so.set_missing_values()
	so.insert(ignore_permissions=True)

	viaje.db_set({"purchase_order": po.name, "sales_order": so.name, "company": company})
	return po.name, so.name
