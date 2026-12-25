# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Contact: the role All loses create and write (instructions-26122425, security ticket #7, owner's Option A).

Stock Frappe gives the role All read, write, create and delete on Contact with if_owner (frappe/contacts/doctype/
contact/contact.json) and get_role_permissions ignores if_owner for create (frappe/permissions.py: `ptype != "create"`),
so any signed-in user, a portal Customer or Supplier user included, creates a Contact linked to any Customer or
Supplier. api/whatsapp.py resolves the caller's identity through Contact Phone + Dynamic Link (_parte_por_contacto), so
such a Contact impersonates a carrier or a customer by phone. This patch, through Frappe's permission API:

1. copies the standard DocPerm rows of Contact into Custom DocPerm when the site has none yet (frappe.permissions.
   setup_custom_perms, the Role Permission Manager's first step; Custom DocPerm rows replace the standard ones at meta
   build, Meta.set_custom_permissions). Contact belongs to the frappe app: its JSON is never edited;
2. sets create = 0 and write = 0 on every Custom DocPerm row of Contact for the role All at permlevel 0 with
   frappe.core.doctype.custom_docperm.update_custom_docperm (what update_permission_property calls; the rows are
   addressed by name because that helper resolves them by role and permlevel only). read, if_owner and the row's
   other rights are kept: a user still sees its own Contact;
3. runs validate_permissions_for_doctype (Frappe's consistency rules; it then clears the Contact meta cache and every
   user cache, bootinfo included) and clears the Contact meta cache once more. Frappe repeats that clear after the
   commit (cache_manager.clear_doctype_cache registers after_commit and after_rollback callbacks), so no worker keeps
   a meta built from the pre-commit rows;
4. audits, counts only in the migrate output, the Contacts created by ordinary users (neither Administrator nor a
   System Manager) with a link to a Customer or Supplier, before and after; no Contact row changes. The rows for the
   staff review go to Error Log (title "contact_all_permission_audit", owners redacted), temporary like any Error Log.

