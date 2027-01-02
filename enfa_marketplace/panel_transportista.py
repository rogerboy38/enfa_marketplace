# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace (Option B), Phase 2A shell (instructions-26123005 / 26123006; decisions Phase 1 v2).

Who a carrier is, for the workspace and for the portal menu: a signed-in user with a Portal User row on a Supplier
(`portal.get_party("Supplier")`). No role is added and no permission changes: the page `/transportista/<slug>/admin`
resolves its Supplier through `api.portal.supplier_del_usuario` (Guest → 302 to login, another carrier's slug → 403,
System Manager: any slug), and the menu pruning below only removes rows from what Frappe already computed.

Stock portal menu: `podar_menu_portal` is the `update_website_context` hook (hooks.py). Frappe fills `sidebar_items`
in `TemplatePage.post_process_context` and only then runs the hook, so on every website page a carrier loses the
stock ERPNext Supplier rows (Request for Quotations, Supplier Quotation, Purchase Orders, Purchase Invoices on a
stock site), keeps ENFA's own Supplier rows (the routes this app registers in `standard_portal_menu_items`), and
customers and staff see the menu unchanged. The workspace page itself never sets `show_sidebar`, so the stock sidebar
never renders there.

Header data: the logo is `Supplier.custom_logo` (the approved copy the page editor writes on approval), then
`Pagina Transportista.logo`, then no image and the Supplier name; every URL passes `api.public._imagen_publica`, so a
private file never renders as a broken image. The user block reads `User.full_name` and `User.user_image`.

Phase 2A shipped the shell only. Phase 2B-2 (instructions-26123102) wires the Fletes sections to the live lists and the
Kanban (fletes.py) and adds the flete detail page /transportista/<slug>/flete/<viaje>; Phase 2C (instructions-27010101)
makes Cotizaciones Abiertas live (cotizaciones.py: the carrier's own open quotes with their channel and the "Cotizar"
action); Phase 2D (instructions-27010104) makes Inicio a live dashboard (inicio.py: the day's summary, profitability
only with captured costs, the PETROIntelligence fuel link, its iframe behind a flag); Phase 2E (instructions-27010108) makes Gastos live
(panel_gastos.py: the page /transportista/<slug>/gastos and the block on /admin), so no placeholder is left. The menu keeps the owner's
labels; for a user with several carriers, or for staff viewing a carrier, the Viajes Abiertos and Cotizar Viaje links
carry ?slug= so the stock page and the bid form know which carrier acts."""

import re

import frappe
from frappe import _
from frappe.utils import cstr

from enfa_marketplace.api.public import _imagen_publica
from enfa_marketplace.portal import multi_permitido, partes_del_usuario

ROL_STAFF = "System Manager"  # the override of api.portal.supplier_del_usuario (ROL_ADMIN there)
ROL_SUPPLIER = "Supplier"  # the role of the stock Supplier rows in Portal Settings


def es_transportista(user=None):
	"""True for a signed-in user with a Portal User row on a Supplier (the carrier identity of the portal)."""
	return bool(partes_del_usuario(ROL_SUPPLIER, user))


def rutas_propias():
	"""Routes of the portal menu rows this app registers (Viajes Abiertos, Cotizar Viaje, …): never pruned."""
	return {d.get("route") for d in frappe.get_hooks("standard_portal_menu_items", app_name="enfa_marketplace")}


def podar(items, user=None):
	"""The portal menu rows a user may see: a carrier loses every Supplier-role row that is not ENFA's own; anyone
	else keeps the list as it came. Rows are the dicts Frappe builds in get_portal_sidebar_items."""
	if not items or not es_transportista(user):
		return items
	propias = rutas_propias()
	return [d for d in items if (d.get("role") or "") != ROL_SUPPLIER or d.get("route") in propias]


def enlaces_panel(user=None):
	"""Portal menu rows that lead to the carrier's workspace(s): one per Supplier of the user that has a slug and that
	the user may act for (its only carrier, or a carrier the L3 rule allows). Carry-over of Comet's PR #20 review:
	carriers land on /me after login and need a link to /admin."""
	partes = partes_del_usuario(ROL_SUPPLIER, user)
	filas = []
	for supplier in partes:
		if len(partes) > 1 and not multi_permitido(supplier, user):
			continue
		slug, nombre = frappe.db.get_value("Supplier", supplier, ["custom_slug", "supplier_name"]) or (None, None)
		if not slug:
			continue
		titulo = _("Mi panel") if len(partes) == 1 else _("Panel · {0}").format(nombre or supplier)
		filas.append({"title": titulo, "route": f"/transportista/{slug}/admin", "role": ROL_SUPPLIER, "enabled": 1})
	return filas


def podar_menu_portal(context):
	"""update_website_context hook (hooks.py): for a carrier, prune the stock Supplier rows and put the workspace
	link(s) first, in place and returned; everyone else keeps the list as Frappe built it."""
	items = context.get("sidebar_items")
	if not items or not es_transportista():
		return None
	nuevo = enlaces_panel() + podar(list(items))
	context["sidebar_items"] = nuevo
	return {"sidebar_items": nuevo}


def logo_transportista(supplier):
	"""Public URL of the carrier's logo: Supplier.custom_logo, else Pagina Transportista.logo, else None."""
	logo = _imagen_publica(frappe.db.get_value("Supplier", supplier, "custom_logo"))
	if not logo and frappe.db.exists("Pagina Transportista", supplier):
		logo = _imagen_publica(frappe.db.get_value("Pagina Transportista", supplier, "logo"))
	return logo


