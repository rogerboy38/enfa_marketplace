from urllib.parse import quote

import frappe
from frappe import _

from enfa_marketplace.api.portal import COLUMNAS, DIAS, EJEMPLOS, get_operacion_transportista, supplier_del_usuario
from enfa_marketplace.api.public import estado_widget, url_publica
from enfa_marketplace.api.transportista import viajes_adjudicados

no_cache = 1


def get_context(context):
	"""/transportista/<slug>/operacion: the carrier loads its units, routes, schedule and coverage (own page only)."""
	slug = (frappe.form_dict.get("slug") or "").strip().lower()
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(f"/transportista/{slug}/operacion", safe="")
		raise frappe.Redirect(302)
	supplier = supplier_del_usuario(slug)  # PermissionError → 403 page for another carrier's page

	context.no_cache = 1
	context.slug = slug
	context.supplier = supplier
	context.nombre = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
	context.public_enabled = frappe.db.get_value("Supplier", supplier, "custom_public_enabled")
	context.title = _("Operación · {0}").format(context.nombre)
	# "Comparte tu cotizador" (instructions-26121713): copy-paste embed code for the carrier's own site
	base = url_publica()
	context.widget_url = f"{base}/widget/cotizar?transportista={slug}&embed=1"
	context.loader_url = f"{base}/api/method/enfa_marketplace.api.public.cotizador_js?transportista={slug}"
	context.cotizar_url = f"{base}/cotizar-flete?transportista={slug}"
	# the iframe / script embed is a paid feature (widget_embebible) or a grace window; Gratis gets only the direct link
	widget = estado_widget(supplier)
	context.widget_embebible = widget.habilitado
	context.widget_grace_expirado = widget.gracia_expirada  # banner: grace over, plan without the widget
	context.whatsapp_publico, context.whatsapp_privado = frappe.db.get_value(
		"Supplier", supplier, ["custom_whatsapp_publico", "custom_whatsapp"]
	)
	context.viajes_adjudicados = viajes_adjudicados(supplier)  # operational state, advanced by the carrier
	context.datos = {
		"slug": slug,
		"operacion": get_operacion_transportista(slug),
		"tipos": frappe.get_all("Tipo de Unidad", filters={"activo": 1}, pluck="name", order_by="name asc"),
		"columnas": COLUMNAS,
		"dias": DIAS,
		"demo": {
			# no plates in the demo: saving it must not register (or collide with) real vehicles
			"rutas": [dict(zip(COLUMNAS["rutas"], fila), placas="") for fila in EJEMPLOS["rutas"]],
			"horario": [dict(zip(COLUMNAS["horario"], fila)) for fila in EJEMPLOS["horario"]],
			"cobertura": [dict(zip(COLUMNAS["cobertura"], fila)) for fila in EJEMPLOS["cobertura"]],
		},
	}
	return context
