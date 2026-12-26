# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""/inicio: the platform home (Landing P5, spec 5.2, 5.4, 5.5, 10, 11; instructions-26122607). Website Settings.home_page
= "inicio" makes it "/" (OD-1 (a), set by patches.v1_5.plataforma_inicio at deploy). All data comes from
landing.inicio; the template reuses the carrier landing's header, steps, lead form (without slug: a platform
submission) and floating WhatsApp button, and the same CSS / JS bundles."""

import frappe
from frappe.utils import cstr

from enfa_marketplace.landing import inicio
from enfa_marketplace.www.transportista.landing import _pasos

no_cache = 1


def get_context(context):
	plataforma = frappe.get_single("Landing Plataforma")
	datos_hero = inicio.hero(plataforma)
	pie = inicio.pie(plataforma)
	logo = inicio.logo_plataforma()
	seo = inicio.seo(plataforma, datos_hero, pie, logo)

	context.no_cache = 1
	context.body_class = "lp-body"
	context.title = seo["titulo"]
	context.metatags = {
		"title": seo["titulo"],
		"description": seo["descripcion"],
		"og:type": "website",
		"og:url": seo["canonical"],
		"og:site_name": inicio.NOMBRE_PLATAFORMA,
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
	context.vista = {"logo": logo}
	context.nombre = inicio.NOMBRE_PLATAFORMA
	context.menu = pie["menu"]
	context.cotizar_url = inicio.RUTA_COTIZAR
	context.hero = datos_hero
	context.slug = ""  # the lead form posts without a slug: a platform submission (registrar_contacto._slug → None)
	context.privacidad_url = pie["privacidad_url"]
	context.pasos = _pasos(plataforma)
	context.servicios = inicio.servicios(plataforma)
	context.confianza = inicio.confianza(plataforma)
	context.cifras = inicio.cifras_visibles(plataforma)
	context.destacados = inicio.destacados(plataforma)
	context.quienes_somos = cstr(plataforma.quienes_somos).strip()[:1500]
	context.clientes = inicio.clientes(plataforma)
	context.menciones = inicio.menciones(plataforma)
	context.pie = pie
	context.whatsapp_url = pie["whatsapp_url"]  # floating button include (landing_whatsapp.html) when set
	context.version = 0
	context.secciones = {
		"como_funciona": bool(context.pasos),
		"servicios": bool(context.servicios),
		"confianza": context.confianza is not None,
		"cifras": bool(context.cifras),
		"transportistas": bool(context.destacados),
		"quienes_somos": bool(context.quienes_somos),
		"clientes": bool(context.clientes["logos"] or context.clientes["caso"]),
		"medios": bool(context.menciones),
	}
	return context
