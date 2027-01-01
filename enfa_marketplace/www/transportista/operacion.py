from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint

from enfa_marketplace.api import conductores as api_conductores
from enfa_marketplace.api import landing as api_landing
from enfa_marketplace import verificacion
from enfa_marketplace.api.portal import COLUMNAS, DIAS, EJEMPLOS, get_operacion_transportista, supplier_del_usuario
from enfa_marketplace.api.public import estado_widget, features_por_plan, url_publica
from enfa_marketplace.api.transportista import viajes_adjudicados
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import (
	MAX_QUIENES_SOMOS,
	MAX_SUBTITULO_HERO,
	MAX_TITULO_HERO,
	PLAN_DEFAULT,
	PLAN_LIMITS,
)
from enfa_marketplace.landing import colores

no_cache = 1

# "Funciones de su plan" (Landing P4, spec 8): the list Q2 removed from the public page lives in the editor
ETIQUETAS_FUNCIONES = (
	("pagina_publica", "Página pública"),
	("ver_viajes_abiertos", "Ver viajes abiertos"),
	("cotizar_viaje", "Cotizar viajes"),
	("avisos_whatsapp", "Avisos por WhatsApp"),
	("historial_basico", "Historial básico"),
	("multiples_vehiculos", "Múltiples vehículos"),
	("carta_porte", "Carta Porte"),
	# "insignia_verificada" is not listed: verification is available on every plan (spec 3.5 / D9, review F6)
	("estadisticas", "Estadísticas"),
	("widget_embebible", "Cotizador embebible"),
	("marca_blanca", "Marca blanca"),
	("historial_completo", "Historial completo"),
	("soporte_prioritario", "Soporte prioritario"),
	("api_acceso", "Acceso API"),
	("reportes_avanzados", "Reportes avanzados"),
)
# child-table Data lengths (the DocType JSONs), shown as counters in the editor
MAXIMOS_FILAS = {"descripcion": 120, "nombre": 80, "autor": 60, "empresa": 80, "texto": 400, "pregunta": 140, "respuesta": 600}
CAMPOS_MOSTRAR = ("mostrar_unidades", "mostrar_cobertura", "mostrar_rutas", "mostrar_horario")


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
	context.pagina = contexto_pagina(supplier, slug)  # "Mi página", the Landing P4 editor (spec 8)
	context.conductores = api_conductores.resumen(supplier)  # "Conductores", P7 (spec 16): own drivers, alerts, categories
	context.verificacion = verificacion.resumen(supplier)  # "Verificación", Landing P4b (spec 3.8): no private URL in it
	return context


def contexto_pagina(supplier, slug):
	"""Everything the "Mi página" editor needs: state block (api.landing.resumen_pagina), the draft fields with the
	child rows (each with its name so a save keeps existing rows: OD-2), the plan with its limits, the field maxima,
	the default palette for the contrast helper and the plan features list."""
	plan = frappe.db.get_value("Supplier", supplier, "custom_plan") or PLAN_DEFAULT
	limites = PLAN_LIMITS.get(plan) or PLAN_LIMITS[PLAN_DEFAULT]
	resumen = api_landing.resumen_pagina(supplier)
	borrador = {
		"titulo_hero": "",
		"subtitulo_hero": "",
		"imagen_hero": "",
		"logo": "",
		"quienes_somos": "",
		"anos_experiencia": 0,
		"color_primario": "",
		"color_secundario": "",
		"color_fondo": "",
		"color_texto": "",
		"mostrar_unidades": 1,
		"mostrar_cobertura": 1,
		"mostrar_rutas": 1,
		"mostrar_horario": 1,
		"galeria": [],
		"clientes": [],
		"testimonios": [],
		"preguntas": [],
	}
	if resumen["existe"]:
		doc = frappe.get_doc("Pagina Transportista", supplier)
		for campo in ("titulo_hero", "subtitulo_hero", "imagen_hero", "logo", "quienes_somos", "color_primario", "color_secundario", "color_fondo", "color_texto"):
			borrador[campo] = doc.get(campo) or ""
		borrador["anos_experiencia"] = cint(doc.anos_experiencia)
		for campo in CAMPOS_MOSTRAR:
			borrador[campo] = cint(doc.get(campo))
		borrador["galeria"] = [{"name": f.name, "imagen": f.imagen or "", "descripcion": f.descripcion or ""} for f in doc.galeria]
		borrador["clientes"] = [
			{"name": f.name, "nombre": f.nombre or "", "logo": f.logo or "", "consentimiento": cint(f.consentimiento)} for f in doc.clientes
		]
		borrador["testimonios"] = [
			{"name": f.name, "autor": f.autor or "", "empresa": f.empresa or "", "texto": f.texto or "", "consentimiento": cint(f.consentimiento)}
			for f in doc.testimonios
		]
		borrador["preguntas"] = [{"name": f.name, "pregunta": f.pregunta or "", "respuesta": f.respuesta or ""} for f in doc.preguntas]
	features = features_por_plan(plan)
	return {
		"slug": slug,
		"existe": resumen["existe"],
		"estado": resumen["estado"],
		"motivo_rechazo": resumen["motivo_rechazo"],
		"version_publicada": resumen["version_publicada"],
		"publicado_en": resumen["publicado_en"],
		"enviado_en": resumen["enviado_en"],
		"borrador": borrador,
		"plan": plan,
		"limites": limites,
		"maximos": {
			"titulo_hero": MAX_TITULO_HERO,
			"subtitulo_hero": MAX_SUBTITULO_HERO,
			"quienes_somos": MAX_QUIENES_SOMOS,
			**MAXIMOS_FILAS,
		},
		"colores_default": dict(colores.ENFA),
		"min_contraste": colores.MIN_CONTRASTE,
		"funciones": [{"clave": clave, "etiqueta": etiqueta, "incluida": bool(features.get(clave))} for clave, etiqueta in ETIQUETAS_FUNCIONES],
		"preview_url": f"/transportista/{quote(slug)}/landing?vista_previa=1",
		"max_imagen_mb": api_landing.MAX_IMAGEN_BYTES // (1024 * 1024),
		"max_archivos": api_landing.MAX_ARCHIVOS_PAGINA,
		"archivos": api_landing.contar_archivos(supplier) if resumen["existe"] else 0,
	}
