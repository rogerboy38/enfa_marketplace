"""Public (guest) endpoints: a carrier's landing page by slug and the status of a public quote folio.

Guests only ever get public data. The carrier's private WhatsApp stays private when a public one is set, vehicle
plates are not listed, and a folio lookup shows the customer / lead details only to the WhatsApp bot or desk staff.
"""

import re
import secrets

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import flt

from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FOLIO = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,31}$")
FOLIO_PREFIJO = "KOR-"
FOLIO_ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: read aloud or typed from a phone
ROLES_DETALLE = {"ENFA WhatsApp Bot", "System Manager", "Sales User", "Sales Manager"}

FEATURES_GRATIS = {
	"pagina_publica": True,
	"ver_viajes_abiertos": True,
	"cotizar_viaje": True,
	"avisos_whatsapp": True,
	"historial_basico": True,
	"multiples_vehiculos": False,
	"carta_porte": False,
	"insignia_verificada": False,
	"estadisticas": False,
	"widget_embebible": False,
	"historial_completo": False,
	"soporte_prioritario": False,
	"api_acceso": False,
	"reportes_avanzados": False,
}
FEATURES_PRO = {
	"multiples_vehiculos": True,
	"carta_porte": True,
	"insignia_verificada": True,
	"estadisticas": True,
	"widget_embebible": True,
	"historial_completo": True,
	"soporte_prioritario": True,
}
FEATURES_PREMIUM = {"api_acceso": True, "reportes_avanzados": True}


def features_por_plan(plan):
	plan = (plan or "Gratis").strip().lower()
	features = dict(FEATURES_GRATIS)
	if plan in ("pro", "premium"):
		features.update(FEATURES_PRO)
	if plan == "premium":
		features.update(FEATURES_PREMIUM)
	return features


def _imagen_publica(url):
	"""Only public files or absolute URLs: a /private/files logo would be a broken image for guests."""
	url = (url or "").strip()
	return url if url.startswith(("/files/", "https://", "http://")) else None


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def get_transportista_publico(slug):
	"""Public landing data for a carrier with its page enabled: profile, vehicle types and plan features."""
	return transportista_publico(slug)


def transportista_publico(slug):
	"""Same data without the HTTP rate limit, for server-rendered pages (the limiter keys on the request, so a page
	controller calling the decorated endpoint would count every page view against the visitor's IP)."""
	slug = (slug or "").strip().lower()
	if not slug or not SLUG.match(slug):
		frappe.throw(_("Slug requerido."), frappe.ValidationError)

	sup = frappe.db.get_value(
		"Supplier",
		{"custom_slug": slug, "custom_public_enabled": 1, "disabled": 0},
		[
			"name",
			"supplier_name",
			"custom_slug",
			"custom_descripcion_publica",
			"custom_logo",
			"custom_color",
			"custom_whatsapp",
			"custom_whatsapp_publico",
			"custom_plan",
			"custom_modelo_operacion",
		],
		as_dict=True,
	)
	if not sup:
		frappe.throw(_("Transportista no encontrado."), frappe.DoesNotExistError)

	publico, privado = sup.pop("custom_whatsapp_publico"), sup.pop("custom_whatsapp")
	sup.whatsapp = publico or privado or None
	sup.custom_logo = _imagen_publica(sup.custom_logo)
	sup.custom_plan = sup.custom_plan or "Gratis"

	tipos = {}
	vehiculos = []
	for v in frappe.get_all(
		"Vehicle",
		filters={"custom_transportista": sup.name},
		fields=["custom_tipo_de_unidad", "custom_capacidad_ton", "custom_ejes", "make", "model"],
		order_by="name asc",
	):
		tipo = v.custom_tipo_de_unidad
		if tipo and tipo not in tipos:
			tipos[tipo] = frappe.db.get_value("Tipo de Unidad", tipo, ["capacidad_ton", "ejes"], as_dict=True) or {}
		datos = tipos.get(tipo) or {}
		vehiculos.append(
			{
				"tipo_de_unidad": tipo,
				"capacidad_ton": v.custom_capacidad_ton or datos.get("capacidad_ton"),
				"ejes": v.custom_ejes or datos.get("ejes"),
				"marca": v.make,
				"modelo": v.model,
			}
		)

	return {"supplier": sup, "vehiculos": vehiculos, "features": features_por_plan(sup.custom_plan)}


def _con_detalle():
	return frappe.session.user != "Guest" and bool(ROLES_DETALLE & set(frappe.get_roles()))


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
@rate_limit(limit=30, seconds=60)
def buscar_folio_publico(folio):
	"""Quote and/or lead behind a public folio (e.g. KOR-RF62). Guests see the quote's status, route and price;
	the WhatsApp bot and desk staff also get the customer and the lead's contact data."""
	folio = (folio or "").strip().upper()
	if not FOLIO.match(folio):
		return {"cotizacion": None, "lead": None}

	detalle = _con_detalle()
	campos = ["name", "estado", "precio_sugerido", "moneda", "origen", "destino", "tipo_de_unidad", "vigencia_hasta"]
	if detalle:
		campos += ["cliente", "viaje"]
	cotizacion = frappe.db.get_value(
		"Cotizacion Flete", {"custom_folio_publico": folio, "docstatus": ["<", 2]}, campos, as_dict=True
	)
	lead = frappe.db.get_value(
		"Lead",
		{"custom_folio_cotizacion": folio},
		["name", "lead_name", "mobile_no", "email_id"] if detalle else ["name"],
		as_dict=True,
	)
	return {"cotizacion": cotizacion, "lead": lead}


