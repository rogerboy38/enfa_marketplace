"""Public (guest) endpoints: a carrier's landing page by slug and the status of a public quote folio.

Guests only ever get public data. The carrier's private WhatsApp stays private when a public one is set, vehicle
plates are not listed, and a folio lookup shows the customer / lead details only to the WhatsApp bot or desk staff.
"""

import json
import re
import secrets
from urllib.parse import quote

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import flt, getdate, now_datetime, today

from enfa_marketplace import comisiones
from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp, variantes_telefono

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FOLIO = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,31}$")
FOLIO_PREFIJO = "KOR-"
VIGENCIA_DIAS_PUBLICA = 7  # a public estimate is valid for a week (Cotizacion Flete expires it daily)
FOLIO_ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: read aloud or typed from a phone
ROLES_DETALLE = {"ENFA WhatsApp Bot", "System Manager", "Sales User", "Sales Manager"}
COLOR_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
COLOR_DEFAULT = "#f97316"

FEATURES_GRATIS = {
	"pagina_publica": True,
	"ver_viajes_abiertos": True,
	"cotizar_viaje": True,
	"avisos_whatsapp": True,
	"historial_basico": True,
	"multiples_vehiculos": False,
	"carta_porte": False,
	"estadisticas": False,
	"widget_embebible": False,
	"marca_blanca": False,  # hides "Cotizador desarrollado por Kordinia" on the widget
	"historial_completo": False,
	"soporte_prioritario": False,
	"api_acceso": False,
	"reportes_avanzados": False,
	"whatsapp_cotizaciones": False,  # 2C: the WhatsApp channel of Cotizaciones Abiertas (cotizaciones.py; a flag keeps it hidden until Kapso is resolved)
}
FEATURES_PRO = {
	"multiples_vehiculos": True,
	"carta_porte": True,
	"estadisticas": True,
	"widget_embebible": True,
	"marca_blanca": True,
	"historial_completo": True,
	"soporte_prioritario": True,
	"whatsapp_cotizaciones": True,
}
FEATURES_PREMIUM = {"api_acceso": True, "reportes_avanzados": True}
# "insignia_verificada" is no plan feature (spec 3.5 / D6 / D9, Landing P4b): the "Verificado" badge reads only
# Supplier.custom_verificacion_estado (enfa_marketplace.verificacion), on every plan, Gratis included.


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
	return datos_prefill(slug)


def datos_prefill(slug):
	"""opciones_transportista without the HTTP rate limit, for server-rendered pages."""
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
		# an unpriced widget request keeps its folio on the Lead only
		if not frappe.db.exists("Cotizacion Flete", {"custom_folio_publico": folio}) and not frappe.db.exists(
			"Lead", {"custom_folio_cotizacion": folio}
		):
			return folio
	frappe.throw(_("No pudimos generar un folio; inténtelo de nuevo."))


def crear_cotizacion_folio(valores, estimado, slug, origen_publico, folio=None):
	"""Submitted (Enviada) Cotizacion Flete with a new public folio, from a route estimate (calcular_estimado). With
	valores["viaje"] it is the quote of a trip already open for bids: bids make it Cotizada and the customer's
	acceptance of one Aceptada, as on WhatsApp (instructions-26121804)."""
	cf = frappe.get_doc(
		{
			"doctype": "Cotizacion Flete",
			"company": comisiones.company_plataforma(),
			**valores,
			"fuente_ruta": "Google Maps" if estimado.fuente == "Google Maps" else "Manual",
			"distancia_km": flt(estimado.distancia_km, 1),
			"duracion_horas": flt(estimado.duracion_horas, 2),
			"casetas_ida_api": flt(estimado.get("casetas_api"), 2),
			"custom_folio_publico": folio or nuevo_folio(),
			"custom_origen_publico": origen_publico,
			"custom_transportista_slug": slug,
		}
	)
	cf.flags.ignore_permissions = True
	mute = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # no desk alerts on the customer's screen
	try:
		cf.insert()
		# Same state machine as WhatsApp (instructions-26121805), never auto-accepted. Channel difference: a folio
		# quote without a trip (widget, /cotizar-flete) is an estimate only, so it is not published to carriers and
		# stays Enviada (it expires at vigencia_hasta); the customer continues by WhatsApp with the folio. With a
		# trip (portal request from a carrier's page) bids make it Cotizada and the customer's acceptance Aceptada.
		cf.submit()
	finally:
		frappe.flags.mute_messages = mute
	return cf


