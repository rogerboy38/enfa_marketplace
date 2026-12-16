import frappe
from frappe import _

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
	context.transportista = get_party("Supplier")
	context.viajes, context.mis_cotizaciones = (
		viajes_para_transportista(context.transportista) if context.transportista else ([], [])
	)
	context.asignados = viajes_asignados(context.transportista) if context.transportista else []
	context.mostrar_comision = mostrar_comision_transportista()
