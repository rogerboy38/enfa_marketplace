import frappe

from enfa_marketplace.impuestos import TEMPLATE_TITLE


def execute():
	"""Draft Viaje Sales Orders created while taxes were applied on the order go back to price only.

	Submitted orders are left untouched (they are records of what was agreed); their invoices inherit
	the order's taxes as usual.
	"""
	if frappe.db.get_single_value("ENFA Settings", "impuestos_en_orden_de_venta"):
		return
	names = frappe.get_all(
		"Sales Order",
		filters={"docstatus": 0, "custom_viaje": ["is", "set"], "taxes_and_charges": ["like", f"{TEMPLATE_TITLE}%"]},
		pluck="name",
	)
	for name in names:
		so = frappe.get_doc("Sales Order", name)
		so.taxes_and_charges = None
		so.set("taxes", [])
		so.flags.ignore_permissions = True
		so.save()
