import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission, update_permission_property

from enfa_marketplace.enfa_marketplace.doctype.solicitud_correccion_estado_viaje.solicitud_correccion_estado_viaje import (
	ROL_ADMIN,
)

# the carrier a desk user acts for; created here (not a fixture) so it exists on every site before the role is used
CAMPO_USUARIO = {
	"User": [
		{
			"fieldname": "custom_transportista",
			"label": "Transportista (ENFA)",
			"fieldtype": "Link",
			"options": "Supplier",
			"insert_after": "user_type",
			"description": "Transportista por el que actúa este usuario en ENFA: con el rol Transportista Admin solicita y "
			"aprueba correcciones del estado operativo de los viajes de ese transportista.",
		}
	]
}


def execute():
	"""Role Transportista Admin (desk), User.custom_transportista (only if absent) and the role's `select` on Viaje
	(instructions-26122001). The Viaje grant is a Custom DocPerm, like rol_operaciones: the site's Viaje permissions
	are custom, so a JSON permission would be ignored; it is select only (no read), and the Viaje permission query in
	hooks.py limits it to the admin's own trips."""
	if not frappe.db.exists("Role", ROL_ADMIN):
		frappe.get_doc({"doctype": "Role", "role_name": ROL_ADMIN, "desk_access": 1}).insert(ignore_permissions=True)
	if not frappe.db.exists("Custom Field", "User-custom_transportista"):
		create_custom_fields(CAMPO_USUARIO, update=False)
	if not frappe.db.exists("Custom DocPerm", {"parent": "Viaje", "role": ROL_ADMIN, "permlevel": 0}):
		add_permission("Viaje", ROL_ADMIN, 0, ptype="select")
	# a new Custom DocPerm comes with read=1 by default: select only, nothing else
	update_permission_property("Viaje", ROL_ADMIN, 0, "select", 1)
	update_permission_property("Viaje", ROL_ADMIN, 0, "read", 0)
