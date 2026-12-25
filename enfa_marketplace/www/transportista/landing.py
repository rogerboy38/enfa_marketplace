# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/transportista/<slug> and /transportista/<slug>/landing: the carrier's public landing (Landing P2, spec 5.1, 9,
10 and 11; instructions-26122412 / 26122413).

The public sees the published snapshot (Pagina Transportista.contenido_publicado, read through
api.landing.snapshot_publico, the enfa_landing cache in front of landing.consultas since P3); the editable fields
are the draft and only the owner or staff see them, with
?vista_previa=1. Units, coverage, routes and schedule come live from the Supplier tables and Ruta Transportista,
never with tarifa_base, plates or notes. The private WhatsApp never reaches the page: only custom_whatsapp_publico
does. Colors are resolved by landing.colores and reach the template as CSS variables, never as free text."""

import json
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint, get_time, get_url

from enfa_marketplace.api import landing as api_landing
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.api.public import privacidad_url, transportista_publico, whatsapp_url
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import (
	MAX_QUIENES_SOMOS,
	MAX_SUBTITULO_HERO,
	MAX_TITULO_HERO,
	PLAN_DEFAULT,
	PLAN_LIMITS,
)
from enfa_marketplace.landing import colores, consultas

no_cache = 1

COLOR_DEFAULT = "#28BAA4"  # ENFA teal (Decision 1 / spec 1.1); a carrier with its own custom_color keeps it
COLOR_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
ROLES_STAFF = {"Operaciones", "System Manager"}  # review F2: Transportista Admin is a carrier role, not staff
IMAGEN_PUBLICA_PREFIJO = "/files/"  # review F3 / spec 11.4: only public uploads are rendered, never external URLs
META_DESCRIPCION_MAX = 155
RUTA_LANDING = "/transportista/{slug}/landing"
NO_ENCONTRADO = "/transportista-no-encontrado"
DIAS_CODIGO = {"L": "Lun", "M": "Mar", "X": "Mié", "J": "Jue", "V": "Vie", "S": "Sáb", "D": "Dom"}
ORDEN_DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
ICONOS_PASO = {"documento", "camion", "reloj", "escudo", "globo", "check"}
ESPACIOS = re.compile(r"\s+")
MOSTRAR = ("unidades", "cobertura", "rutas", "horario")


def get_context(context):
	slug = (frappe.form_dict.get("slug") or "").strip().lower()
	try:
		data = transportista_publico(slug)
	except (frappe.DoesNotExistError, frappe.ValidationError):
		_redirigir(NO_ENCONTRADO)  # 302: the carrier may enable the page later

	sup = data["supplier"]
	supplier = sup.name
	nombre = sup.supplier_name or supplier
	plan = sup.custom_plan or PLAN_DEFAULT
	limites = PLAN_LIMITS.get(plan) or PLAN_LIMITS[PLAN_DEFAULT]
	url_landing = RUTA_LANDING.format(slug=quote(slug))

	es_dueno, es_staff = _acceso(supplier, slug)
	vista_previa = cint(frappe.form_dict.get("vista_previa"))
	if vista_previa and not (es_dueno or es_staff):
		_redirigir(url_landing)  # the draft is for the owner and staff; anyone else gets the public page

	if vista_previa:
		vista = _vista_borrador(supplier, sup)
		version = 0
	else:
		snapshot = api_landing.snapshot_publico(supplier)  # P3: the enfa_landing cache in front of consultas (spec 15.4)
		if not snapshot:
			_redirigir(NO_ENCONTRADO)
		vista = _vista_snapshot(snapshot, sup)
		version = cint(frappe.db.get_value("Pagina Transportista", supplier, "version_publicada"))

	datos = (
		frappe.db.get_value(
			"Supplier",
			supplier,
			["custom_whatsapp_publico", "custom_verificacion_estado", "custom_modelo_operacion"],
			as_dict=True,
		)
		or frappe._dict()
	)
	plataforma = frappe.get_single("Landing Plataforma")  # menu, steps and the production domain (P3 caches)
	dominio = (plataforma.dominio_produccion or "").strip().lower().rstrip("/")
	indexable = bool(dominio) and _host_actual() == dominio and not vista_previa

	operacion = _operacion_publica(supplier, data["vehiculos"], vista["mostrar"], limites)
	whatsapp = (datos.custom_whatsapp_publico or "").strip()  # N: the private number is never read here
	wa_url = ""
	if whatsapp:
		texto = _("Hola, quiero cotizar un flete con {0}. Vengo desde su página pública ({1}).").format(nombre, slug)
		wa_url = whatsapp_url(whatsapp, texto)

	descripcion = _descripcion(vista, nombre)
	canonical = f"https://{dominio}{url_landing}" if dominio else get_url(url_landing)
	logo_abs = _absoluta(vista["logo"], dominio)
	hero_abs = _absoluta(vista["imagen_hero"], dominio)
	titulo = vista["titulo_hero"]

	context.no_cache = 1
	context.body_class = "lp-body"
	context.title = f"{nombre} · {titulo}" if titulo != nombre else f"{nombre} · ENFA Marketplace"
	context.metatags = {
		"title": context.title,
		"description": descripcion,
		"og:type": "website",
		"og:url": canonical,
		"og:site_name": "ENFA Marketplace",
	}
	if hero_abs or logo_abs:
		context.metatags["image"] = hero_abs or logo_abs
	if not indexable:
		context.metatags["robots"] = "noindex, nofollow"  # TEST and previews are never indexed (spec 10)

	context.slug = slug
	context.supplier = supplier
	context.nombre = nombre
	context.plan = plan
	context.plan_pro = plan.lower() in ("pro", "premium")
	context.limites = limites
	context.vista = vista
	context.c = vista["colores"]
	context.version = version
	context.vista_previa = bool(vista_previa)
	context.indexable = indexable
	context.verificado = (datos.custom_verificacion_estado or "") == "Verificado"  # N8: never features_por_plan
	context.modelo_operacion = datos.custom_modelo_operacion or sup.custom_modelo_operacion or ""
	context.menu = _menu()
	context.pasos = _pasos(plataforma)
	context.operacion = operacion
	context.whatsapp = whatsapp
	context.whatsapp_url = wa_url
	context.cotizar_url = f"/cotizar-flete?transportista={quote(slug)}"
	context.privacidad_url = privacidad_url()
	context.canonical_landing = canonical
	context.json_ld = _json_ld(nombre, canonical, descripcion, logo_abs, hero_abs, operacion["estados"], whatsapp)
	context.editar_url, context.editar_etiqueta = _enlace_edicion(slug, supplier, es_dueno, es_staff)
	context.secciones = {
		"como_funciona": bool(context.pasos),
		"unidades": bool(operacion["vehiculos"]),
		"cobertura": bool(operacion["cobertura"] or operacion["rutas"] or operacion["horario"]),
		"galeria": bool(vista["galeria"]),
		"clientes": bool(vista["clientes"] or vista["testimonios"]),
		"preguntas": bool(limites["faq"] and vista["preguntas"]),
	}
	return context


# --- access and redirects ----------------------------------------------------------------------------------------


def _redirigir(url, codigo=302):
	frappe.local.flags.redirect_location = url
	raise frappe.Redirect(codigo)


def _acceso(supplier, slug):
	"""(the signed-in user is this carrier, the signed-in user is staff). Ownership comes ONLY from the portal helper
	supplier_del_usuario(slug), the same gate as /operacion: the carrier linked to the user through Portal User /
	Contact. User.custom_transportista is editable by the user itself and is never trusted here (review F2). Staff is
	Operaciones or System Manager; Transportista Admin is a carrier role, not staff."""
	if frappe.session.user == "Guest":
		return False, False
	es_staff = bool(set(frappe.get_roles()) & ROLES_STAFF)
	try:
		es_dueno = supplier_del_usuario(slug) == supplier
	except (frappe.PermissionError, frappe.DoesNotExistError):
		frappe.local.message_log = []  # the helper's message is for its own callers; the landing just redirects
		es_dueno = False
	return es_dueno, es_staff


def _imagen_landing(url):
	"""Only files uploaded as public (/files/...) are rendered on the landing (spec 11.4, review F3): external
	http(s) URLs, /private/files and path tricks are omitted, so no <img> is emitted for them. A save-time check
	belongs to the P4 editor."""
	url = (url or "").strip()
	if not url.startswith(IMAGEN_PUBLICA_PREFIJO) or ".." in url or "\\" in url:
		return ""
	for caracter in url:
		if caracter.isspace() or ord(caracter) < 32:
			return ""
	return url


def _enlace_edicion(slug, supplier, es_dueno, es_staff):
	"""Only the owner or staff get an editing link (spec 5.1). The portal editor is P4; until it ships the owner
	goes to its operation page and staff to the Desk form."""
	if es_dueno:
		return f"/transportista/{quote(slug)}/operacion", _("Editar mi página")
	if es_staff:
		return f"/app/pagina-transportista/{quote(supplier)}", _("Abrir en Desk")
	return "", ""


def _host_actual():
	request = getattr(frappe.local, "request", None)
	host = (getattr(request, "host", "") or "") if request is not None else ""
	return host.split(":")[0].strip().lower()


# --- the page content: snapshot (public) or draft (preview) -------------------------------------------------------


def _vista_snapshot(snapshot, sup):
	"""Normalize a published snapshot (schema 1, written by the P1 patch and by P4's aprobar) for the template.
	Rows are filtered (consent, public images) and capped by the plan at render time, never deleted."""
	limites = PLAN_LIMITS.get(sup.custom_plan or PLAN_DEFAULT) or PLAN_LIMITS[PLAN_DEFAULT]
	mostrar = snapshot.get("mostrar") if isinstance(snapshot.get("mostrar"), dict) else {}
	return {
		"titulo_hero": _texto(snapshot.get("titulo_hero"), MAX_TITULO_HERO) or (sup.supplier_name or sup.name),
		"subtitulo_hero": _texto(snapshot.get("subtitulo_hero"), MAX_SUBTITULO_HERO),
		"imagen_hero": _imagen_landing(snapshot.get("imagen_hero")),  # N4 / F3: public uploads only
		"logo": _imagen_landing(snapshot.get("logo")) or _imagen_landing(sup.custom_logo),
		"quienes_somos": _texto(snapshot.get("quienes_somos"), MAX_QUIENES_SOMOS),
		"anos_experiencia": _anos(snapshot.get("anos_experiencia")),
		"colores": _resolver_colores(snapshot.get("colores"), sup),
		"mostrar": {k: bool(mostrar.get(k, True)) for k in MOSTRAR},
		"galeria": _filas(snapshot.get("galeria"), ("imagen", "descripcion"), imagen="imagen", requerido="imagen")[
			: limites["galeria"]
		],
		"clientes": _filas(
			snapshot.get("clientes"), ("nombre", "logo"), imagen="logo", requerido="nombre", consentimiento=True
		)[: limites["clientes"]],
		"testimonios": _filas(
			snapshot.get("testimonios"), ("autor", "empresa", "texto"), requerido="texto", consentimiento=True
		)[: limites["testimonios"]],
		"preguntas": _filas(snapshot.get("preguntas"), ("pregunta", "respuesta"), requerido="pregunta"),
	}


def _vista_borrador(supplier, sup):
	"""The draft (the editable fields) for ?vista_previa=1; same shape as the snapshot view."""
	if not frappe.db.exists("Pagina Transportista", supplier):
		return _vista_snapshot({}, sup)
	doc = frappe.get_doc("Pagina Transportista", supplier)
	borrador = {
		"titulo_hero": doc.titulo_hero,
		"subtitulo_hero": doc.subtitulo_hero,
		"imagen_hero": doc.imagen_hero,
		"logo": doc.logo,
		"quienes_somos": doc.quienes_somos,
		"anos_experiencia": doc.anos_experiencia,
		"colores": {
			"primario": doc.color_primario,
			"secundario": doc.color_secundario,
			"fondo": doc.color_fondo,
			"texto": doc.color_texto,
		},
		"mostrar": {
			"unidades": cint(doc.mostrar_unidades),
			"cobertura": cint(doc.mostrar_cobertura),
			"rutas": cint(doc.mostrar_rutas),
			"horario": cint(doc.mostrar_horario),
		},
		"galeria": [r.as_dict() for r in doc.galeria],
		"clientes": [r.as_dict() for r in doc.clientes],
		"testimonios": [r.as_dict() for r in doc.testimonios],
		"preguntas": [r.as_dict() for r in doc.preguntas],
	}
	return _vista_snapshot(borrador, sup)


def _resolver_colores(valores, sup):
	"""The page palette: the saved colors when they validate (contrast included), else the carrier's accent, else
	ENFA. Only resolver() output reaches the <style> block."""
	valores = valores if isinstance(valores, dict) else {}
	try:
		return colores.resolver({k: valores.get(k) for k in ("primario", "secundario", "fondo", "texto")})
	except ValueError:
		pass
	acento = sup.custom_color if COLOR_HEX.match(sup.custom_color or "") else COLOR_DEFAULT
	try:
		return colores.resolver({"primario": acento})
	except ValueError:
		return colores.resolver(None)


def _texto(valor, maximo):
	return valor.strip()[:maximo] if isinstance(valor, str) else ""


def _anos(valor):
	anos = cint(valor)
	return anos if 0 < anos <= 99 else 0


def _filas(filas, campos, imagen=None, requerido=None, consentimiento=False):
	salida = []
	for fila in filas or []:
		if not isinstance(fila, dict):
			continue
		if consentimiento and not cint(fila.get("consentimiento")):
			continue  # N10 for the carrier page: only rows the client agreed to show
		limpia = {campo: _texto(fila.get(campo), 2000) for campo in campos}
		if imagen:
			limpia[imagen] = _imagen_landing(limpia.get(imagen))
		if requerido and not limpia.get(requerido):
			continue
		salida.append(limpia)
	return salida


# --- live operation data (Supplier tables + Ruta Transportista), never prices ------------------------------------


def _operacion_publica(supplier, vehiculos, mostrar, limites):
	cobertura = []
	if mostrar["cobertura"]:
		cobertura = [
			{"estado": (c.estado or "").strip(), "ciudad": (c.ciudad or "").strip()}
			for c in frappe.get_all(
				"Cobertura Transportista",
				filters={"parent": supplier, "parenttype": "Supplier"},
				fields=["estado", "ciudad"],
				order_by="idx asc",
				parent_doctype="Supplier",
			)
			if (c.estado or c.ciudad)
		]
	rutas = []
	if mostrar["rutas"] and limites["rutas"]:  # N1: Gratis has no routes section whatever mostrar_rutas says
		for r in frappe.get_all(
			"Ruta Transportista",
			filters={"supplier": supplier},
			fields=["origen", "destino", "tipo_de_unidad", "dias_disponibles"],  # no tarifa_base, notas or plates
			order_by="creation asc",
		):
			if r.origen and r.destino:
				rutas.append(
					{
						"origen": r.origen,
						"destino": r.destino,
						"tipo_de_unidad": r.tipo_de_unidad or "",
						"dias": _dias(r.dias_disponibles),
					}
				)
	horario = []
	if mostrar["horario"]:
		horario = [
			{"dia": h.dia, "apertura": _hhmm(h.apertura), "cierre": _hhmm(h.cierre), "cerrado": cint(h.cerrado)}
			for h in frappe.get_all(
				"Horario Transportista",
				filters={"parent": supplier, "parenttype": "Supplier"},
				fields=["dia", "apertura", "cierre", "cerrado"],
				order_by="idx asc",
				parent_doctype="Supplier",
			)
			if h.dia
		]
		horario.sort(key=lambda h: ORDEN_DIAS.index(h["dia"]) if h["dia"] in ORDEN_DIAS else 99)
	estados = []
	for c in cobertura:
		if c["estado"] and c["estado"] not in estados:
			estados.append(c["estado"])
	return {
		"vehiculos": vehiculos if mostrar["unidades"] else [],
		"cobertura": cobertura,
		"rutas": rutas,
		"horario": horario,
		"estados": estados,
	}


def _dias(valor):
	codigos = [p.strip().upper() for p in (valor or "").split(",") if p.strip()]
	if codigos and all(c in DIAS_CODIGO for c in codigos):
		return " · ".join(DIAS_CODIGO[c] for c in codigos)
	return (valor or "").strip()


def _hhmm(valor):
	return get_time(valor).strftime("%H:%M") if valor else ""


# --- platform pieces: menu and steps ------------------------------------------------------------------------------


def _menu():
	filas = []
	for f in consultas.contexto_menu("Transportista"):
		etiqueta = (f.get("etiqueta") or "").strip()
		destino = (f.get("destino") or "").strip()
		if etiqueta and _destino_seguro(destino):
			filas.append({"etiqueta": etiqueta, "destino": destino, "externo": destino.startswith("https://")})
	return filas


def _destino_seguro(destino):
	"""Anchors, site paths and https links only: nothing else may become an href."""
	return destino.startswith("#") or (destino.startswith("/") and not destino.startswith("//")) or destino.startswith(
		"https://"
	)


def _pasos(plataforma):
	return [
		{
			"titulo": (p.titulo or "").strip(),
			"texto": (p.texto or "").strip(),
			"icono": p.icono if p.icono in ICONOS_PASO else "check",
		}
		for p in (plataforma.pasos or [])
		if (p.titulo or "").strip()
	]


# --- SEO (spec 10) ------------------------------------------------------------------------------------------------


def _descripcion(vista, nombre):
	texto = vista["subtitulo_hero"] or ESPACIOS.sub(" ", vista["quienes_somos"]).strip()
	if not texto:
		texto = _("Cotiza tu flete con {0}.").format(nombre)
	return texto[:META_DESCRIPCION_MAX]


def _absoluta(url, dominio):
	url = (url or "").strip()
	if not url:
		return ""
	if url.startswith(("https://", "http://")):
		return url
	return f"https://{dominio}{url}" if dominio else get_url(url)


def _json_ld(nombre, canonical, descripcion, logo, imagen, estados, whatsapp):
	"""schema.org LocalBusiness; serialized so that no user text can close the <script> (spec 11)."""
	datos = {
		"@context": "https://schema.org",
		"@type": "LocalBusiness",
		"name": nombre,
		"url": canonical,
		"description": descripcion,
	}
	if logo:
		datos["logo"] = logo
	if imagen:
		datos["image"] = imagen
	if estados:
		datos["areaServed"] = [{"@type": "State", "name": e} for e in estados]
	if whatsapp:
		datos["telephone"] = whatsapp  # only the public number ever reaches the page
	return json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
