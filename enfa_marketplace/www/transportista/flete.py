# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/transportista/<slug>/flete/<viaje>: the flete detail of the carrier admin workspace (Phase 2B-2,
instructions-26123102; owner sketch): Origen, Destino, Costo (the trip's gastos, never a platform baseline), Ingreso
por viaje (the net; the fee only while the platform shows it), Operador, Tracto, Caja, the load / unload date-times
(Carta Porte fallback), the Evidencia / Factura uploads, the incidencias tree and the documents with their downloads,
plus the closing flow of api.cierre. Every write goes through the 2B-1 endpoints (api.gastos, api.cierre,
api.conductores) and the Kanban move (api.fletes.mover_flete); the page itself writes nothing.

Access: Guest → 302 to login; the trip must be the carrier's own awarded trip (api.gastos.viaje_propio: another
carrier's trip or an unawarded one → 403, an unknown trip → 404; a slug no Supplier has → 404 for staff, 403 for a
carrier); System Manager by slug. `no_cache = 1`: the page is different for every carrier and every trip."""

from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cstr

from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api import fletes as api_fletes
from enfa_marketplace.api.gastos import viaje_propio
from enfa_marketplace.api.portal import ROL_ADMIN

no_cache = 1

DESCARGA = "/api/method/enfa_marketplace.api.cierre.descargar_documento_viaje"


def get_context(context):
	slug = cstr(frappe.form_dict.get("slug") or "").strip().lower()
	viaje = cstr(frappe.form_dict.get("viaje") or "").strip()
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(f"/transportista/{slug}/flete/{viaje}", safe="")
		raise frappe.Redirect(302)
	try:
		doc, supplier = viaje_propio(viaje, slug)  # PermissionError → 403 (another carrier's or an unawarded trip)
	except frappe.DoesNotExistError:
		raise frappe.PageDoesNotExistError  # unknown trip, or an unknown slug asked by staff → 404

	context.no_cache = 1
	context.show_sidebar = False  # never the stock portal sidebar on the workspace
	context.slug = slug
	context.supplier = supplier
	context.nombre = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
	context.logo = panel.logo_transportista(supplier)
	context.usuario = panel.usuario_actual()
	context.vista_staff = ROL_ADMIN in frappe.get_roles() and not panel.es_transportista()
	context.datos = api_fletes.detalle_completo(doc, supplier)
	context.admin_url = f"/transportista/{slug}/admin"
	context.descarga_base = DESCARGA
	context.title = _("Flete {0} · {1}").format(doc.name, context.nombre)
	return context
