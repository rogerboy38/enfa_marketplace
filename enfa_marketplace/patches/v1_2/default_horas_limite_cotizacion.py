import frappe


def execute():
	"""New Single fields get no stored default on existing sites: seed Configuracion Plataforma.horas_limite_cotizacion
	from the DocType default (24) unless an admin already set a value (0 included)."""
	existe = frappe.db.sql(
		"select 1 from `tabSingles` where doctype = 'Configuracion Plataforma' and field = 'horas_limite_cotizacion'"
	)
	if not existe:
		default = frappe.get_meta("Configuracion Plataforma").get_field("horas_limite_cotizacion").default
		frappe.db.set_single_value("Configuracion Plataforma", "horas_limite_cotizacion", default)