def cotizacion_publica(viaje):
	"""Quote with a public folio for a portal trip that came from a carrier's page (Viaje.transportista_slug), from the
	cached route estimate. Returns the Cotizacion Flete name, or None while the route is not known yet (the
	estimate job calls this again). Same state as the WhatsApp channel: submitted (Enviada), linked to the open trip."""
	from enfa_marketplace.estimacion import calcular_estimado

	if not viaje.transportista_slug or viaje.cotizacion_flete:
		return viaje.cotizacion_flete
	estimado = calcular_estimado(viaje.origen, viaje.destino, viaje.tipo_de_unidad, viaje.cliente, solo_cache=True)
	if not estimado or not flt(estimado.distancia_km):
		return None
	cf = crear_cotizacion_folio(
		{
			"cliente": viaje.cliente,
			"company": viaje.company or comisiones.company_plataforma(),
			"origen": viaje.origen,
			"destino": viaje.destino,
			"fecha_viaje": viaje.fecha,
			"tipo_de_unidad": viaje.tipo_de_unidad,
			"carga": viaje.carga,
			"viaje": viaje.name,
		},
		estimado,
		viaje.transportista_slug,
		"Widget",
	)
	frappe.db.set_value(
		"Viaje", viaje.name,
		{"cotizacion_flete": cf.name, "precio_cotizado": cf.precio_sugerido, "costo_cotizado": cf.costo_total},
	)
	viaje.cotizacion_flete = cf.name
	return cf.name


def whatsapp_destino(slug=None):
	"""Number for "Quiero que me atiendan por WhatsApp", read at quote time (instructions-26121715): the carrier's
	saved public WhatsApp (custom_whatsapp_publico, else custom_whatsapp); the platform's channel only when the carrier
	has none configured or there is no carrier. The platform's channel is the Canal WhatsApp row ENFA
	Settings.canal_cotizador names (instructions-26122216; the legacy whatsapp_plataforma is no longer read); a missing
	or blocked channel gives no number, so no button is shown."""
	from enfa_marketplace import canales

	numero = None
	supplier = supplier_por_slug(slug) if slug else None
	if supplier:
		datos = frappe.db.get_value("Supplier", supplier, ["custom_whatsapp_publico", "custom_whatsapp"], as_dict=True)
		numero = datos.custom_whatsapp_publico or datos.custom_whatsapp
	return numero or canales.numero_para("canal_cotizador")


def mensaje_whatsapp(cf):
	"""Prefilled text. "Coticé la ruta" and "Folio:" are what the Kapso intent looks for."""
	return _("Hola, coticé la ruta {0} → {1} ({2}). Folio: {3}. Quiero que me atiendan por WhatsApp.").format(
		cf.origen, cf.destino, cf.tipo_de_unidad, cf.custom_folio_publico
	)


