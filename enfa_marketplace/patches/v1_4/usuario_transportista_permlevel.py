# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""User.custom_transportista at permlevel 1 (instructions-26122417, security ticket).

The field names the carrier a desk user acts for and is trusted by solicitud_correccion_estado_viaje.py
(transportista_de: trip-correction approvals) and api/whatsapp.py (carrier identity of an admin by phone); Landing P2
F2 stopped trusting it for draft previews. It was created by patches/v1_2/transportista_admin.py at permlevel 0, so
any signed-in user who can save its own User record could point it at any carrier. This patch:

1. ensures the Custom Field exists (same definition as the v1_2 patch);
2. moves it to permlevel 1 — on User only System Manager holds a permlevel-1 write rule, so other users' edits are
   reset by Document.validate_higher_perm_levels — and refreshes the User meta cache;
3. audits the existing user -> supplier mapping to Error Log (title "user_transportista_audit") without changing it;
   the migrate output prints only the count and redacted user ids, and the Error Log row is temporary (Log Settings
   clears it after the site's retention period), so the owner reads it soon after the migrate.

Idempotent: a second run finds permlevel 1 and does nothing (no second audit row). Fresh installs never run patches
(they are marked as executed), so install.py calls execute() right after the v1_2 transportista_admin patch that
creates the field. The WhatsApp lookup's missing role check and the existing values are follow-ups for the owner."""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission, update_permission_property

CAMPO = "User-custom_transportista"
PERMLEVEL = 1
TITULO_AUDITORIA = "user_transportista_audit"
ROL_STAFF = "System Manager"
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
	_asegurar_campo()
	if frappe.db.get_value("Custom Field", CAMPO, "permlevel") == PERMLEVEL:
		print(f"{CAMPO} ya está en permlevel {PERMLEVEL}; sin cambios")
		return
	_asegurar_permiso_staff()
	frappe.db.set_value("Custom Field", CAMPO, "permlevel", PERMLEVEL, update_modified=False)
	frappe.clear_cache(doctype="User")
	meta_permlevel = frappe.get_meta("User").get_field("custom_transportista").permlevel
	if meta_permlevel != PERMLEVEL:
		frappe.throw(f"User.custom_transportista sigue en permlevel {meta_permlevel} tras limpiar la caché")
	mapeo = auditoria()
	frappe.log_error(
		title=TITULO_AUDITORIA,
		message=json.dumps(
			{"usuarios_con_transportista": len(mapeo), "permlevel_anterior": 0, "permlevel_nuevo": PERMLEVEL, "mapeo": mapeo},
			ensure_ascii=False,
			indent=1,
		),
	)
	# the migrate output shows only the count and redacted user ids (User.name is an e-mail); the full mapping is in
	# the Error Log row, which Log Settings clears after the site's retention period (temporary by design)
	print(f"{CAMPO} -> permlevel {PERMLEVEL}; {len(mapeo)} usuario(s) con transportista auditados en Error Log")
	for fila in mapeo:
		print("  ", _redactar(fila["user"]), "->", fila["supplier"], "(habilitado)" if fila["enabled"] else "(deshabilitado)")


def _redactar(usuario):
	"""abc…@dominio for an e-mail user id; the first three characters otherwise."""
	usuario = usuario or ""
	if "@" in usuario:
		return usuario[:3] + "…@" + usuario.rsplit("@", 1)[1]
	return usuario[:3] + "…"


def _asegurar_campo():
	if not frappe.db.exists("Custom Field", CAMPO):
		create_custom_fields(CAMPO_USUARIO, update=False)


def _asegurar_permiso_staff():
	"""Standard User permissions already give System Manager a permlevel-1 write rule; a site with customized User
	permissions (Custom DocPerm) may lack it, in which case the field would become read-only for everyone."""
	for perm in frappe.get_meta("User").permissions:
		if perm.role == ROL_STAFF and perm.permlevel == PERMLEVEL and perm.write:
			return
	if not frappe.db.exists("Custom DocPerm", {"parent": "User", "role": ROL_STAFF, "permlevel": PERMLEVEL}):
		add_permission("User", ROL_STAFF, PERMLEVEL, ptype="write")
	update_permission_property("User", ROL_STAFF, PERMLEVEL, "read", 1)
	update_permission_property("User", ROL_STAFF, PERMLEVEL, "write", 1)


def auditoria():
	"""Current user -> supplier mapping, unchanged (the owner decides about the values)."""
	return [
		{"user": r.name, "supplier": r.custom_transportista, "enabled": int(r.enabled or 0), "user_type": r.user_type}
		for r in frappe.get_all(
			"User",
			filters={"custom_transportista": ["is", "set"]},
			fields=["name", "custom_transportista", "enabled", "user_type"],
			order_by="name asc",
		)
	]
