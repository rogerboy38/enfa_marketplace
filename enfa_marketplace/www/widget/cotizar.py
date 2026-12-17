import frappe
from frappe import _

from enfa_marketplace.api.public import (
	COLOR_DEFAULT,
	COLOR_HEX,
	_imagen_publica,
	datos_prefill,
	features_por_plan,
	privacidad_url,
	supplier_por_slug,
	unidades_widget,
	widget_habilitado,
)

no_cache = 1


def get_context(context):
	"""/widget/cotizar[?transportista=<slug>][&embed=1][&modo=hero|popup]: Victoria's quote widget (lead-first), the
	same engine and folio as /cotizar-flete. A standalone page (no site header or footer) meant for iframes on carrier
	sites; the loader (api.public.cotizador_js) places it. Unknown slug → /transportista-no-encontrado; a carrier
	whose plan has no widget_embebible → its /cotizar-flete link. Framing is allowed only here (hooks after_request)."""
	slug = (frappe.form_dict.get("transportista") or "").strip().lower()
	supplier = supplier_por_slug(slug) if slug else None
	if slug and not supplier:
		frappe.local.flags.redirect_location = "/transportista-no-encontrado"
		raise frappe.Redirect(302)
	if supplier and not widget_habilitado(supplier):
		# plan without widget_embebible (Gratis): only the direct quote link (instructions-26121715)
		frappe.local.flags.redirect_location = f"/cotizar-flete?transportista={slug}"
		raise frappe.Redirect(302)

	nombre, color, logo, plan = None, COLOR_DEFAULT, None, None
	if supplier:
		datos = frappe.db.get_value(
			"Supplier", supplier, ["supplier_name", "custom_color", "custom_logo", "custom_plan"], as_dict=True
		)
		nombre = datos.supplier_name or supplier
		color = datos.custom_color if COLOR_HEX.match(datos.custom_color or "") else COLOR_DEFAULT
		logo = _imagen_publica(datos.custom_logo)
		plan = datos.custom_plan
	ciudades = []
	for r in datos_prefill(slug)["rutas"] if supplier else []:
		ciudades += [r.origen, r.destino]

	context.no_cache = 1
	context.embed = frappe.form_dict.get("embed") == "1"
	context.modo = "popup" if frappe.form_dict.get("modo") == "popup" else "hero"
	context.color = color
	context.title = _("Cotiza tu flete") + (f" · {nombre}" if nombre else "")
	context.datos = {
		"slug": slug if supplier else "",
		"nombre": nombre or "Kordinia",
		"iniciales": "".join(p[0] for p in (nombre or "Kordinia").split()[:2]).upper(),
		"logo": logo,
		"marca_blanca": bool(features_por_plan(plan)["marca_blanca"]) if supplier else False,
		"unidades": unidades_widget(slug if supplier else None),
		"ciudades": sorted({c.strip() for c in ciudades if c and c.strip()}),
		"hoy": frappe.utils.today(),
		"privacidad_url": privacidad_url(),
		"modo": context.modo,
		"embed": context.embed,
	}
	return context