def iniciales(nombre):
	"""Two initials for the avatar fallback: the first letters of the first two words; an e-mail-shaped name is split
	on its dots and separators too (zz.op.t1@… → ZO)."""
	partes = [p for p in re.split(r"[\s@._\-]+", cstr(nombre)) if p]
	return "".join(p[0] for p in partes[:2]).upper() or "?"


def usuario_actual():
	"""Name, public avatar URL and initials of the signed-in user (User.full_name, User.user_image)."""
	datos = frappe.db.get_value("User", frappe.session.user, ["full_name", "user_image"], as_dict=True) or frappe._dict()
	nombre = cstr(datos.get("full_name")).strip() or frappe.session.user
	return {"nombre": nombre, "imagen": _imagen_publica(datos.get("user_image")), "iniciales": iniciales(nombre)}


def menu(slug, con_slug=False, pagina="admin"):
	"""The shell menu, labels fixed by the owner (Phase 1 v2); icons are placeholders until the owner approves them.
	Monitoreo and Vehículos stay hidden; Solicitar Viaje and Mis Viajes are customer features and never appear;
	Viajes Abiertos and Cotizar Viaje live under Fletes; "Mi operación" keeps the vehicles and settings reachable.
	`con_slug` (a user with several carriers, or staff): Viajes Abiertos carries ?slug= (instructions-26123102) and so
	does Cotizar Viaje (2C: the bid form's folder script reads it and returns to /viajes-abiertos?slug= after the bid).
	`pagina` names the page that renders the menu (2E): on /admin the blocks are anchors of the same page and Inicio is
	the active entry; on the Gastos page the anchors point back at /admin and Gastos is the active entry."""
	viajes_abiertos = f"/viajes-abiertos?slug={slug}" if con_slug else "/viajes-abiertos"
	cotizar_viaje = f"/cotizar-viaje/new?slug={slug}" if con_slug else "/cotizar-viaje"
	ancla = "" if pagina == "admin" else f"/transportista/{slug}/admin"
	return [
		{"id": "inicio", "label": _("Inicio"), "href": f"{ancla}#inicio", "icono": "casa", "activo": pagina == "admin"},
		{"id": "cotizaciones", "label": _("Cotizaciones Abiertas"), "href": f"{ancla}#cotizaciones", "icono": "cotizaciones"},
		{
			"id": "fletes",
			"label": _("Fletes"),
			"icono": "fletes",
			"hijos": [
				{"id": "fletes-espera", "label": _("En espera"), "href": f"{ancla}#fletes-espera"},
				{"id": "fletes-curso", "label": _("En curso"), "href": f"{ancla}#fletes-curso"},
				{"id": "fletes-terminado", "label": _("Terminado"), "href": f"{ancla}#fletes-terminado"},
				{"id": "viajes-abiertos", "label": _("Viajes Abiertos"), "href": viajes_abiertos},
				{"id": "cotizar-viaje", "label": _("Cotizar Viaje"), "href": cotizar_viaje},
			],
		},
		{"id": "gastos", "label": _("Gastos"), "href": f"/transportista/{slug}/gastos", "icono": "gastos", "activo": pagina == "gastos"},
		{"id": "cuenta", "label": _("Mi cuenta"), "href": "/me", "icono": "cuenta"},
		{"id": "operacion", "label": _("Mi operación"), "href": f"/transportista/{slug}/operacion", "icono": "operacion"},
	]