def validar_pagina_publica(doc, method=None):
	"""Supplier validate: slug in lowercase-hyphen form (required to enable the page), public WhatsApp in E.164."""
	slug = (doc.get("custom_slug") or "").strip().lower() or None
	if slug and not SLUG.match(slug):
		frappe.throw(_("El slug {0} no es válido: use minúsculas, números y guiones, por ejemplo transportes-demo.").format(doc.custom_slug))
	doc.custom_slug = slug
	if doc.get("custom_public_enabled") and not slug:
		frappe.throw(_("Para activar la página pública defina el slug."))

	numero = normalizar_whatsapp(doc.get("custom_whatsapp_publico"))
	if numero and not E164.match(numero):
		frappe.throw(
			_("WhatsApp público {0} no es válido: use formato E.164 con +, por ejemplo +5215512345678.").format(
				doc.get("custom_whatsapp_publico")
			)
		)
	doc.custom_whatsapp_publico = numero


def supplier_por_slug(slug):
	"""Enabled public carrier for a slug, else None."""
	slug = (slug or "").strip().lower()
	if not slug or not SLUG.match(slug):
		return None
	return frappe.db.get_value("Supplier", {"custom_slug": slug, "custom_public_enabled": 1, "disabled": 0}, "name")


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def opciones_transportista(slug):
	"""Solicitar Viaje prefill for ?transportista=<slug>: the carrier's unit types and frequent routes. No prices."""
	supplier = supplier_por_slug(slug)
	if not supplier:
		return {"transportista": None, "tipos_de_unidad": [], "rutas": []}
	tipos = frappe.get_all(
		"Vehicle", filters={"custom_transportista": supplier}, pluck="custom_tipo_de_unidad", order_by="name asc"
	)
	rutas = frappe.get_all(
		"Ruta Transportista",
		filters={"supplier": supplier},
		fields=["origen", "destino", "tipo_de_unidad", "dias_disponibles"],
		order_by="creation asc",
		limit=50,
	)
	tipos = list(dict.fromkeys([t for t in tipos if t] + [r.tipo_de_unidad for r in rutas]))
	return {
		"transportista": frappe.db.get_value("Supplier", supplier, "supplier_name"),
		"tipos_de_unidad": tipos,
		"rutas": rutas,
	}


def nuevo_folio():
	for _intento in range(20):
		folio = FOLIO_PREFIJO + "".join(secrets.choice(FOLIO_ALFABETO) for _ in range(6))
		if not frappe.db.exists("Cotizacion Flete", {"custom_folio_publico": folio}):
			return folio
	frappe.throw(_("No pudimos generar un folio; inténtelo de nuevo."))


def cotizacion_publica(viaje):
	"""Quote with a public folio for a portal trip that came from a carrier's page (Viaje.transportista_slug), from the
	cached route estimate. Returns the Cotizacion Flete name, or None while the route is not known yet (the
	estimate job calls this again). Same end state as the WhatsApp channel: submitted, Aceptada, linked to the trip."""
	from enfa_marketplace.estimacion import calcular_estimado

	if not viaje.transportista_slug or viaje.cotizacion_flete:
		return viaje.cotizacion_flete
	estimado = calcular_estimado(viaje.origen, viaje.destino, viaje.tipo_de_unidad, viaje.cliente, solo_cache=True)
	if not estimado or not flt(estimado.distancia_km):
		return None
	cf = frappe.get_doc(
		{
			"doctype": "Cotizacion Flete",
			"cliente": viaje.cliente,
			"company": viaje.company,
			"origen": viaje.origen,
			"destino": viaje.destino,
			"fecha_viaje": viaje.fecha,
			"tipo_de_unidad": viaje.tipo_de_unidad,
			"carga": viaje.carga,
			"viaje": viaje.name,
			"fuente_ruta": "Google Maps" if estimado.fuente == "Google Maps" else "Manual",
			"distancia_km": flt(estimado.distancia_km, 1),
			"duracion_horas": flt(estimado.duracion_horas, 2),
			"casetas_ida_api": flt(estimado.get("casetas_api"), 2),
			"custom_folio_publico": nuevo_folio(),
			"custom_origen_publico": "Widget",
			"custom_transportista_slug": viaje.transportista_slug,
		}
	)
	cf.flags.ignore_permissions = True
	mute = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # no desk alerts on the customer's screen
	try:
		cf.insert()
		cf.submit()
		cf.reload()
		cf.flags.ignore_permissions = True
		cf.estado = "Aceptada"
		cf.save()  # the trip is already linked, so no second Viaje is created
	finally:
		frappe.flags.mute_messages = mute
	frappe.db.set_value(
		"Viaje", viaje.name,
		{"cotizacion_flete": cf.name, "precio_cotizado": cf.precio_sugerido, "costo_cotizado": cf.costo_total},
	)
	viaje.cotizacion_flete = cf.name
	return cf.name
