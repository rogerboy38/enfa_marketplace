import frappe

from enfa_marketplace.api.whatsapp import ETAPA_COTIZAR


def execute():
	"""Sales Stage of a WhatsApp lead's Opportunity while it is being quoted (instructions-26121711)."""
	if not frappe.db.exists("Sales Stage", ETAPA_COTIZAR):
		frappe.get_doc({"doctype": "Sales Stage", "stage_name": ETAPA_COTIZAR}).insert(ignore_permissions=True)