def secciones():
	"""Placeholder sections of the shell: none since Phase 2E (Cotizaciones Abiertas live since 2C, Inicio since 2D, Gastos
	since 2E: seccion_gastos and panel_gastos.py). Kept for the template context."""
	return []


def seccion_gastos():
	"""The Gastos block of /admin and the texts of the Gastos page (Phase 2E): titles, lead texts, the block's count lines
	and the empty states; the figures come from panel_gastos."""
	return {
		"id": "gastos",
		"titulo": _("Gastos"),
		"texto": _("Costos fijos del transportista y gastos por viaje; la rentabilidad se calcula solo cuando hay gastos."),
		"abrir": _("Abrir Gastos"),
		"bloque": {
			"fijos": _("Costos fijos: {0} de {1} conceptos capturados · {2} al mes."),
			"sin_fijos": _("Costos fijos: sin capturar."),
			"viajes": _("Viajes: {0} con gastos capturados · {1} sin capturar."),
			"sin_viajes": _("Viajes: sin viajes adjudicados todavía."),
		},
		"fijos": {
			"titulo": _("Costos fijos mensuales"),
			"texto": _("Lo que pagas al mes aunque no haya viajes: seguro, pagos, permisos, depreciación, salario e IMSS base, otros. Es opcional; los importes empiezan vacíos y nunca se rellenan solos. Salario e IMSS base se guardan aparte y solo ENFA los lee en el escritorio."),
			"nota": _("Un importe vacío no cuenta. Estos costos se prorratean por viaje: por días con la fecha de entrega; si no hay, por km con la nota «estimado por km; faltan fechas»."),
			"guardar": _("Guardar costos fijos"),
			"agregar": _("Agregar fila"),
			"sin_guardar": _("Costos sin guardar."),
			"total": _("Total mensual"),
		},
		"viajes": {
			"titulo": _("Gastos por viaje"),
			"texto": _("Tus viajes adjudicados y si ya tienen gastos capturados. Los gastos de cada viaje (llantas, mantenimiento, refacciones, combustible, casetas, viáticos, comidas, otro) se capturan en el detalle del flete; un viaje cerrado o cancelado ya no admite cambios."),
			"vacio": _("Aún no tienes viajes adjudicados."),
			"capturar": _("Capturar gastos"),
			"ver": _("Ver gastos"),
			"sin_capturar": _("Sin capturar"),
		},
		"rentabilidad": {
			"titulo": _("Rentabilidad"),
			"texto": _("Ingreso por viaje menos los gastos del viaje y la parte proporcional de tus costos fijos; solo en los viajes con gastos capturados, nunca estimada con datos de la plataforma. La ves en Inicio y en el detalle de cada flete."),
			"ver": _("Ver en Inicio"),
		},
	}


