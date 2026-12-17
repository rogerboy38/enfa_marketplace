import re
from urllib.parse import quote

import frappe
from frappe import _

from enfa_marketplace.api.public import transportista_publico
from enfa_marketplace.portal import get_party

no_cache = 1

COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
COLOR_DEFAULT = "#f97316"
ETIQUETAS = {
	"pagina_publica": "Página pública",
	"ver_viajes_abiertos": "Ver viajes abiertos",
	"cotizar_viaje": "Cotizar viajes",
	"avisos_whatsapp": "Avisos por WhatsApp",
	"historial_basico": "Historial básico",
	"multiples_vehiculos": "Múltiples vehículos",
	"carta_porte": "Carta Porte / documentos",
	"insignia_verificada": "Insignia verificada",
	"estadisticas": "Estadísticas",
	"widget_embebible": "Widget embebible",
	"historial_completo": "Historial completo",
	"soporte_prioritario": "Soporte prioritario",
	"api_acceso": "Acceso API",
	"reportes_avanzados": "Reportes avanzados",
}


def get_context(context):
	"""Public carrier page: /transportista/<slug> and /transportista/<slug>/landscape (website_route_rules)."""
	slug = (frappe.form_dict.get("slug") or "").strip().lower()
	try:
		data = transportista_publico(slug)
	except (frappe.DoesNotExistError, frappe.ValidationError):
		frappe.local.flags.redirect_location = "/transportista-no-encontrado"
		raise frappe.Redirect(302)  # temporary: the carrier may enable the page later

	sup = data["supplier"]
	nombre = sup.supplier_name or sup.name
	context.no_cache = 1
	context.slug = slug
	context.supplier = sup
	context.vehiculos = data["vehiculos"]
	context.features = data["features"]
	context.etiquetas = ETIQUETAS
	context.plan = sup.custom_plan or "Gratis"
	context.plan_is_pro = context.plan.lower() in ("pro", "premium")
	# goes into a <style> block: only a plain hex color, never free text
	context.color = sup.custom_color if COLOR.match(sup.custom_color or "") else COLOR_DEFAULT

	context.whatsapp = sup.whatsapp or ""
	context.whatsapp_url = ""
	if context.whatsapp:
		texto = f"Hola, quiero cotizar un flete con {nombre}. Vengo desde su página pública ({slug})."
		context.whatsapp_url = "https://api.whatsapp.com/send/?phone={}&text={}&type=phone_number&app_absent=0".format(
			quote(context.whatsapp.lstrip("+")), quote(texto)
		)
	# the Solicitar Viaje web form needs a customer login (a guest gets 403) until the public quote form exists
	# the carrier itself, signed in, gets a link to edit its operation (units, routes, schedule)
	context.editar_url = f"/transportista/{quote(slug)}/operacion" if get_party("Supplier") == sup.name else ""
	context.cotizar_url = f"/solicitar-viaje/new?transportista={quote(slug)}"
	if frappe.session.user == "Guest":
		context.cotizar_url = "/login?redirect-to=" + quote(context.cotizar_url, safe="")

	context.title = nombre
	context.meta_title = nombre
	context.meta_description = (sup.custom_descripcion_publica or _("Cotiza tu flete con este transportista."))[:160]
	return context
