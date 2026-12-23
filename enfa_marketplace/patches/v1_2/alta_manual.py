import frappe

from enfa_marketplace.alta_manual import HORAS_REAVISO_DEFAULT, MENSAJE_USUARIO_DEFAULT, ROL_AVISO_DEFAULT

SEMILLAS = (
	("rol_aviso_alta_manual", ROL_AVISO_DEFAULT),
	("horas_reaviso_alta_manual", HORAS_REAVISO_DEFAULT),
	("mensaje_alta_manual_usuario", MENSAJE_USUARIO_DEFAULT),
)


def execute():
	"""Seed the manual-onboarding bridge settings (instructions-26122212/13) when the rows are empty: the desk role
	that receives the panel alert, the re-alert interval and the text the bot gives the user. The admin WhatsApp
	number and the WhatsApp switch are never seeded (no sandbox number as a default destination); staff sets them."""
	for campo, valor in SEMILLAS:
		if campo == "rol_aviso_alta_manual" and not frappe.db.exists("Role", valor):
			continue
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	frappe.clear_cache(doctype="ENFA Settings")
