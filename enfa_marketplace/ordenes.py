"""ERPNext documents created when a carrier's bid is accepted (Spec v6, 8). The branch is the business model of the
trip's Company (Company.custom_modelo_negocio, mirrored in Viaje.tier):

Marketplace: a submitted tracking Sales Order (third-party, never invoiced by the platform, net) and a draft
commission Sales Invoice to the transporter. No Purchase Order: the platform never buys freight (Rule 6).
Reseller: the Company buys and resells the freight: a draft net Purchase Order to the transporter (rate = tarifa)
and a draft net Sales Order to the customer (rate = precio_cliente, the reseller's price). No commission invoice.
Taxes go on the invoices only, from the Company's ENFA Tax Matrix (9).
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from enfa_marketplace import comisiones

ROL_OPERACIONES = "Operaciones"


def item_servicio_flete():
	item = frappe.db.get_single_value("ENFA Settings", "item_servicio_flete")
	if not item:
		frappe.throw(_("Configure el Artículo de Servicio de Flete en ENFA Settings."))
	return item


def crear_ordenes(viaje, cotizacion):
	"""Acceptance can come from a customer's portal user, so every document skips permission checks:
	flags.ignore_permissions also reaches ERPNext's party lookup in set_missing_values. ERPNext v16 additionally
	checks Item read permission inside get_item_details regardless of flags, so the documents are built as
	Administrator (the permission check already happened in aceptar()); the accepting user is recorded on the
	Viaje timeline."""
	usuario = frappe.session.user
	if usuario == "Administrator":
		return _crear_ordenes(viaje, cotizacion)
	frappe.set_user("Administrator")
	try:
		return _crear_ordenes(viaje, cotizacion)
	finally:
		frappe.set_user(usuario)
		viaje.add_comment("Info", _("Cotización {0} aceptada por {1}.").format(cotizacion.name, usuario))


def _crear_ordenes(viaje, cotizacion):
	if viaje.tier == comisiones.TIER_MARKETPLACE:
		so = crear_orden_venta(viaje, cotizacion, terceros=True)
		viaje.db_set({"sales_order": so, "factura_comision": comisiones.crear_factura_comision(viaje)})
	else:
		viaje.db_set(
			{
				"sales_order": crear_orden_venta(viaje, cotizacion, terceros=False),
				"purchase_order": _insertar_orden_compra(viaje, ignore_permissions=True),
			}
		)
	return viaje.sales_order


def crear_orden_venta(viaje, cotizacion, terceros):
	"""Net Sales Order for the trip. terceros=1 (Marketplace): tracking order at the accepted tarifa, submitted at
	once and closed with the trip. terceros=0 (Reseller): the Company's draft order at precio_cliente."""
	fecha = max(getdate(viaje.fecha), getdate(today()))
	so = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": viaje.cliente,
			"company": viaje.company,
			"transaction_date": today(),
			"delivery_date": fecha,
			"currency": cotizacion.moneda,
			"custom_viaje": viaje.name,
			"custom_orden_de_terceros": 1 if terceros else 0,
			"items": [
				{
					"item_code": item_servicio_flete(),
					"qty": 1,
					"rate": cotizacion.tarifa if terceros else viaje.precio_cliente,
					"delivery_date": fecha,
					"description": _("Flete {0}: {1} → {2} ({3}) · {4}").format(
						viaje.name, viaje.origen, viaje.destino, viaje.fecha, viaje.tipo_de_unidad or ""
					),
				}
			],
		}
	)
	so.flags.ignore_permissions = True
	so.set_missing_values()
	so.insert(ignore_permissions=True)
	if terceros:
		so.submit()
	return so.name


def crear_orden_compra(viaje):
	"""Staff only (Operaciones / System Manager): re-create the draft net Purchase Order of a Reseller trip, e.g.
	after the one made at acceptance was cancelled. Marketplace trips never get one (Rule 6)."""
	frappe.only_for([ROL_OPERACIONES, "System Manager"])
	if viaje.tier != comisiones.TIER_RESELLER:
		frappe.throw(_("Viaje Marketplace: la plataforma no compra flete; no se crea Orden de Compra."))
	if not viaje.cotizacion_aceptada or viaje.status in ("Abierto", "Cancelado"):
		frappe.throw(_("El viaje necesita una cotización aceptada y no estar cancelado."))
	if viaje.purchase_order and frappe.db.get_value("Purchase Order", viaje.purchase_order, "docstatus") != 2:
		frappe.throw(_("El viaje ya tiene la Orden de Compra {0}.").format(viaje.purchase_order))
	po = _insertar_orden_compra(viaje, ignore_permissions=False)  # the staff user's own permissions apply
	viaje.db_set("purchase_order", po)
	return po


def _insertar_orden_compra(viaje, ignore_permissions):
	"""Draft net Purchase Order, the trip's Company → the transporter, at the accepted tarifa."""
	fecha = max(getdate(viaje.fecha), getdate(today()))
	po = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": viaje.transportista,
			"company": viaje.company,
			"transaction_date": today(),
			"schedule_date": fecha,
			"currency": viaje.moneda,
			"custom_viaje": viaje.name,
			"items": [
				{
					"item_code": item_servicio_flete(),
					"qty": 1,
					"rate": viaje.tarifa,
					"schedule_date": fecha,
					"description": _("Flete {0}: {1} → {2} ({3}) · {4}").format(
						viaje.name, viaje.origen, viaje.destino, viaje.fecha, viaje.tipo_de_unidad or ""
					),
				}
			],
		}
	)
	if ignore_permissions:
		# acceptance can come from the customer's portal user; flags.ignore_permissions also reaches the
		# supplier lookup in set_missing_values
		po.flags.ignore_permissions = True
		po.set_missing_values()
	po.insert(ignore_permissions=ignore_permissions)
	return po.name


def validar_orden_de_terceros(doc, method=None):
	"""Sales Invoice / Delivery Note validate: a Free-tier tracking order is the transporter's freight, which the
	transporter invoices itself; the platform never bills or delivers against it (8.2)."""
	campo = "sales_order" if doc.doctype == "Sales Invoice" else "against_sales_order"
	ordenes = {row.get(campo) for row in doc.get("items") or [] if row.get(campo)}
	for so in ordenes:
		if frappe.db.get_value("Sales Order", so, "custom_orden_de_terceros"):
			frappe.throw(
				_("{0} es una orden de terceros: el transportista factura el flete.").format(so),
				title=_("Orden de terceros"),
			)


def validar_orden_consolidada(doc, method=None):
	"""Sales Order validate: only a Consolidado Viaje may carry more than one Sales Order (one per customer
	sharing the truck); the order mirrors the trip's tracking status."""
	if not doc.get("custom_viaje"):
		return
	viaje = frappe.db.get_value(
		"Viaje", doc.custom_viaje, ["status", "consolidado", "sales_order"], as_dict=True
	)
	if not viaje:
		return
	if viaje.sales_order and viaje.sales_order != doc.name and not viaje.consolidado:
		frappe.throw(
			_("El viaje {0} ya tiene la orden {1}. Marque el viaje como Consolidado para agregar más órdenes.").format(
				doc.custom_viaje, viaje.sales_order
			)
		)
	doc.custom_estado_viaje = viaje.status