def whatsapp_url(numero, texto):
	return "https://api.whatsapp.com/send/?phone={}&text={}&type=phone_number&app_absent=0".format(
		quote(numero.lstrip("+")), quote(texto)
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=10 * 60)
def cotizar_publico(origen, destino, tipo_de_unidad, transportista=None, fecha=None, carga=None, nombre=None,
                    telefono=None, email=None, sitio_web=None):
	"""Public quote form (/cotizar-flete, optionally ?transportista=<slug>): route + Cotizacion Flete engine →
	submitted quote with a public folio, an optional Lead with the contact data, and the WhatsApp link with the folio.
	Guest, rate-limited; sitio_web is a honeypot that real visitors never fill."""
	from enfa_marketplace.estimacion import calcular_estimado

	if sitio_web:
		frappe.throw(_("Solicitud no válida."))
	origen, destino = (origen or "").strip()[:140], (destino or "").strip()[:140]
	if not (origen and destino):
		frappe.throw(_("Indique origen y destino."))
	if not frappe.db.exists("Tipo de Unidad", {"name": tipo_de_unidad, "activo": 1}):
		frappe.throw(_("Tipo de Unidad no válido."))
	slug = (transportista or "").strip().lower()
	slug = slug if supplier_por_slug(slug) else None
	telefono = normalizar_whatsapp((telefono or "").strip()[:20])
	if telefono and not E164.match(telefono if telefono.startswith("+") else "+" + telefono):
		frappe.throw(_("WhatsApp no válido: incluya la clave de país, por ejemplo +5215512345678."))
	if telefono and not telefono.startswith("+"):
		telefono = "+" + telefono
	email = (email or "").strip()[:140]
	if email and not frappe.utils.validate_email_address(email):
		frappe.throw(_("Correo no válido."))
	fecha = frappe.utils.getdate(fecha) if fecha else None
	if fecha and fecha < frappe.utils.getdate():
		frappe.throw(_("La fecha del viaje ya pasó."))

	estimado = calcular_estimado(origen, destino, tipo_de_unidad)
	if not estimado or not flt(estimado.distancia_km):
		return {"ok": False, "mensaje": _("No pudimos calcular la ruta. Revise origen y destino o escríbanos por WhatsApp.")}
	if flt(estimado.precio_estimado) <= 0:
		return {"ok": False, "mensaje": _("No tenemos tarifa para esa unidad todavía. Escríbanos por WhatsApp.")}

	cf = crear_cotizacion_folio(
		{
			"origen": origen,
			"destino": destino,
			"tipo_de_unidad": tipo_de_unidad,
			"fecha_viaje": fecha,
			"carga": (carga or "").strip()[:500] or None,
			"vigencia_hasta": frappe.utils.add_days(frappe.utils.today(), VIGENCIA_DIAS_PUBLICA),
		},
		estimado,
		slug,
		"Widget" if slug else "Portal",
	)
	lead = registrar_lead(cf.custom_folio_publico, slug, nombre, telefono, email) if (nombre or telefono or email) else None

	numero = whatsapp_destino(slug)
	return {
		"ok": True,
		"folio": cf.custom_folio_publico,
		"precio_estimado": flt(cf.precio_sugerido, 2),
		"moneda": cf.moneda or "MXN",
		"distancia_km": round(flt(cf.distancia_km), 1),
		"duracion_horas": round(flt(estimado.duracion_horas), 1),
		"incluye_casetas": estimado.incluye_casetas,
		"fuente": estimado.fuente,
		"vigencia_hasta": str(cf.vigencia_hasta) if cf.vigencia_hasta else None,
		"lead": bool(lead),
		"whatsapp_url": whatsapp_url(numero, mensaje_whatsapp(cf)) if numero else None,
	}


# first-touch attribution on an existing Lead (owner decision 1 = (b), instructions-26122618): written only while empty
PRIMER_TOQUE = ("custom_origen_widget", "custom_transportista_slug", "custom_perfil_landing")


