import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

SEMILLAS = (("dias_promocion_por_referido", 5), ("tope_dias_promocion_referidos", 0))


def _campos(parte):
	"""Referrer summary fields (enfa_marketplace.referidos keeps them); the labels say who refers on each form. They
	close the Tax tab (after tax_withholding_group), so no standard field falls into the new section."""
	return [
		{
			"fieldname": "custom_section_referidos",
			"fieldtype": "Section Break",
			"label": "Promoción por referidos",
			"insert_after": "tax_withholding_group",
			"collapsible": 1,
		},
		{
			"fieldname": "custom_referidos_count",
			"fieldtype": "Int",
			"label": "Referidos acreditados",
			"insert_after": "custom_section_referidos",
			"read_only": 1,
			"no_copy": 1,
			"description": f"Números nuevos registrados por WhatsApp con el código de este {parte} (Referido Promocion acreditados).",
		},
		{
			"fieldname": "custom_dias_promocion_acumulados",
			"fieldtype": "Int",
			"label": "Días de promoción acumulados",
			"insert_after": "custom_referidos_count",
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_column_break_referidos",
			"fieldtype": "Column Break",
			"insert_after": "custom_dias_promocion_acumulados",
		},
		{
			"fieldname": "custom_promocion_free_hasta",
			"fieldtype": "Date",
			"label": "Promoción Free hasta",
			"insert_after": "custom_column_break_referidos",
			"no_copy": 1,
			"description": "Fin de la ventana de promoción Free ganada por referidos: cada acreditación suma días a partir de hoy "
			"o de esta fecha, la que sea mayor.",
		},
	]


CAMPOS = {"Customer": _campos("cliente"), "Supplier": _campos("transportista")}


def execute():
	"""instructions-26122201/04: seed the referral days (5) and the cap (0 = none) when the rows are empty, and add the
	referrer summary fields to Customer and Supplier when absent. Created here, not as fixtures, so a fresh install has
	them before the first referral; values and fields a site already has are never touched. No reload_doc (it would
	commit): the ENFA Settings fields are synced before post_model_sync patches."""
	for campo, valor in SEMILLAS:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	faltantes = {}
	for doctype, campos in CAMPOS.items():
		nuevos = [c for c in campos if not frappe.db.exists("Custom Field", f"{doctype}-{c['fieldname']}")]
		if nuevos:
			faltantes[doctype] = nuevos
	if faltantes:
		create_custom_fields(faltantes, update=False)
	frappe.clear_cache(doctype="ENFA Settings")
