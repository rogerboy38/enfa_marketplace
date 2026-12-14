"""Platform fee (Spec v5, 2.10 and 8): tier of a trip, commission tiers, the transporter's billing Customer,
the commission Sales Invoice and the trip-status side effects (submit / delete the invoice, close the SO).

Free tier (Marketplace) = a Viaje of Configuracion Plataforma.company_plataforma. The transporter is the merchant
of the freight; the platform only books its commission (Rule 6). Rates are DATA in Configuracion Plataforma.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, today

TIER_MARKETPLACE = "Marketplace"
TIER_TENANT = "Tenant"
TIPO_FACTURA_COMISION = "Comision Plataforma"


def config():
	return frappe.get_cached_doc("Configuracion Plataforma")


def company_plataforma():
	return config().company_plataforma or frappe.db.get_single_value("Global Defaults", "default_company")


def tier_de_company(company):
	return TIER_MARKETPLACE if company and company == company_plataforma() else TIER_TENANT


def transportistas_activos(grupo=None):
	grupo = grupo or config().grupo_transportistas
	return frappe.db.count("Supplier", {"supplier_group": grupo, "disabled": 0}) if grupo else 0


def porcentaje_por_tramo(cfg, activos):
	"""The tier whose [desde, hasta] holds the active transporter count (hasta 0 = no limit), else the default %."""
	for t in sorted(cfg.tramos_comision, key=lambda t: cint(t.desde_usuarios)):
		hasta = cint(t.hasta_usuarios) or float("inf")
		if cint(t.desde_usuarios) <= activos <= hasta:
			return flt(t.porcentaje_comision)
	return flt(cfg.porcentaje_comision)


def porcentaje_comision_vigente():
	cfg = config()
	return porcentaje_por_tramo(cfg, transportistas_activos(cfg.grupo_transportistas))


def monto_comision(tarifa, porcentaje):
	return round(flt(tarifa) * flt(porcentaje) / 100, 2)


def cliente_comision(transportista):
	"""Customer used to bill the commission to a transporter: Supplier.custom_cliente_comision, created on first
	use (same name, RFC, regime, billing address) with a standard Party Link Supplier → Customer."""
	cliente = frappe.db.get_value("Supplier", transportista, "custom_cliente_comision")
	if cliente and frappe.db.exists("Customer", cliente):
		return cliente
	cliente = frappe.db.get_value(
		"Party Link", {"primary_role": "Supplier", "primary_party": transportista, "secondary_role": "Customer"},
		"secondary_party",
	)
	if not cliente:
		sup = frappe.get_doc("Supplier", transportista)
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": sup.supplier_name,
				"customer_type": "Individual" if sup.supplier_type == "Individual" else "Company",
				"customer_group": _grupo_clientes(),
				"territory": frappe.db.get_single_value("Selling Settings", "territory") or _hoja("Territory"),
				"tax_id": sup.tax_id,
				"custom_regimen_fiscal": sup.get("custom_regimen_fiscal"),
			}
		)
		customer.flags.ignore_permissions = True
		customer.insert(ignore_permissions=True)
		cliente = customer.name
		_compartir_direccion(transportista, cliente)
		frappe.get_doc(
			{
				"doctype": "Party Link",
				"primary_role": "Supplier",
				"primary_party": transportista,
				"secondary_role": "Customer",
				"secondary_party": cliente,
			}
		).insert(ignore_permissions=True)
	frappe.db.set_value("Supplier", transportista, "custom_cliente_comision", cliente, update_modified=False)
	return cliente


def _hoja(doctype):
	return frappe.db.get_value(doctype, {"is_group": 0}, "name", order_by="lft")


def _grupo_clientes():
	return frappe.db.get_single_value("Selling Settings", "customer_group") or _hoja("Customer Group")


def _compartir_direccion(transportista, cliente):
	"""Link the transporter's addresses to its billing Customer (CFDI 4.0 receiver: fiscal postal code)."""
	direcciones = frappe.get_all(
		"Dynamic Link",
		filters={"parenttype": "Address", "link_doctype": "Supplier", "link_name": transportista},
		pluck="parent",
	)
	for name in direcciones:
		address = frappe.get_doc("Address", name)
		address.append("links", {"link_doctype": "Customer", "link_name": cliente})
		address.flags.ignore_permissions = True
		address.save(ignore_permissions=True)


def crear_factura_comision(viaje):
	"""Draft commission Sales Invoice, platform company → the transporter's Customer, for comision_monto."""
	cfg = config()
	if not (cfg.item_comision and cfg.company_plataforma):
		frappe.throw(_("Configure el artículo de comisión y la empresa plataforma en Configuracion Plataforma."))
	descripcion = _("Comisión plataforma · {0} · {1} → {2}").format(viaje.name, viaje.origen, viaje.destino)
	item = {"item_code": cfg.item_comision, "qty": 1, "rate": viaje.comision_monto, "description": descripcion}
	if cfg.cuenta_comision:
		item["income_account"] = cfg.cuenta_comision
	si = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": cfg.company_plataforma,
			"customer": cliente_comision(viaje.transportista),
			"posting_date": today(),
			"currency": viaje.moneda,
			"custom_viaje": viaje.name,
			"custom_tipo_factura": TIPO_FACTURA_COMISION,
			"items": [item],
		}
	)
	si.flags.ignore_permissions = True
	si.set_missing_values()
	si.insert(ignore_permissions=True)
	if cfg.momento_factura_comision == "Al aceptar":
		emitir_factura_comision(si.name)
	return si.name


def emitir_factura_comision(factura):
	"""Submit the draft commission invoice. A failure is logged and the draft stays for the accountant, so the
	trip status change (done by a transporter or a customer) is never blocked by an accounting error."""
	if not factura or frappe.db.get_value("Sales Invoice", factura, "docstatus") != 0:
		return
	frappe.db.savepoint("enfa_comision")
	try:
		si = frappe.get_doc("Sales Invoice", factura)
		si.flags.ignore_permissions = True
		si.submit()
	except Exception:
		frappe.db.rollback(save_point="enfa_comision")
		frappe.log_error(title=f"ENFA factura de comisión {factura}", message=frappe.get_traceback())
		frappe.clear_last_message()


def al_cambiar_estado(viaje, estado_anterior):
	"""Viaje.on_update: platform documents follow the trip (8.1 steps 8 and 11, cancellation)."""
	if viaje.status == estado_anterior or viaje.tier != TIER_MARKETPLACE:
		return
	if viaje.status == "Entregado" and config().momento_factura_comision == "Al entregar":
		emitir_factura_comision(viaje.factura_comision)
	elif viaje.status == "Cancelado" and viaje.factura_comision:
		if frappe.db.get_value("Sales Invoice", viaje.factura_comision, "docstatus") == 0:
			factura = viaje.factura_comision
			viaje.db_set("factura_comision", None)
			frappe.delete_doc("Sales Invoice", factura, ignore_permissions=True)
		# a submitted (stamped) commission CFDI is never cancelled automatically: the accountant decides (8.1)
	if viaje.status in ("Cerrado", "Cancelado"):
		cerrar_orden_seguimiento(viaje)


def cerrar_orden_seguimiento(viaje):
	for name in frappe.get_all(
		"Sales Order",
		filters={"custom_viaje": viaje.name, "custom_orden_de_terceros": 1, "docstatus": 1, "status": ["!=", "Closed"]},
		pluck="name",
	):
		so = frappe.get_doc("Sales Order", name)
		so.flags.ignore_permissions = True
		so.update_status("Closed")
