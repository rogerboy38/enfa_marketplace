# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P5 (spec 5.2, 5.4, 5.5, 10, 11; decisions OD-1 (a), N10, Q10; instructions-26122607): the data behind the
platform home /inicio. Read-only queries over Landing Plataforma, Supplier, Pagina Transportista, Viaje and the
coverage table; the figures are cached for an hour. Rules:

- figures (5.4) are computed, never typed: active carriers (enabled, public, with a published page), completed trips
  (Viaje.status Entregado / Cerrado) and states with coverage (distinct normalized Cobertura Transportista.estado of
  the active carriers); each hides below its minimum (min_transportistas / min_viajes / min_estados), the section
  hides when none qualifies or mostrar_cifras is off; money never appears; demo / test records are excluded (Q10:
  custom_slug transportes-demo, a name or slug containing "demo" or "test", and their trips);
- trust (3.8) shows only once at least one public, published, non-demo carrier is Verificado;
- featured carriers: custom_destacado + public + enabled + published, up to max_destacados;
- services: the two blocks of Landing Plataforma.servicios (activo rows, ordered);
- clients and the success story only with consent (N10);
- footer items render only when set; WhatsApp through normalizar_whatsapp; social links https only.
Review fixes (instructions-26122608): a carrier counts as public while its page has a published snapshot
(contenido_publicado), whatever the draft's estado (F2); the brand is Website Settings app_name / app_logo (F4); menu
anchors to sections absent from the page are dropped and the two contact rows preselect the form's profile (F5);
home_page = "inicio" is for guests only — home_page_usuario (hook get_website_user_home_page) sends signed-in users to
"me", which Frappe maps to the desk or the portal (F1, owner's Option A); demo / test match whole words (note).
Every value that reaches the template is escaped there (Frappe's Jinja does not autoescape)."""

import json
import re
import unicodedata
from datetime import date

import frappe
from frappe import _
from frappe.utils import cint, cstr, format_date, get_url

from enfa_marketplace.api.public import privacidad_url, whatsapp_url
from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import imagen_publica
from enfa_marketplace.landing import colores, consultas


CACHE_CIFRAS = "enfa_inicio_cifras"
CACHE_SEGUNDOS = 3600
ESTADOS_COMPLETADOS = ("Entregado", "Cerrado")
PUBLICOS = ("Quien envía carga", "Transportistas")
ETIQUETAS_PUBLICO = {"Quien envía carga": "Para quien envía carga", "Transportistas": "Para transportistas"}
ICONOS = {"documento", "camion", "reloj", "escudo", "globo", "check"}
DEMO_SLUG = "transportes-demo"
DEMO_PALABRAS = {"demo", "test"}  # whole words only: "Contestal" and "Demoliciones" are real names (review note)
PERFILES_MENU = {"#contacto-cliente": "Necesito transporte", "#contacto-transportista": "Soy transportista"}  # F5 anchors in the form
ANCLAS_FIJAS = {"inicio", "contacto", "contacto-cliente", "contacto-transportista", "lp-footer", "top"}
REDES = {"Facebook", "Instagram", "LinkedIn", "TikTok", "YouTube"}
RUTA_COTIZAR = "/cotizar-flete"
RUTA_PORTAL = "/viajes-abiertos"
RUTA_LANDING = "/transportista/{slug}/landing"
NOMBRE_PLATAFORMA = "ENFA"  # fallback when Website Settings.app_name is empty (the patch seeds "ENFA")
TITULO_DEFAULT = "Cotiza tu flete y encuentra transportistas"
SUBTITULO_DEFAULT = "Publica tu carga, recibe cotizaciones y sigue tu viaje hasta la entrega."
CONFIANZA_TITULO_DEFAULT = "Cómo revisamos a los transportistas"
CONFIANZA_TEXTO_DEFAULT = (
	"El personal de ENFA revisa el RFC y el permiso SICT (federal) de cada transportista que lo solicita, con los "
	"documentos que sube a su cuenta. Solo quien pasa la revisión muestra la insignia «Verificado» en su página."
)
CONFIANZA_PUNTOS = (
	("documento", "RFC y constancia de situación fiscal revisados"),
	("escudo", "Permiso SICT federal revisado con su documento"),
	("check", "La insignia «Verificado» solo aparece tras la revisión"),
)
META_DESCRIPCION_MAX = 155
ESPACIOS = re.compile(r"\s+")


# --- helpers ---------------------------------------------------------------------------------------------------------


def _texto(valor, maximo):
	return ESPACIOS.sub(" ", cstr(valor)).strip()[:maximo]


def _destino_seguro(destino):
	"""Anchors, site paths and https links only: nothing else may become an href."""
	return destino.startswith("#") or (destino.startswith("/") and not destino.startswith("//")) or destino.startswith(
		"https://"
	)


def normalizar_estado(valor):
	"""One key per state whatever the typing: trimmed, lower case, accents removed, inner spaces collapsed."""
	texto = ESPACIOS.sub(" ", cstr(valor)).strip().lower()
	return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _palabras(texto):
	return set(re.split(r"[^a-z0-9]+", cstr(texto).lower()))


def es_demo(nombre, slug=None, docname=None):
	"""Q10: the demo carrier (slug transportes-demo) and anything whose name (supplier_name or the document name) or
	slug carries the WORD "demo" or "test" (case-insensitive, whole words: "Transportes Demo", "fletes-test", "_Test
	ENFA" match; "Contestal" and "Demoliciones" do not)."""
	slug = cstr(slug).strip().lower()
	if slug == DEMO_SLUG:
		return True
	return bool((_palabras(nombre) | _palabras(docname) | _palabras(slug)) & DEMO_PALABRAS)


# --- carriers --------------------------------------------------------------------------------------------------------


def transportistas_publicos():
	"""Enabled Suppliers with the public page on and a PUBLISHED page: a Pagina Transportista (name = supplier) whose
	contenido_publicado holds a snapshot, exactly what the carrier landing serves (F2: the draft's estado turns
	Borrador while the carrier edits and the public page stays live; a Publicada page without a snapshot is not
	public). Demo / test carriers are included here and filtered by each caller (Q10 applies to the figures and the
	trust section; featured carriers are the staff's explicit choice)."""
	filas = frappe.get_all(
		"Supplier",
		filters={"disabled": 0, "custom_public_enabled": 1},
		fields=["name", "supplier_name", "custom_slug", "custom_logo", "custom_destacado", "custom_verificacion_estado"],
		order_by="supplier_name asc, name asc",
	)
	if not filas:
		return []
	publicadas = {
		p.name
		for p in frappe.get_all(
			"Pagina Transportista",
			filters={"name": ["in", [f.name for f in filas]]},
			fields=["name", "contenido_publicado"],
		)
		if _snapshot_publicado(p.contenido_publicado)
	}
	salida = []
	for f in filas:
		slug = cstr(f.custom_slug).strip().lower()
		if f.name in publicadas and slug:
			f.slug = slug
			f.demo = es_demo(f.supplier_name, slug, f.name)
			salida.append(f)
	return salida


def _snapshot_publicado(contenido):
	"""Same reading as landing.consultas.snapshot_publico: a non-empty dict means a published page."""
	if not contenido:
		return False
	if isinstance(contenido, dict):
		return bool(contenido)
	try:
		snapshot = json.loads(contenido)
	except (TypeError, ValueError):
		return False
	return isinstance(snapshot, dict) and bool(snapshot)


def transportistas_activos():
	"""The carriers the figures and the trust section count: public, published and not demo / test (Q10)."""
	return [f for f in transportistas_publicos() if not f.demo]


def _estados_cobertura(suppliers):
	"""Distinct normalized states of these carriers' coverage rows, with the first spelling seen for display."""
	if not suppliers:
		return {}
	estados = {}
	for c in frappe.get_all(
		"Cobertura Transportista",
		filters={"parenttype": "Supplier", "parent": ["in", suppliers]},
		fields=["estado"],
		order_by="parent asc, idx asc",
		parent_doctype="Supplier",
	):
		clave = normalizar_estado(c.estado)
		if clave and clave not in estados:
			estados[clave] = ESPACIOS.sub(" ", cstr(c.estado)).strip()
	return estados


# --- figures (5.4) ----------------------------------------------------------------------------------------------------


def calcular_cifras():
	"""The three raw counts, never cached here and never money: active carriers, completed trips (Entregado /
	Cerrado, excluding the trips of demo / test carriers), states with coverage of the active carriers."""
	activos = transportistas_activos()
	demo = [f.name for f in transportistas_publicos() if f.demo]
	demo += [
		s.name
		for s in frappe.get_all("Supplier", fields=["name", "supplier_name", "custom_slug"])
		if s.name not in demo and es_demo(s.supplier_name, s.custom_slug, s.name)
	]
	condiciones, valores = ["status in %(estados)s", "docstatus < 2"], {"estados": tuple(ESTADOS_COMPLETADOS)}
	if demo:
		condiciones.append("(transportista is null or transportista not in %(demo)s)")  # a platform trip without a carrier counts
		valores["demo"] = tuple(demo)
	viajes = frappe.db.sql(f"select count(*) from `tabViaje` where {' and '.join(condiciones)}", valores)[0][0]
	return {
		"transportistas": len(activos),
		"viajes": cint(viajes),
		"estados": len(_estados_cobertura([f.name for f in activos])),
	}


def cifras():
	"""calcular_cifras() behind a one-hour cache (spec 5.4)."""
	guardado = frappe.cache.get_value(CACHE_CIFRAS)
	if isinstance(guardado, dict) and set(guardado) == {"transportistas", "viajes", "estados"}:
		return guardado
	datos = calcular_cifras()
	frappe.cache.set_value(CACHE_CIFRAS, datos, expires_in_sec=CACHE_SEGUNDOS)
	return datos


def limpiar_cache_cifras():
	frappe.cache.delete_value(CACHE_CIFRAS)


def cifras_visibles(plataforma):
	"""The figures the home shows: each only at or above its minimum; [] hides the section (also when mostrar_cifras
	is off). Labels only, numbers as integers: the template never formats money."""
	if not cint(plataforma.mostrar_cifras):
		return []
	datos = cifras()
	minimos = (
		("transportistas", max(cint(plataforma.min_transportistas), 1), _("Transportistas activos")),
		("viajes", max(cint(plataforma.min_viajes), 1), _("Viajes completados")),
		("estados", max(cint(plataforma.min_estados), 1), _("Estados con cobertura")),
	)
	return [
		{"clave": clave, "valor": cint(datos.get(clave)), "etiqueta": etiqueta}
		for clave, minimo, etiqueta in minimos
		if cint(datos.get(clave)) >= minimo
	]


# --- trust (3.8), featured, services, clients, media ------------------------------------------------------------------------


def confianza(plataforma):
	"""The trust section, only once a public, published, non-demo carrier is Verificado (P4b live); None hides it."""
	if not any((f.custom_verificacion_estado or "") == "Verificado" for f in transportistas_activos()):
		return None
	return {
		"titulo": _texto(plataforma.confianza_titulo, 120) or _(CONFIANZA_TITULO_DEFAULT),
		"texto": _texto(plataforma.confianza_texto, 600) or _(CONFIANZA_TEXTO_DEFAULT),
		"puntos": [{"icono": icono, "texto": _(texto)} for icono, texto in CONFIANZA_PUNTOS],
	}


def destacados(plataforma):
	"""Featured carriers: custom_destacado, public, enabled, published; up to max_destacados (default 6)."""
	maximo = cint(plataforma.max_destacados) or 6
	filas = [f for f in transportistas_publicos() if cint(f.custom_destacado)][:maximo]
	if not filas:
		return []
	estados = {}
	for f in filas:
		estados[f.name] = list(_estados_cobertura([f.name]).values())
	tarjetas = []
	for f in filas:
		tarjetas.append(
			{
				"nombre": f.supplier_name or f.name,
				"logo": imagen_publica(f.custom_logo),
				"unidades": frappe.db.count("Vehicle", {"custom_transportista": f.name}),
				"estados": estados[f.name],
				"url": RUTA_LANDING.format(slug=f.slug),
			}
		)
	return tarjetas


def servicios(plataforma):
	"""The two blocks of Landing Plataforma.servicios (activo rows, by orden then row order); each block only when it
	has rows; unsafe destinations are dropped (the item then has no link)."""
	bloques = {publico: [] for publico in PUBLICOS}
	filas = sorted((plataforma.servicios or []), key=lambda r: (cint(r.orden) or 999, cint(r.idx)))
	for r in filas:
		if not cint(r.activo) or r.publico not in bloques:
			continue
		titulo = _texto(r.titulo, 60)
		if not titulo:
			continue
		destino = cstr(r.destino).strip()
		bloques[r.publico].append(
			{
				"titulo": titulo,
				"texto": _texto(r.texto, 200),
				"icono": r.icono if r.icono in ICONOS else "check",
				"destino": destino if _destino_seguro(destino) else "",
			}
		)
	return [
		{"publico": publico, "etiqueta": _(ETIQUETAS_PUBLICO[publico]), "items": items}
		for publico, items in bloques.items()
		if items
	]


def clientes(plataforma):
	"""Client logos with consent only (N10) and the success story only with its own consent and a text."""
	filas = []
	for c in plataforma.clientes or []:
		nombre = _texto(c.nombre, 80)
		if cint(c.consentimiento) and nombre:
			filas.append({"nombre": nombre, "logo": imagen_publica(c.logo)})
	caso = None
	texto = _texto(plataforma.caso_exito_texto, 1000)
	if cint(plataforma.caso_exito_consentimiento) and texto:
		caso = {
			"titulo": _texto(plataforma.caso_exito_titulo, 120),
			"texto": texto,
			"autor": _texto(plataforma.caso_exito_autor, 80),
			"empresa": _texto(plataforma.caso_exito_empresa, 80),
		}
	return {"logos": filas, "caso": caso}


def menciones(plataforma):
	"""Media mentions: rows with a medium or a title; links https only; the date formatted for the site."""
	salida = []
	for m in plataforma.menciones or []:
		medio, titulo = _texto(m.medio, 80), _texto(m.titulo, 160)
		if not (medio or titulo):
			continue
		url = cstr(m.url).strip()
		salida.append(
			{
				"medio": medio,
				"titulo": titulo,
				"url": url if url.startswith("https://") else "",
				"fecha": format_date(m.fecha) if m.fecha else "",
			}
		)
	return salida


# --- header, hero, footer, SEO ------------------------------------------------------------------------------------------


def menu(presentes=None):
	"""Landing Plataforma.menu for the platform (Plataforma / Ambas, activo, safe destinations). With `presentes` (the
	ids of the sections this render shows) an anchor to a section that is not on the page is dropped (F5: "¿Quiénes
	somos?" pointed nowhere while the text was empty); the form's profile anchors are always present."""
	filas = []
	for f in consultas.contexto_menu("Plataforma"):
		etiqueta = cstr(f.get("etiqueta")).strip()
		destino = cstr(f.get("destino")).strip()
		if not etiqueta or not _destino_seguro(destino):
			continue
		if presentes is not None and destino.startswith("#") and destino[1:] not in (set(presentes) | ANCLAS_FIJAS):
			continue
		filas.append({"etiqueta": etiqueta, "destino": destino, "externo": destino.startswith("https://")})
	return filas


def marca():
	"""The brand from Website Settings (F4): app_name (fallback "ENFA") and app_logo (public files only; the website
	banner_image as a second choice; "" means the text brand with its initial)."""
	ajustes = frappe.db.get_value("Website Settings", "Website Settings", ["app_name", "app_logo", "banner_image"], as_dict=True) or frappe._dict()
	nombre = _texto(ajustes.get("app_name"), 60) or NOMBRE_PLATAFORMA
	return {"nombre": nombre, "logo": imagen_publica(ajustes.get("app_logo")) or imagen_publica(ajustes.get("banner_image"))}


def logo_plataforma():
	return marca()["logo"]


def home_page_usuario(user=None):
	"""Hook get_website_user_home_page (hooks.py; F1, owner's Option A): a signed-in user lands on "me" — Frappe maps
	it to the desk for System Users and to the portal for portal users — so Website Settings.home_page = "inicio"
	applies to guests only and the login redirect (redirect-to first, then the home page) keeps working. None for
	Guest lets Frappe fall through to Website Settings.home_page."""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None
	return "me"


def hero(plataforma):
	return {
		"titulo": _texto(plataforma.titulo_hero, 140) or _(TITULO_DEFAULT),
		"subtitulo": _texto(plataforma.subtitulo_hero, 300) or _(SUBTITULO_DEFAULT),
		"imagen": imagen_publica(plataforma.imagen_hero),
		"cta_primario": _texto(plataforma.cta_primario_texto, 40) or _("Publicar carga"),
		"cta_secundario": _texto(plataforma.cta_secundario_texto, 40) or _("Ir al portal de cargas"),
		"cta_primario_url": RUTA_COTIZAR,
		"cta_secundario_url": RUTA_PORTAL,
	}


def whatsapp_asesor(plataforma):
	"""(E.164 number, wa link) for the advisor's WhatsApp, or ("", "") when empty or invalid: no button then."""
	numero = normalizar_whatsapp(plataforma.whatsapp_asesor) or ""
	if not E164.match(numero):
		return "", ""
	texto = _("Hola, quiero más información sobre ENFA Marketplace. Vengo desde la página de inicio.")
	return numero, whatsapp_url(numero, texto)


def redes(plataforma):
	return [
		{"red": r.red, "url": cstr(r.url).strip()}
		for r in plataforma.redes or []
		if r.red in REDES and cstr(r.url).strip().startswith("https://")
	]


def pie(plataforma, presentes=None):
	numero, url = whatsapp_asesor(plataforma)
	return {
		"menu": menu(presentes),
		"privacidad_url": privacidad_url(),
		"whatsapp": numero,
		"whatsapp_url": url,
		"redes": redes(plataforma),
		"razon_social": _texto(plataforma.razon_social, 140),
		"domicilio": cstr(plataforma.domicilio_publico).strip()[:300],
		"anio": date.today().year,
	}


def host_actual():
	request = getattr(frappe.local, "request", None)
	host = (getattr(request, "host", "") or "") if request is not None else ""
	return host.split(":")[0].strip().lower()


def seo(plataforma, datos_hero, pie_datos, logo, nombre_marca=None):
	"""Title, description, canonical https://{dominio_produccion}/, OG tags, indexability (host must be the
	production domain) and the Organization JSON-LD; the JSON is serialized so no user text can close the script."""
	dominio = cstr(plataforma.dominio_produccion).strip().lower().rstrip("/")
	canonical = f"https://{dominio}/" if dominio else get_url("/")
	descripcion = (datos_hero["subtitulo"] or _(SUBTITULO_DEFAULT))[:META_DESCRIPCION_MAX]
	nombre_marca = nombre_marca or NOMBRE_PLATAFORMA
	titulo = f"{nombre_marca} · {datos_hero['titulo']}"
	indexable = bool(dominio) and host_actual() == dominio

	def absoluta(url):
		url = cstr(url).strip()
		if not url:
			return ""
		if url.startswith(("https://", "http://")):
			return url
		return f"https://{dominio}{url}" if dominio else get_url(url)

	organizacion = {
		"@context": "https://schema.org",
		"@type": "Organization",
		"name": pie_datos["razon_social"] or nombre_marca,
		"url": canonical,
		"description": descripcion,
	}
	if logo:
		organizacion["logo"] = absoluta(logo)
	if pie_datos["redes"]:
		organizacion["sameAs"] = [r["url"] for r in pie_datos["redes"]]
	if pie_datos["whatsapp"]:
		organizacion["contactPoint"] = {"@type": "ContactPoint", "telephone": pie_datos["whatsapp"], "contactType": "customer service"}
	if pie_datos["domicilio"]:
		organizacion["address"] = {"@type": "PostalAddress", "streetAddress": pie_datos["domicilio"]}
	json_ld = json.dumps(organizacion, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
	return {
		"titulo": titulo,
		"descripcion": descripcion,
		"canonical": canonical,
		"indexable": indexable,
		"imagen": absoluta(datos_hero["imagen"]) or absoluta(logo),
		"json_ld": json_ld,
	}


def paleta(plataforma):
	"""The platform palette through landing.colores (contrast validated); ENFA's defaults when a value is off."""
	try:
		return colores.resolver(
			{
				"primario": plataforma.color_primario,
				"secundario": plataforma.color_secundario,
				"fondo": plataforma.color_fondo,
				"texto": plataforma.color_texto,
			}
		)
	except ValueError:
		return colores.resolver(None)