def seccion_inicio():
	"""The Inicio dashboard block (Phase 2D): title, lead text and, per sub-block, its title, lead text and empty state;
	the figures come from inicio.resumen."""
	return {
		"id": "inicio",
		"titulo": _("Inicio"),
		"texto": _("Resumen del día: cotizaciones abiertas, fletes de hoy, en curso ahora, terminados recientes y rentabilidad cuando haya gastos capturados."),
		"bloques": {
			"cotizaciones": {"titulo": _("Cotizaciones abiertas"), "vacio": _("No tienes cotizaciones abiertas.")},
			"hoy": {"titulo": _("Fletes de hoy"), "texto": _("Viajes en espera con carga programada para hoy (la fecha y hora de carga que capturaste; si no hay, la fecha del viaje)."), "vacio": _("Hoy no tienes cargas programadas.")},
			"curso": {"titulo": _("En curso ahora"), "texto": _("Viajes en camino, con su estado operativo."), "vacio": _("No tienes viajes en curso.")},
			"terminados": {"titulo": _("Terminados recientes"), "texto": _("Viajes entregados o cerrados en los últimos {0} días; las incidencias van marcadas."), "vacio": _("Sin viajes terminados en los últimos {0} días.")},
			"rentabilidad": {
				"titulo": _("Rentabilidad"),
				"texto": _("Ingreso por viaje menos los gastos del viaje y la parte proporcional de tus costos fijos, solo en los viajes con gastos capturados."),
				"vacio": _("Sin gastos capturados: la rentabilidad aparece cuando capturas los gastos de un viaje en el detalle del flete. Nunca se estima con datos de la plataforma."),
				# review note a of PR #24: a captured trip without dates or km has no figure, and the block says why
				"sin_prorrateo": _("{0} viaje(s) con gastos sin fechas ni km: los costos fijos no se pueden prorratear y no hay rentabilidad. Aparece con la fecha de entrega, que se registra al marcar el viaje como Entregado."),
				"sin_fijos": _("sin fijos"),
			},
			# the link always; the iframe text only while inicio.PETRO_IFRAME_HABILITADO is on (PR #24 review: the provider
			# answers 403 to framed price requests until it authorises our domains)
			"combustible": {
				"titulo": _("Combustible · promedio nacional"),
				"texto": _("Precios promedio nacionales de gasolina regular, premium y diésel publicados por PETROIntelligence (fuente externa; se abre en una pestaña nueva)."),
				"texto_embebido": _("Precios promedio nacionales de gasolina regular, premium y diésel publicados por PETROIntelligence (fuente externa; se muestra tal cual)."),
				"abrir": _("Abrir en PETROIntelligence"),
			},
		},
	}


def seccion_cotizaciones():
	"""The Cotizaciones Abiertas block (Phase 2C): title, lead text, empty-state text and the note on what happens when the
	customer accepts; the rows come from cotizaciones.resumen."""
	return {
		"id": "cotizaciones",
		"titulo": _("Cotizaciones Abiertas"),
		"texto": _("Las cotizaciones vigentes que llegaron por tu cotizador (Plugin) y tu página pública (Portal), con su canal: las recibidas y las que ya tienen ofertas. Cotiza las que tienen viaje publicado; el cliente decide."),
		"vacio": _("No tienes cotizaciones abiertas."),
		"nota": _("Cuando el cliente acepta tu cotización, el viaje pasa a Fletes · En espera."),
	}


def secciones_fletes():
	"""The three Fletes blocks (Phase 2B-2), one per bucket of fletes.py, with their empty-state text."""
	return [
		{"id": "fletes-espera", "bucket": "espera", "titulo": _("Fletes · En espera"), "texto": _("Viajes adjudicados que todavía no salen; el conductor se asigna en el detalle de cada flete."), "vacio": _("No tienes viajes en espera.")},
		{"id": "fletes-curso", "bucket": "curso", "titulo": _("Fletes · En curso"), "texto": _("Viajes en camino, con su estado operativo."), "vacio": _("No tienes viajes en curso.")},
		{"id": "fletes-terminado", "bucket": "terminado", "titulo": _("Fletes · Terminado"), "texto": _("Viajes entregados, con su cierre (evidencias e incidencias) pendiente o hecho."), "vacio": _("Aún no tienes viajes terminados.")},
	]
