import frappe

# common throwaway-mail services; staff edit the list in ENFA Settings (data, not code)
DOMINIOS_INICIALES = """mailinator.com
guerrillamail.com
guerrillamail.net
sharklasers.com
grr.la
10minutemail.com
temp-mail.org
tempmail.com
tempmailo.com
yopmail.com
trashmail.com
getnada.com
dispostable.com
maildrop.cc
throwawaymail.com
fakeinbox.com
mintemail.com
emailondeck.com
mohmal.com
moakt.com"""


def execute():
	"""Seed ENFA Settings.dominios_correo_desechable for the widget's email check (instructions-26121715); a list
	staff already edited is kept."""
	frappe.reload_doc("enfa_marketplace", "doctype", "enfa_settings")
	if not (frappe.db.get_single_value("ENFA Settings", "dominios_correo_desechable") or "").strip():
		frappe.db.set_single_value("ENFA Settings", "dominios_correo_desechable", DOMINIOS_INICIALES)
