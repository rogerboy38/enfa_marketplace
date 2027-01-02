# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/transportista/<slug>/gastos: the Gastos page of the carrier admin workspace, Phase 2E (instructions-27010108): the
carrier's fixed monthly costs (the seven concepts, saved through api.gastos.guardar_gastos_fijos, never prefilled), its
awarded trips with their capture state (the per-trip costs are captured on each flete detail) and the rule of the
Rentabilidad (panel_gastos.py). The page itself writes nothing.

Access is the /admin rule through api.portal.supplier_del_usuario: Guest → 302 to login, the carrier's own slug (a Portal
User row on that Supplier) → 200, another carrier's slug → 403, System Manager → any slug, an unknown slug for staff → 404.
No new role, no new permission. `no_cache = 1`: the page is different for every carrier; `show_sidebar` never set."""

from urllib.parse import quote

import frappe
from frappe import _

from enfa_marketplace import panel_gastos
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api.portal import ROL_ADMIN, supplier_del_usuario
from enfa_marketplace.portal import partes_del_usuario

# the website HTML cache is keyed by path and language, never by user: this page is different for every carrier
no_cache = 1


def get_context(context):
	slug = (frappe.form_dict.get("slug") or "").strip().lower()
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(f"/transportista/{slug}/gastos", safe="")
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
	# the shell menu of /admin with Gastos as the active entry; the block anchors point back at /admin
	context.menu = panel.menu(slug, con_slug=context.vista_staff or len(partes_del_usuario("Supplier")) > 1, pagina="gastos")
	context.seccion_gastos = panel.seccion_gastos()
	context.datos = panel_gastos.resumen(supplier, slug)
	context.admin_url = f"/transportista/{slug}/admin"
	context.flete_url_base = f"/transportista/{slug}/flete/"
	context.title = _("Gastos · {0}").format(context.nombre)
	return context
