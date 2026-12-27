"""P7 drivers (landing spec 16, instructions-26122617): the two Custom Fields on ERPNext's Driver and the staff's Desk
access to it.

- Driver.custom_rfc (Data) and Driver.custom_apto_medico_vence (Date): the EXPIRY DATE of the medical fitness only;
  the medical document is health data and is never stored. Created here with create_custom_fields(update=False), like
  User.custom_transportista (v1_2.transportista_admin), not as fixtures: a patch plus install.after_install reaches a
  fresh install too (fresh-install lesson of PR #5), while the app's other Custom Fields stay in
  fixtures/custom_field.json.
- ERPNext ships Driver with Fleet / Delivery roles only, so the platform staff could not open the records that the
  carriers create from the portal: Custom DocPerm rows give System Manager all and Operaciones read / write / create.
  The carriers themselves never get a DocType permission: the portal endpoints (api.conductores) check the owner and
  write with ignore_permissions.
- Viaje.conductor, Carta Porte.conductor and ENFA Settings.exigir_conductor / exigir_conductor_desde are DocType JSON
  fields (model sync), not patched here.

Idempotent: existing fields and permission rows are left as they are."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission, update_permission_property

CAMPOS = {
	"Driver": [
		{
			"fieldname": "custom_rfc",
			"label": "RFC",
			"fieldtype": "Data",
			"length": 13,
			"insert_after": "cell_number",
			"description": "RFC del conductor (12 o 13 caracteres). Nunca se publica.",
		},
		{
			"fieldname": "custom_apto_medico_vence",
			"label": "Apto médico vence",
			"fieldtype": "Date",
			"insert_after": "expiry_date",
			"description": "Solo la fecha de vencimiento del examen médico; el documento no se guarda (dato de salud).",
		},
	]
}
PERMISOS = (
	("System Manager", ("read", "write", "create", "delete")),
	("Operaciones", ("read", "write", "create")),
)


def execute():
	faltantes = [c for c in CAMPOS["Driver"] if not frappe.db.exists("Custom Field", f"Driver-{c['fieldname']}")]
	if faltantes:
		create_custom_fields({"Driver": faltantes}, update=False)
	for rol, ptypes in PERMISOS:
		if not frappe.db.exists("Role", rol):
			continue
		if not frappe.db.exists("Custom DocPerm", {"parent": "Driver", "role": rol, "permlevel": 0}):
			add_permission("Driver", rol, 0)
		for ptype in ptypes:
			update_permission_property("Driver", rol, 0, ptype, 1)
	frappe.clear_cache(doctype="Driver")