def registrar_lead(folio, slug, nombre, telefono, email, origen=None, extras=None, solo_si_vacio=(), fusionar_json=()):
	"""Lead for a public contact: the quote forms and widget (with a folio) and the landing form (Landing P3, no
	folio). A returning visitor (same WhatsApp, else same email) keeps one Lead, which takes the newest folio when one
	is given: ERPNext refuses a second Lead with the same email. `origen` defaults to the quote forms' rule (Widget on
	a carrier page, else Portal); only the landing passes "Landing". `extras` are more Lead fields (P3: profile, UTM,
	consent); on an existing Lead only the values given (not None) are written.

	Attribution is first-touch (owner decision 1 = (b), instructions-26122618): custom_origen_widget,
	custom_transportista_slug and custom_perfil_landing (PRIMER_TOQUE) and the fields named in `solo_si_vacio` (the
	landing's four UTM fields) are written only while the Lead has them empty, so a later submission with another
	origin, carrier or profile keeps the first values and a submission from the platform home (no slug) never erases
	the carrier slug; the JSON-object fields named in `fusionar_json` merge key by key into the stored value, stored
	keys winning (custom_utm_original: first touch per key). Everything else given updates to the latest: the consent
	evidence and the current need from the landing (extras), the newest folio, and email_id when a new address comes
	and no other Lead holds it (ERPNext keeps it unique), the replaced address staying on the timeline as a timestamped
	Comment (anotar_correo_reemplazado; owner option (a), instructions-26122619); custom_folio_cotizacion is never
	blanked. A known email arriving with another WhatsApp keeps its stored numbers and gets the new one as a
	timestamped Comment, and a Lead without any number takes the one received (anotar_whatsapp_nuevo; owner
	decision, instructions-26122503)."""
	origen = origen or ("Widget" if slug else "Portal")
	extras = {campo: valor for campo, valor in (extras or {}).items() if valor is not None}
	existente = None
	if telefono:
		existente = frappe.db.get_value("Lead", {"mobile_no": telefono}, "name")
	if not existente and email:
		existente = frappe.db.get_value("Lead", {"email_id": email}, "name")
		if existente and telefono:
			extras.update(anotar_whatsapp_nuevo(existente, telefono, origen))
	if existente:
		valores = {"custom_origen_widget": origen, "custom_transportista_slug": slug}
		if folio:
			valores["custom_folio_cotizacion"] = folio
		valores.update(extras)
		primer_toque = tuple(dict.fromkeys((*PRIMER_TOQUE, *solo_si_vacio)))
		campos = [campo for campo in (*primer_toque, *fusionar_json) if campo in valores]
		actuales = frappe.db.get_value("Lead", existente, [*campos, "email_id"], as_dict=True) or {}
		anterior = actuales.get("email_id") or ""
		if email and email != anterior and not frappe.db.exists(
			"Lead", {"email_id": email, "name": ["!=", existente]}
		):
			valores["email_id"] = email  # a newly provided address, unless another Lead already holds it
			if anterior:  # replaced, not first set: the previous address stays on the timeline (owner option (a))
				anotar_correo_reemplazado(existente, anterior, email, origen)
		if campos:
			for campo in primer_toque:
				if actuales.get(campo):
					valores.pop(campo, None)
			for campo in fusionar_json:
				if campo in valores:
					fusionado = fusionar_json_guardado(actuales.get(campo), valores[campo])
					if fusionado is None:
						valores.pop(campo)
					else:
						valores[campo] = fusionado
		frappe.db.set_value("Lead", existente, valores)
		return existente
	return frappe.get_doc(
		{
			"doctype": "Lead",
			"first_name": (nombre or "").strip()[:100] or _("Prospecto {0}").format(folio or origen),
			"mobile_no": telefono,
			"whatsapp_no": telefono,
			"email_id": email or None,
			"custom_folio_cotizacion": folio,
			"custom_origen_widget": origen,
			"custom_transportista_slug": slug,
			**extras,
		}
	).insert(ignore_permissions=True).name


def fusionar_json_guardado(guardado, nuevo):
	"""First touch key by key for a field holding a JSON object (Landing P3's custom_utm_original, instructions-26122509):
	the keys already stored win, the keys the new value brings are added. Returns the merged JSON text, or None when
	nothing would change (the field is then left alone). A stored value that is not a JSON object is never replaced."""
	try:
		actual = json.loads(guardado) if guardado else {}
		entrante = json.loads(nuevo) if nuevo else {}
	except (TypeError, ValueError):
		return None if guardado else nuevo
	if not isinstance(actual, dict) or not isinstance(entrante, dict):
		return None if guardado else nuevo
	combinado = {**entrante, **actual}
	if combinado == actual:
		return None
	return json.dumps(combinado, ensure_ascii=False)


