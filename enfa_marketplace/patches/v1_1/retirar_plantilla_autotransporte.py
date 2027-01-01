import frappe

from enfa_marketplace.impuestos import TEMPLATE_AUTOTRANSPORTE


def execute():
	"""Spec v5 (13.1): disable the flat -4 % ISR template (never delete it: submitted documents may reference it)
	and clear it from draft Viaje Sales Orders and Sales Invoices."""
	templates = frappe.get_all(
		"Sales Taxes and Charges Template", filters={"title": TEMPLATE_AUTOTRANSPORTE}, pluck="name"
	)
	for name in templates:
		frappe.db.set_value("Sales Taxes and Charges Template", name, {"disabled": 1, "is_default": 0})
	if not templates:
		return
	for doctype in ("Sales Order", "Sales Invoice"):
		for name in frappe.get_all(
			doctype, filters={"docstatus": 0, "taxes_and_charges": ["in", templates]}, pluck="name"
		):
			try:
				doc = frappe.get_doc(doctype, name)
				doc.taxes_and_charges = None
				doc.set("taxes", [])
				doc.flags.ignore_permissions = True
				doc.save()
			except Exception:
				frappe.log_error(title=f"retirar_plantilla_autotransporte {doctype} {name}", message=frappe.get_traceback())
