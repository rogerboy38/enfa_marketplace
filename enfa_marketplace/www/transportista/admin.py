# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/transportista/<slug>/admin: the carrier admin workspace, Phase 2A shell (instructions-26123005 / 26123006).

Access is the /operacion rule through api.portal.supplier_del_usuario: Guest → 302 to login, the carrier's own slug
(a Portal User row on that Supplier) → 200, another carrier's slug → 403, System Manager → any slug, an unknown slug
for staff → 404. No new role, no new permission."""

from urllib.parse import quote

import frappe
from frappe import _

from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api.portal import ROL_ADMIN, supplier_del_usuario

# the website HTML cache is keyed by path and language, never by user: this page is different for every carrier
no_cache = 1


def get_context(context):
	slug = (frappe.form_dict.get("slug") or "").strip().lower()
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(f"/transportista/{slug}/admin", safe="")
		raise frappe.Redirect(302)
	try:
		supplier = supplier_del_usuario(slug)  # PermissionError → 403 for another carrier's slug
	except frappe.DoesNotExistError:
		raise frappe.PageDoesNotExistError  # staff asked for a slug that no Supplier has → 404, not an error page

	context.no_cache = 1
	context.show_sidebar = False  # never the stock portal sidebar on the workspace
	context.slug = slug
	context.supplier = supplier
	context.nombre = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
	context.logo = panel.logo_transportista(supplier)
	context.usuario = panel.usuario_actual()
	context.vista_staff = ROL_ADMIN in frappe.get_roles() and not panel.es_transportista()
	context.menu = panel.menu(slug)
	context.secciones = panel.secciones()
	context.operacion_url = f"/transportista/{slug}/operacion"
	context.title = _("Panel · {0}").format(context.nombre)
	return context