def anotar_whatsapp_nuevo(lead, telefono, origen):
	"""A Lead found by email whose stored WhatsApp is another number: mobile_no / whatsapp_no stay as they are (the
	dedup by mobile keeps finding the known number) and the new number is appended once, with the time and the
	origin, as a Comment on the Lead's timeline. The legacy +521 form of the same Mexican number is not another
	number. A Lead without any number takes the one received: the fields to write are returned."""
	actual = frappe.db.get_value("Lead", lead, ["mobile_no", "whatsapp_no"], as_dict=True) or frappe._dict()
	guardados = [numero for numero in (actual.mobile_no, actual.whatsapp_no) if numero]
	if not guardados:
		return {"mobile_no": telefono, "whatsapp_no": telefono}
	conocidos = set()
	for numero in guardados:
		conocidos.update(variantes_telefono(numero) or [numero])
	if telefono in conocidos:
		return {}
	filtros = {"reference_doctype": "Lead", "reference_name": lead, "comment_type": "Comment"}
	if frappe.db.exists("Comment", {**filtros, "content": ["like", f"%{telefono}%"]}):
		return {}
	frappe.get_doc(
		{
			"doctype": "Comment",
			**filtros,
			"content": _("Nuevo WhatsApp recibido el {0} desde {1}: {2}. Se conserva el registrado: {3}.").format(
				now_datetime().strftime("%Y-%m-%d %H:%M"), origen, telefono, guardados[0]
			),
		}
	).insert(ignore_permissions=True)
	return {}


def anotar_correo_reemplazado(lead, anterior, nuevo, origen):
	"""A repeat submission that replaces the Lead's email_id (registrar_lead): the previous address is kept on the Lead's
	timeline as a Comment with the time, the origin and the new address, so the change stays traceable without any
	other field or version (owner option (a), instructions-26122619). Same pattern as anotar_whatsapp_nuevo."""
	frappe.get_doc(
		{
			"doctype": "Comment",
			"reference_doctype": "Lead",
			"reference_name": lead,
			"comment_type": "Comment",
			"content": _("Correo reemplazado el {0} desde {1}: antes {2}, ahora {3}.").format(
				now_datetime().strftime("%Y-%m-%d %H:%M"), origen, anterior, nuevo
			),
		}
	).insert(ignore_permissions=True)


# Embeddable widget (/widget/cotizar and the loader script, instructions-26121713/14): Victoria's approved widget,
# lead-first, on the same engine and folio as /cotizar-flete. No Viaje: the trip is created when the customer
# continues on WhatsApp (whatsapp.cotizar_y_crear_viaje converts the Lead).

PESO_MAX_KG = 80000
# Victoria's icon set, chosen by keywords of the Tipo de Unidad name (the catalog itself stays data: Tipo de Unidad)
ICONOS_UNIDAD = (
	("portacontenedor", ("portacontenedor", "contenedor")),
	("lowboy", ("lowboy", "cama baja")),
	("full", ("full", "doble remolque")),
	("refrigerado", ("thermo", "termo", "refriger")),
	("plataforma", ("plataforma",)),
	("trailer48", ("48",)),
	("trailer", ("trailer", "caja seca", "53")),
	("torton", ("torton",)),
	("rabon", ("rabon",)),
)


def _sin_acentos(texto):
	import unicodedata

	return "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn").lower()


def icono_unidad(nombre):
	"""Icon key for a unit type name; camionetas and anything unknown use the small truck (rabon)."""
	texto = _sin_acentos(nombre)
	for icono, claves in ICONOS_UNIDAD:
		if any(clave in texto for clave in claves):
			return icono
	return "rabon"


