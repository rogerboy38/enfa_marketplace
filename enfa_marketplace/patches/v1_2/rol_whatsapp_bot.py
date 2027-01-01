import frappe

from enfa_marketplace.api.whatsapp import ROL_BOT


def execute():
	"""Role of the dedicated WhatsApp (Kapso) API user (Spec v6 K3). No DocType permissions on purpose: the
	enfa_marketplace.api.whatsapp endpoints check this role and act on the caller's own records only."""
	if not frappe.db.exists("Role", ROL_BOT):
		frappe.get_doc({"doctype": "Role", "role_name": ROL_BOT, "desk_access": 0}).insert(ignore_permissions=True)
