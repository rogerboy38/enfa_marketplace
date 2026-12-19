import frappe

# the customer's explicit acceptance replies over WhatsApp (instructions-26121805); staff edit them in ENFA Settings
PALABRAS_INICIALES = """Aceptada
Acepto
Sí acepto
Aceptar"""


def execute():
	"""Seed ENFA Settings.palabras_aceptacion_cliente; a list staff already edited is kept."""
	frappe.reload_doc("enfa_marketplace", "doctype", "enfa_settings")
	if not (frappe.db.get_single_value("ENFA Settings", "palabras_aceptacion_cliente") or "").strip():
		frappe.db.set_single_value("ENFA Settings", "palabras_aceptacion_cliente", PALABRAS_INICIALES)