def unidades_widget(slug=None):
	"""Active unit types, the carrier's own first: name, tab labels (split on " · ") and icon key."""
	tipos = frappe.get_all("Tipo de Unidad", filters={"activo": 1}, pluck="name", order_by="name asc")
	propios = [t for t in (datos_prefill(slug)["tipos_de_unidad"] if slug else []) if t in tipos]
	unidades = []
	for nombre in propios + [t for t in tipos if t not in propios]:
		corto, _sep, sub = nombre.partition(" · ")
		unidades.append({"name": nombre, "short": corto.strip(), "sub": sub.strip(), "icon": icono_unidad(nombre)})
	return unidades


def dominios_desechables():
	"""Disposable-email domains, one per line in ENFA Settings (data, seeded by patch v1_2.dominios_correo_desechable)."""
	texto = frappe.db.get_single_value("ENFA Settings", "dominios_correo_desechable") or ""
	return {d.strip().lower().lstrip("@") for d in texto.splitlines() if d.strip() and not d.strip().startswith("#")}


def dominio_recibe_correo(dominio):
	"""MX check (Victoria, instructions-26121715): False only when DNS says the domain cannot receive mail —
	NXDOMAIN, a null MX (RFC 7505) or no MX and no A/AAAA record. Timeouts and resolver failures let it through
	(fail open: a DNS outage must not stop real customers). Answers are cached for a day."""
	import dns.exception
	import dns.resolver

	clave = f"enfa_marketplace:dominio_mx:{dominio}"
	guardado = frappe.cache.get_value(clave)
	if guardado is not None:
		return bool(guardado)
	try:
		respuesta = dns.resolver.resolve(dominio, "MX", lifetime=3)
		recibe = any(str(r.exchange).rstrip(".") for r in respuesta)  # a lone "0 ." is a null MX: no mail
	except dns.resolver.NXDOMAIN:
		recibe = False
	except dns.resolver.NoAnswer:
		recibe = False
		for tipo in ("A", "AAAA"):  # no MX: mail goes to the domain's address record (RFC 5321)
			try:
				dns.resolver.resolve(dominio, tipo, lifetime=3)
				recibe = True
				break
			except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
				continue
			except dns.exception.DNSException:
				return True
	except dns.exception.DNSException:
		return True
	frappe.cache.set_value(clave, int(recibe), expires_in_sec=24 * 60 * 60)
	return recibe


def validar_dominio_correo(email):
	"""Server side of the widget's email check: disposable domains (and their subdomains) and domains that cannot
	receive mail are refused before any Lead is created."""
	dominio = email.rsplit("@", 1)[-1].strip().lower()
	desechables = dominios_desechables()
	if dominio in desechables or any(dominio.endswith("." + d) for d in desechables):
		frappe.throw(_("No aceptamos correos temporales. Usa tu correo personal o de trabajo."))
	if not dominio_recibe_correo(dominio):
		frappe.throw(_("Ese correo no puede recibir mensajes: revisa que el dominio esté bien escrito."))


def estado_widget(supplier):
	"""The embeddable widget (iframe / script) is a paid feature: plan feature widget_embebible (Pro, Premium), or a
	grace window (Supplier.custom_widget_grace_until, inclusive) on a plan without it (instructions-26121802).
	gracia_expirada: the window is over and the plan still has no widget → the carrier portal shows a banner.
	Kordinia's credit (marca_blanca) stays with the plan; grace does not change it."""
	if not supplier:
		return frappe._dict(habilitado=False, por_plan=False, gracia_hasta=None, gracia_expirada=False)
	datos = frappe.db.get_value("Supplier", supplier, ["custom_plan", "custom_widget_grace_until"], as_dict=True) or {}
	por_plan = bool(features_por_plan(datos.get("custom_plan"))["widget_embebible"])
	gracia = getdate(datos["custom_widget_grace_until"]) if datos.get("custom_widget_grace_until") else None
	hoy = getdate(today())
	return frappe._dict(
		habilitado=por_plan or bool(gracia and gracia >= hoy),
		por_plan=por_plan,
		gracia_hasta=gracia,
		gracia_expirada=bool(not por_plan and gracia and gracia < hoy),
	)


