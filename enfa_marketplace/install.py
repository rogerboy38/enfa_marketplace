import frappe

CARRIER_SUPPLIER_GROUP = "Carrier"


ITEM_SERVICIO_FLETE = "SERV-FLETE"


def after_install():
	ensure_carrier_supplier_group()
	ensure_item_servicio_flete()
	from enfa_marketplace.impuestos import ensure_for_default_company

	ensure_for_default_company()


def ensure_carrier_supplier_group():
	if frappe.db.exists("Supplier Group", CARRIER_SUPPLIER_GROUP):
		return
	parent = "All Supplier Groups" if frappe.db.exists("Supplier Group", "All Supplier Groups") else None
	frappe.get_doc(
		{
			"doctype": "Supplier Group",
			"supplier_group_name": CARRIER_SUPPLIER_GROUP,
			"parent_supplier_group": parent,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)


def ensure_item_servicio_flete():
	"""Non-stock service item used on the marketplace Purchase / Sales Orders; set in ENFA Settings."""
	if frappe.db.get_single_value("ENFA Settings", "item_servicio_flete"):
		return
	if not frappe.db.exists("Item", ITEM_SERVICIO_FLETE):
		item_group = "Services" if frappe.db.exists("Item Group", "Services") else frappe.db.get_value(
			"Item Group", {"parent_item_group": ["in", ["", None]]}, "name"
		)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ITEM_SERVICIO_FLETE,
				"item_name": "Servicio de Flete",
				"item_group": item_group,
				"stock_uom": "Nos" if frappe.db.exists("UOM", "Nos") else "Unit",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 1,
				"include_item_in_manufacturing": 0,
				"description": "Servicio de autotransporte de carga (marketplace ENFA)",
			}
		).insert(ignore_permissions=True)
	frappe.db.set_single_value("ENFA Settings", "item_servicio_flete", ITEM_SERVICIO_FLETE)
