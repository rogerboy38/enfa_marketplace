import frappe

CARRIER_SUPPLIER_GROUP = "Carrier"


def after_install():
	ensure_carrier_supplier_group()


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
