import frappe
from frappe import _

from enfa_marketplace.portal import get_party, viajes_del_cliente

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/mis-viajes"
		raise frappe.Redirect
	context.no_cache = 1
	context.show_sidebar = True
	context.title = _("Mis Viajes")
	context.cliente = get_party("Customer")
	context.viajes = viajes_del_cliente(context.cliente) if context.cliente else []
	context.nombres = {
		r.name: r.supplier_name
		for r in frappe.get_all("Supplier", fields=["name", "supplier_name"],
			filters={"name": ["in", list({c.transportista for v in context.viajes for c in v.cotizaciones}) or [""]]})
	}
