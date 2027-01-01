import re

import frappe
from frappe import _

from enfa_marketplace.api.public import datos_prefill, supplier_por_slug

no_cache = 1

COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
COLOR_DEFAULT = "#f97316"


def get_context(context):
	"""Public quote form /cotizar-flete[?transportista=<slug>]: estimate + folio for anyone, no login."""
	slug = (frappe.form_dict.get("transportista") or "").strip().lower()
	supplier = supplier_por_slug(slug)
	context.no_cache = 1
	context.slug = slug if supplier else ""
	context.transportista = None
	context.color = COLOR_DEFAULT
	opciones = {"tipos_de_unidad": [], "rutas": []}
	if supplier:
		datos = frappe.db.get_value("Supplier", supplier, ["supplier_name", "custom_color"], as_dict=True)
		context.transportista = datos.supplier_name or supplier
		if COLOR.match(datos.custom_color or ""):
			context.color = datos.custom_color
		opciones = datos_prefill(slug)
	context.datos = {
		"slug": context.slug,
		"tipos": frappe.get_all("Tipo de Unidad", filters={"activo": 1}, pluck="name", order_by="name asc"),
		"tipos_transportista": opciones.get("tipos_de_unidad") or [],
		"rutas": [dict(r) for r in opciones.get("rutas") or []],
		"hoy": frappe.utils.today(),
	}
	context.title = _("Cotiza tu flete") + (f" · {context.transportista}" if context.transportista else "")
	context.meta_description = _("Precio estimado de tu flete al instante, con folio para darle seguimiento por WhatsApp.")
	return context
