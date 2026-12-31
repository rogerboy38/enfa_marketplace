import frappe
from frappe import _
from frappe.utils import cstr

from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.comisiones import mostrar_comision_transportista
from enfa_marketplace.portal import get_party, viajes_asignados, viajes_para_transportista

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/viajes-abiertos"
		raise frappe.Redirect
	context.no_cache = 1
	context.show_sidebar = True
	context.title = _("Viajes Abiertos")
	# a user with several carriers (or staff) names the carrier with ?slug= (instructions-26123102); the single carrier
	# of a user needs nothing; another carrier's slug → 403 (api.portal.supplier_del_usuario)
	context.slug = cstr(frappe.form_dict.get("slug") or "").strip().lower()
	context.transportista = supplier_del_usuario(context.slug) if context.slug else get_party("Supplier")
	context.viajes, context.mis_cotizaciones = (
		viajes_para_transportista(context.transportista) if context.transportista else ([], [])
	)
	context.asignados = viajes_asignados(context.transportista) if context.transportista else []
	context.mostrar_comision = mostrar_comision_transportista()
