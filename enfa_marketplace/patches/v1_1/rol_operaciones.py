import frappe
from frappe.permissions import add_permission, update_permission_property

from enfa_marketplace.ordenes import ROL_OPERACIONES

# staff access for the Operaciones role (Bunny review 2026-12-14: Purchase Orders are created by staff only)
PERMISOS = {
	"Viaje": ("read", "write", "create"),
	"Cotizacion Transportista": ("read", "write", "create"),
	"Carta Porte": ("read", "write", "create"),
	"Cotizacion Flete": ("read",),
	"Purchase Order": ("read", "write", "create"),
	# masters ERPNext reads while building the order
	"Supplier": ("read",),
	"Customer": ("read",),
	"Item": ("read",),
	"Vehicle": ("read",),
}


def execute():
	if not frappe.db.exists("Role", ROL_OPERACIONES):
		frappe.get_doc({"doctype": "Role", "role_name": ROL_OPERACIONES, "desk_access": 1}).insert(ignore_permissions=True)
	for doctype, rights in PERMISOS.items():
		if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": ROL_OPERACIONES, "permlevel": 0}):
			continue
		add_permission(doctype, ROL_OPERACIONES, 0)
		for right in rights:
			update_permission_property(doctype, ROL_OPERACIONES, 0, right, 1)