def widget_habilitado(supplier):
	return estado_widget(supplier).habilitado


def privacidad_url():
	"""The privacy notice: the published Web Page at /privacidad (Hugh's decision 26121715), else None (no link)."""
	return "/privacidad" if frappe.db.exists("Web Page", {"route": "privacidad", "published": 1}) else None


def url_publica():
	"""Public base URL for embed code: the site's host_name when set (get_url appends the bench port in developer
	mode, e.g. https://enfa-test.ngrok.io:8002, which a carrier's site cannot reach), else get_url()."""
	host = (frappe.local.conf.host_name or "").strip().rstrip("/")
	if host.startswith(("http://", "https://")):
		return host
	return frappe.utils.get_url().rstrip("/")


def fecha_larga(fecha):
	"""18 de diciembre → "viernes, 18 de diciembre de 2026", as in Victoria's WhatsApp message."""
	from babel.dates import format_date

	return format_date(frappe.utils.getdate(fecha), format="full", locale="es_MX") if fecha else "fecha por confirmar"


def mensaje_widget(nombre, origen, destino, unidad, fecha, folio):
	"""Victoria's exact preloaded text: no price, km, email or postal codes."""
	return (
		f"Hola, soy {nombre}. Coticé la Ruta: {origen} → {destino} • Unidad: {unidad} • "
		f"Fecha de carga: {fecha_larga(fecha)} • Folio: {folio} "
		"¿Me pueden confirmar la tarifa final y disponibilidad por favor?"
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=10 * 60)
def cotizar_widget(nombre, email, origen, destino, tipo_de_unidad, transportista=None, fecha=None, notas=None,
                   peso_kg=None, sitio_web=None):
	"""Widget quote, lead-first: the Lead (name + email, one per email) is saved with the folio before any price is
	returned. Priced route: submitted Cotizacion Flete with that folio (as /cotizar-flete). No price (route not found
	or no cost data for the unit): the Lead keeps the folio and a comment with the request, priced false. Never
	returns cost, commission or carrier prices. Guest, rate-limited per IP; sitio_web is a honeypot."""
	from enfa_marketplace.estimacion import calcular_estimado

	if sitio_web:
		frappe.throw(_("Solicitud no válida."))
	nombre = " ".join(str(nombre or "").split())[:100]
	if len(nombre) < 2:
		frappe.throw(_("Escribe tu nombre."))
	email = (email or "").strip().lower()[:140]
	if not email or not frappe.utils.validate_email_address(email):
		frappe.throw(_("Escribe un correo válido, ej. nombre@empresa.com."))
	origen, destino = " ".join((origen or "").split())[:140], " ".join((destino or "").split())[:140]
	if not (origen and destino):
		frappe.throw(_("Indica origen y destino."))
	if origen.casefold() == destino.casefold():
		frappe.throw(_("El destino debe ser distinto al origen."))
	if not frappe.db.exists("Tipo de Unidad", {"name": tipo_de_unidad, "activo": 1}):
		frappe.throw(_("Tipo de Unidad no válido."))
	slug = (transportista or "").strip().lower()
	slug = slug if supplier_por_slug(slug) else None
	try:
		fecha = frappe.utils.getdate(fecha) if fecha else None
	except Exception:
		frappe.throw(_("Fecha no válida."))
	if fecha and fecha < frappe.utils.getdate():
		frappe.throw(_("La fecha de carga ya pasó."))
	peso = None
	if peso_kg not in (None, ""):
		try:
			peso = float(peso_kg)
		except (TypeError, ValueError):
			peso = -1
		if not 0 <= peso <= PESO_MAX_KG:
			frappe.throw(_("Peso no válido."))
	notas = (notas or "").strip()[:500]
	carga = "; ".join(filter(None, [_("Peso aprox.: {0} kg").format(f"{peso:,.0f}") if peso else None, notas])) or None

	validar_dominio_correo(email)  # DNS: after the cheap checks, before anything is saved
	folio = nuevo_folio()
	lead = registrar_lead(folio, slug, nombre, None, email)  # lead-first: saved before the price is computed
	estimado = calcular_estimado(origen, destino, tipo_de_unidad)
	priced = bool(estimado and flt(estimado.distancia_km) and flt(estimado.precio_estimado) > 0)
	cf = None
	if priced:
		cf = crear_cotizacion_folio(
			{
				"origen": origen,
				"destino": destino,
				"tipo_de_unidad": tipo_de_unidad,
				"fecha_viaje": fecha,
				"carga": carga,
				"vigencia_hasta": frappe.utils.add_days(frappe.utils.today(), VIGENCIA_DIAS_PUBLICA),
			},
			estimado,
			slug,
			"Widget" if slug else "Portal",
			folio=folio,
		)
	else:
		frappe.get_doc("Lead", lead).add_comment(
			"Comment",
			frappe.utils.escape_html(
				_("Solicitud sin tarifa {0}: {1} → {2} · {3} · {4}{5}").format(
					folio, origen, destino, tipo_de_unidad, fecha_larga(fecha), f" · {carga}" if carga else ""
				)
			),
		)
	numero = whatsapp_destino(slug)
	return {
		"ok": True,
		"priced": priced,
		"folio": folio,
		"cotizacion": cf.name if cf else None,
		"viaje": None,
		"precio_sugerido": flt(cf.precio_sugerido, 2) if cf else None,
		"moneda": (cf.moneda if cf else None) or "MXN",
		"distancia_km": round(flt(estimado.distancia_km)) if estimado and flt(estimado.distancia_km) else None,
		"incluye_casetas": bool(estimado and estimado.incluye_casetas) if cf else None,
		"origen": origen,
		"destino": destino,
		"tipo_de_unidad": tipo_de_unidad,
		"fecha": str(fecha) if fecha else None,
		"fecha_larga": fecha_larga(fecha),
		"vigencia_hasta": str(cf.vigencia_hasta) if cf and cf.vigencia_hasta else None,
		"whatsapp_url": whatsapp_url(numero, mensaje_widget(nombre, origen, destino, tipo_de_unidad, fecha, folio))
		if numero
		else None,
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=300, seconds=60)
def cotizador_js(transportista=None):
	"""Loader for carrier sites (plans with widget_embebible): <script src=".../api/method/enfa_marketplace.api.public.
	cotizador_js?transportista=<slug>" async></script>. Puts the hero iframe in #enfa-cotizador (or data-hero) and the floating bubble (unless
	data-burbuja="0"); the widget itself is always served from here, so updates reach every installed site."""
	import json
	import os

	from werkzeug.wrappers import Response

	slug = (transportista or "").strip().lower()
	supplier = supplier_por_slug(slug)
	config = None
	if widget_habilitado(supplier):  # Gratis: only the /cotizar-flete link, no embed
		datos = frappe.db.get_value("Supplier", supplier, ["supplier_name", "custom_color"], as_dict=True)
		base = url_publica()
		config = {
			"slug": slug,
			"base": base,
			"origen": "/".join(base.split("/")[:3]),
			"nombre": datos.supplier_name or supplier,
			"color": datos.custom_color if COLOR_HEX.match(datos.custom_color or "") else COLOR_DEFAULT,
		}
	ruta = os.path.join(os.path.dirname(os.path.dirname(__file__)), "public", "js", "cotizador-loader.js")
	with open(ruta, encoding="utf-8") as f:
		codigo = f.read()
	cuerpo = f"/* ENFA cotizador */\n(function(ENFA_COTIZADOR){{\n{codigo}\n}})({json.dumps(config, ensure_ascii=False)});\n"
	resp = Response(cuerpo, mimetype="application/javascript")
	resp.headers["Cache-Control"] = "public, max-age=300"
	return resp
