# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/inicio: the platform home (Landing P5, spec 5.2, 5.4, 5.5, 10, 11; instructions-26122607, review fixes
instructions-26122608). Website Settings.home_page = "inicio" makes it "/" for guests (OD-1 (a), set by
patches.v1_5.plataforma_inicio at deploy); signed-in users land on "me" through landing.inicio.home_page_usuario (hook
get_website_user_home_page), which Frappe maps to the desk or the portal. All data comes from landing.inicio; the
template reuses the carrier landing's header (brand from Website Settings), steps, lead form (without slug: a platform
submission) and floating WhatsApp button, and the same CSS / JS bundles."""

import frappe
from frappe.utils import cstr

from enfa_marketplace.landing import inicio
from enfa_marketplace.www.transportista.landing import _pasos

no_cache = 1


def get_context(context):
	plataforma = frappe.get_single("Landing Plataforma")
	datos_hero = inicio.hero(plataforma)
	marca = inicio.marca()  # F4: Website Settings app_name / app_logo
	pasos = _pasos(plataforma)
	servicios = inicio.servicios(plataforma)
	confianza = inicio.confianza(plataforma)
	cifras = inicio.cifras_visibles(plataforma)
	destacados = inicio.destacados(plataforma)
	quienes_somos = cstr(plataforma.quienes_somos).strip()[:1500]
	clientes = inicio.clientes(plataforma)
	menciones = inicio.menciones(plataforma)
	secciones = {
		"como_funciona": bool(pasos),
		"servicios": bool(servicios),
		"confianza": confianza is not None,
		"cifras": bool(cifras),
		"transportistas": bool(destacados),
		"quienes_somos": bool(quienes_somos),
		"clientes": bool(clientes["logos"] or clientes["caso"]),
		"medios": bool(menciones),
	}
	# the ids rendered on this page (F5: menu anchors to absent sections are dropped)
	presentes = {clave.replace("_", "-") for clave, visible in secciones.items() if visible}
	pie = inicio.pie(plataforma, presentes)
	seo = inicio.seo(plataforma, datos_hero, pie, marca["logo"], marca["nombre"])

	context.no_cache = 1
	context.body_class = "lp-body"
	context.title = seo["titulo"]
	context.metatags = {
		"title": seo["titulo"],
		"description": seo["descripcion"],
		"og:type": "website",
		"og:url": seo["canonical"],
		"og:site_name": marca["nombre"],
	}
	if seo["imagen"]:
		context.metatags["image"] = seo["imagen"]
	if not seo["indexable"]:
		context.metatags["robots"] = "noindex, nofollow"  # TEST and any other host are never indexed (spec 10)

	context.c = inicio.paleta(plataforma)
	context.canonical_landing = seo["canonical"]
	context.json_ld = seo["json_ld"]
	context.indexable = seo["indexable"]
	# header include contract (templates/includes/landing_header.html): vista.logo, nombre, menu, cotizar_url
	context.vista = {"logo": marca["logo"]}
	context.nombre = marca["nombre"]
	context.menu = pie["menu"]
	context.cotizar_url = inicio.RUTA_COTIZAR
	context.hero = datos_hero
	context.slug = ""  # the lead form posts without a slug: a platform submission (registrar_contacto._slug → None)
	context.privacidad_url = pie["privacidad_url"]
	context.pasos = pasos
	context.servicios = servicios
	context.confianza = confianza
	context.cifras = cifras
	context.destacados = destacados
	context.quienes_somos = quienes_somos
	context.clientes = clientes
	context.menciones = menciones
	context.pie = pie
	context.whatsapp_url = pie["whatsapp_url"]  # floating button include (landing_whatsapp.html) when set
	context.version = 0
	context.secciones = secciones
	return context
