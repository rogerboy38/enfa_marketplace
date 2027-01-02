# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/transportista/<slug>/admin: the carrier admin workspace, Phase 2A shell (instructions-26123005 / 26123006) with the
Fletes lists and Kanban of Phase 2B-2 (instructions-26123102), the Cotizaciones Abiertas block of Phase 2C
(instructions-27010101: cotizaciones.py, the carrier's own open quotes with their channel and the "Cotizar" action) and the
Inicio dashboard of Phase 2D (instructions-27010104: inicio.py, counts by query, profitability only with captured costs); the
Gastos block is live since Phase 2E (instructions-27010108: panel_gastos.bloque, the counts and the link to /transportista/<slug>/gastos).

Access is the /operacion rule through api.portal.supplier_del_usuario: Guest → 302 to login, the carrier's own slug
(a Portal User row on that Supplier) → 200, another carrier's slug → 403, System Manager → any slug, an unknown slug
for staff → 404. No new role, no new permission. The Fletes rows are the carrier's own awarded trips (fletes.py), the
detail of each one lives at /transportista/<slug>/flete/<viaje>."""

from urllib.parse import quote

import frappe
from frappe import _

from enfa_marketplace import cotizaciones as modelo_cotizaciones
from enfa_marketplace import fletes as modelo_fletes
from enfa_marketplace import inicio as modelo_inicio
from enfa_marketplace import panel_gastos
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api.portal import ROL_ADMIN, supplier_del_usuario
from enfa_marketplace.portal import partes_del_usuario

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
	# a user with several carriers, or staff viewing a carrier, reaches the stock Viajes Abiertos page with the slug
	context.menu = panel.menu(slug, con_slug=context.vista_staff or len(partes_del_usuario("Supplier")) > 1)
	context.secciones = panel.secciones()
	context.secciones_fletes = panel.secciones_fletes()
	context.seccion_inicio = panel.seccion_inicio()
	context.seccion_gastos = panel.seccion_gastos()
	context.seccion_cotizaciones = panel.seccion_cotizaciones()
	context.cotizaciones = modelo_cotizaciones.resumen(supplier)
	context.fletes = modelo_fletes.resumen(supplier)
	context.inicio = modelo_inicio.resumen(supplier)
	context.gastos = panel_gastos.bloque(supplier, slug)  # 2E: the live Gastos block, counts by query, link to the page
	context.flete_url_base = f"/transportista/{slug}/flete/"
	context.operacion_url = f"/transportista/{slug}/operacion"
	context.title = _("Panel · {0}").format(context.nombre)
	return context
