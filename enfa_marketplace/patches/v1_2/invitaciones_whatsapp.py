import frappe

from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import (
	TEXTO_COMPARTIR_DEFAULT,
	TEXTO_INVITACION_DEFAULT,
)

SEMILLAS = (
	("mensaje_invitacion_whatsapp", TEXTO_INVITACION_DEFAULT),
	("mensaje_compartir_invitacion", TEXTO_COMPARTIR_DEFAULT),
)


def execute():
	"""Seed the invitation texts (instructions-26122203/04) when the rows are empty; texts staff already set are kept.
	The destination number (whatsapp_invitaciones) is never seeded: each site points its links where it should (the
	Meta sandbox on the test site, the production line when Meta confirms)."""
	for campo, valor in SEMILLAS:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	frappe.clear_cache(doctype="ENFA Settings")