Untouched: the bot lookup (frappe.db.sql over Contact Phone and Dynamic Link) and every Contact the app writes
(api/whatsapp.py uses ignore_permissions, as do User.create_contact, Lead.create_contact and the ERPNext portal).
Idempotent: a second run finds create = write = 0 and changes nothing. Fresh installs mark patches as executed, so
install.py calls execute() right after the v1_4 permlevel patch. Not in this ticket: the role All keeps delete with
if_owner (stock Frappe) and api/whatsapp.py _usuario_transportista checks no role (owner follow-ups)."""

import json

import frappe
from frappe.core.doctype.custom_docperm.custom_docperm import update_custom_docperm
from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype
from frappe.permissions import setup_custom_perms

DOCTYPE = "Contact"
ROL = "All"
PERMLEVEL = 0
DERECHOS_RETIRADOS = ("create", "write")
PARTES = ("Customer", "Supplier")
TITULO_AUDITORIA = "contact_all_permission_audit"
ROL_STAFF = "System Manager"


def execute():
	antes = auditoria()
	copiadas = bool(setup_custom_perms(DOCTYPE))
	filas = filas_rol_all()
	pendientes = [f for f in filas if any(f.get(d) for d in DERECHOS_RETIRADOS)]
	if not pendientes:
		print(f"{DOCTYPE}: el rol {ROL} ya no tiene {' ni '.join(DERECHOS_RETIRADOS)} ({len(filas)} regla(s)); sin cambios")
		_resumen(antes)
		return
	for fila in pendientes:
		update_custom_docperm(fila.name, dict.fromkeys(DERECHOS_RETIRADOS, 0))
	validate_permissions_for_doctype(DOCTYPE)
	frappe.clear_cache(doctype=DOCTYPE)
	verificar()
	despues = auditoria()
	frappe.log_error(
		title=TITULO_AUDITORIA,
		message=json.dumps(
			{
				"doctype": DOCTYPE,
				"rol": ROL,
				"retirados": list(DERECHOS_RETIRADOS),
				"reglas_cambiadas": len(pendientes),
				"filas_estandar_copiadas": copiadas,
				"antes": _conteos(antes),
				"despues": _conteos(despues),
				"detalle": despues["detalle"],
			},
			ensure_ascii=False,
			indent=1,
		),
	)
	print(
		f"{DOCTYPE}: rol {ROL} -> {', '.join(d + '=0' for d in DERECHOS_RETIRADOS)} en {len(pendientes)} regla(s) de "
		f"permlevel {PERMLEVEL}; {'filas estándar copiadas a Custom DocPerm; ' if copiadas else ''}lectura if_owner conservada"
	)
	_resumen(antes, despues)


def filas_rol_all():
	return frappe.get_all(
		"Custom DocPerm",
		filters={"parent": DOCTYPE, "role": ROL, "permlevel": PERMLEVEL},
		fields=["name", "if_owner", "read", "delete", *DERECHOS_RETIRADOS],
		order_by="if_owner desc, name asc",
	)


def verificar():
	"""The Custom DocPerm rows are read from the DB (the meta ignores them while in_patch or in_install is set) and,
	when the flags allow, the rebuilt Contact meta is checked too."""
	filas = filas_rol_all()
	if not filas:
		frappe.throw(f"{DOCTYPE}: la regla del rol {ROL} desapareció tras el parche")
	for fila in filas:
		for derecho in DERECHOS_RETIRADOS:
			if fila.get(derecho):
				frappe.throw(f"{DOCTYPE}: el rol {ROL} conserva {derecho} tras el parche")
	if not all(f.read and f.if_owner for f in filas):
		print(f"{DOCTYPE}: aviso: la regla del rol {ROL} no es la estándar (read / if_owner); no se modifica")
	if not (frappe.flags.in_patch or frappe.flags.in_install):
		for perm in frappe.get_meta(DOCTYPE, cached=False).permissions:
			if perm.role == ROL and perm.permlevel == PERMLEVEL and any(perm.get(d) for d in DERECHOS_RETIRADOS):
				frappe.throw(f"{DOCTYPE}: la meta sigue dando {ROL} {'/'.join(DERECHOS_RETIRADOS)} tras limpiar la caché")


def auditoria():
	"""Contacts with a link to a Customer or Supplier, by the class of the user who created them. Counts for the
	migrate output; the ordinary users' rows (owners redacted) for the Error Log. Reads only, changes nothing."""
	staff = set(frappe.get_all("Has Role", filters={"role": ROL_STAFF, "parenttype": "User"}, pluck="parent"))
	staff.add("Administrator")
	portal = {(p.parenttype, p.parent, p.user) for p in frappe.get_all("Portal User", fields=["parenttype", "parent", "user"])}
	enlaces = frappe.db.sql(
		"""
		select c.name as contact, c.owner, dl.link_doctype, dl.link_name
		from `tabContact` c
		join `tabDynamic Link` dl on dl.parent = c.name and dl.parenttype = 'Contact'
		where dl.link_doctype in %(partes)s
		order by c.name, dl.idx
		""",
		{"partes": PARTES},
		as_dict=True,
	)
	contactos = {"staff": set(), "guest": set(), "comunes": set()}
	detalle = []
	for e in enlaces:
		clase = "staff" if e.owner in staff else "guest" if e.owner == "Guest" else "comunes"
		contactos[clase].add(e.contact)
		if clase == "comunes":
			detalle.append(
				{
					"contact": e.contact,
					"owner": _redactar(e.owner),
					"link_doctype": e.link_doctype,
					"link_name": e.link_name,
					"owner_es_portal_user_de_la_parte": (e.link_doctype, e.link_name, e.owner) in portal,
				}
			)
	return {
		"total_contacts": frappe.db.count(DOCTYPE),
		"con_parte_por_usuarios_comunes": len(contactos["comunes"]),
		"enlaces_de_usuarios_comunes": len(detalle),
		"enlaces_sin_portal_user": sum(1 for d in detalle if not d["owner_es_portal_user_de_la_parte"]),
		"con_parte_por_guest": len(contactos["guest"]),
		"con_parte_por_staff": len(contactos["staff"]),
		"detalle": detalle,
	}


def _conteos(a):
	return {k: v for k, v in a.items() if k != "detalle"}


def _resumen(antes, despues=None):
	def linea(a):
		return (
			f"{a['con_parte_por_usuarios_comunes']} contact(s) de usuarios comunes con enlace a Customer/Supplier "
			f"({a['enlaces_de_usuarios_comunes']} enlace(s), {a['enlaces_sin_portal_user']} sin Portal User de esa parte); "
			f"{a['con_parte_por_guest']} de Guest; {a['con_parte_por_staff']} de staff; {a['total_contacts']} Contacts en total"
		)

	print("  antes:  ", linea(antes))
	if despues is not None:
		print("  después:", linea(despues) + f"; detalle para la revisión del staff en Error Log {TITULO_AUDITORIA!r}")


def _redactar(usuario):
	"""abc…@dominio for an e-mail user id; the first three characters otherwise."""
	usuario = usuario or ""
	if "@" in usuario:
		return usuario[:3] + "…@" + usuario.rsplit("@", 1)[1]
	return usuario[:3] + "…"
