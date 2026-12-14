import frappe


def execute():
	"""New Single fields get no stored default on existing sites: seed ENFA Settings.umbral_aviso_precio from the
	DocType default (25) unless an admin already set a value (0 included)."""
	existe = frappe.db.sql(
		"select 1 from `tabSingles` where doctype = 'ENFA Settings' and field = 'umbral_aviso_precio'"
	)
	if not existe:
		default = frappe.get_meta("ENFA Settings").get_field("umbral_aviso_precio").default
		frappe.db.set_single_value("ENFA Settings", "umbral_aviso_precio", default)
