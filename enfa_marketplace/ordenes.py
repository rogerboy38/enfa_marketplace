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

	Acceptance can come from a customer's portal user, so both orders skip permission checks:
	flags.ignore_permissions also reaches ERPNext's party lookup in set_missing_values.
	"""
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
	po.flags.ignore_permissions = True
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
				# the customer pays the estimate shown when requesting (portal trips), else the quote's customer price
				{"item_code": item, "qty": 1, "rate": viaje.precio_estimado or cotizacion.precio_cliente, "delivery_date": fecha,
				 "description": descripcion}
			],
		}
	)
	so.flags.ignore_permissions = True
	so.set_missing_values()
	so.insert(ignore_permissions=True)

	viaje.db_set({"purchase_order": po.name, "sales_order": so.name, "company": company})
	return po.name, so.name
