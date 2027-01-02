# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Cotizaciones Abiertas of the carrier admin workspace, Phase 2C (instructions-27010101). UI phase: no new DocType or
field; the rows are Cotizacion Flete documents the platform already keeps.

Two channels, one structure:
- Source A (live): the carrier's own quote requests, the submitted Cotizacion Flete rows with
  `custom_transportista_slug` = the carrier's slug and `estado` Enviada (received, or published to carriers and waiting
  for the first bid) or Cotizada (published and already bid). Newest first, MAX_COTIZACIONES at most.
- Source B (structural): the WhatsApp channel, the same rows when their channel is WhatsApp. It is gated twice: by
  the plan key `whatsapp_cotizaciones` of api.public.features_por_plan (false on Gratis, true on Pro / Premium) and by
  the feature flag WHATSAPP_VISIBLE below, off for every plan until the Kapso side and `registrar_lead_folio` (16.7)
  are resolved. A Free carrier never sees a WhatsApp row; nobody does while the flag is off.

Channel of a quote or trip (the owner's derivation rule): the stamped `custom_origen_publico` of the quote (the public
form and the widget stamp Widget / Portal; the WhatsApp bot stamps WhatsApp since 2C); without a stamp, a carrier slug
on the row means Widget, else Portal. A trip takes the channel of its quote, else its own `transportista_slug` → Widget,
else Portal. Labels: Widget → "Plugin", Portal → "Portal", WhatsApp → "WhatsApp".

Row action "Cotizar": on a quote whose trip is open for bids (Viaje Abierto, deadline not passed) the carrier places
its bid, a Cotizacion Transportista (Enviada), or updates its own open bid on that trip, as the WhatsApp channel does.
Nothing here ever accepts: the customer accepts a bid (portal.aceptar_cotizacion), the trip becomes Asignado /
Adjudicado and appears in Fletes · En espera (2B), and the quote leaves this list (estado Aceptada).

Money: never precio_sugerido, costo_* or precio_cliente (the customer's prices) and never the customer's identity; the
carrier's own bid shows only "Ingreso por viaje" (tarifa − comision_estimada) while Configuracion Plataforma
.mostrar_comision_transportista is off, and tarifa + comision + ingreso when on (Option A, instructions-26123103).

Phase 2D carries (instructions-27010104): a quote whose trip is Cancelado is out of the list and the count (the trip's
cancellation never moves the quote's estado, so such rows used to stay with no action); the hidden WhatsApp rows are
filtered in the query, before the row limit (once the bot stamps carrier slugs they could push real rows out of the 200);
the count is a query (`contar`), never the length of the capped list."""

import frappe
from frappe import _
from frappe.query_builder import Criterion, Order
from frappe.query_builder.functions import Coalesce, Count
from frappe.utils import cstr, flt, formatdate, get_datetime

from enfa_marketplace import comisiones
from enfa_marketplace.api.public import features_por_plan
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos
from enfa_marketplace.portal import cotizaciones_cerradas

ESTADOS_ABIERTOS = ("Enviada", "Cotizada")
STATUS_VIAJE_ABIERTO = "Abierto"
STATUS_OFERTA_ABIERTA = "Enviada"
STATUS_VIAJE_CANCELADO = "Cancelado"  # 2D carry: a cancelled trip's quote stays Enviada / Cotizada but is out of the list and the count
CANAL_WIDGET, CANAL_WHATSAPP, CANAL_PORTAL = "Widget", "WhatsApp", "Portal"
CANALES = (CANAL_WIDGET, CANAL_WHATSAPP, CANAL_PORTAL)  # Cotizacion Flete.custom_origen_publico options
ETIQUETAS_CANAL = {CANAL_WIDGET: "Plugin", CANAL_WHATSAPP: "WhatsApp", CANAL_PORTAL: "Portal"}
ETIQUETAS_ESTADO = {"Enviada": "Recibida", "Cotizada": "Con ofertas"}
CLAVE_WHATSAPP = "whatsapp_cotizaciones"  # the Pro key (api.public.FEATURES_GRATIS / FEATURES_PRO)
# feature flag (code, not data): the WhatsApp channel stays hidden for every plan until Kapso / registrar_lead_folio is resolved
WHATSAPP_VISIBLE = False
ACCION_COTIZAR, ACCION_COTIZADO = "cotizar", "cotizado"
MAX_COTIZACIONES = 200  # rows per carrier (newest first); the limit is reported in the payload
MAX_CARGA = 120
CAMPOS = (
	"name", "custom_folio_publico", "custom_origen_publico", "custom_transportista_slug", "estado", "viaje", "origen",
	"destino", "fecha_viaje", "tipo_de_unidad", "carga", "distancia_km", "vigencia_hasta", "creation",
)  # never precio_sugerido, costo_*, cliente or the cost profile: the carrier sees the request, not the customer's price


# --- channel --------------------------------------------------------------------------------------------------------------


def canal(origen_publico, transportista_slug=None):
	"""The channel of a quote (the owner's derivation rule): the stamped origin; without one, a carrier slug means the
	carrier's own cotizador or page (Widget), else the platform's portal (Portal)."""
	if origen_publico in CANALES:
		return origen_publico
	return CANAL_WIDGET if cstr(transportista_slug).strip() else CANAL_PORTAL


def canal_de_viaje(viaje):
	"""The channel of a trip: its quote's stamped origin, else its own carrier slug → Widget, else Portal."""
	datos = frappe.db.get_value("Viaje", viaje, ["cotizacion_flete", "transportista_slug"], as_dict=True) if isinstance(viaje, str) else viaje
	if not datos:
		return None
	origen = frappe.db.get_value("Cotizacion Flete", datos.get("cotizacion_flete"), "custom_origen_publico") if datos.get("cotizacion_flete") else None
	return canal(origen, datos.get("transportista_slug"))


def etiqueta_canal(c):
	return _(ETIQUETAS_CANAL.get(c, c or ""))


def plan_de(supplier):
	return frappe.db.get_value("Supplier", supplier, "custom_plan") or "Gratis"


def whatsapp_habilitado(plan):
	"""Source B visible for a plan: the feature flag on and the plan's key whatsapp_cotizaciones (Pro, Premium)."""
	return bool(WHATSAPP_VISIBLE and features_por_plan(plan).get(CLAVE_WHATSAPP))


def canales_visibles(plan):
	"""The channel tags a carrier can meet in its list: Plugin and Portal always; WhatsApp only when enabled for the plan."""
	return [c for c in (CANAL_WIDGET, CANAL_PORTAL, CANAL_WHATSAPP) if c != CANAL_WHATSAPP or whatsapp_habilitado(plan)]


# --- rows -----------------------------------------------------------------------------------------------------------------


def _viajes(nombres):
	if not nombres:
		return {}
	return {
		v.name: v
		for v in frappe.get_all("Viaje", filters={"name": ["in", nombres]}, fields=["name", "status", "fecha_limite_cotizacion", "tier"])
	}


def _mis_ofertas(supplier, viajes):
	"""The carrier's bid per trip: its open one (Enviada) when there is one, else the latest."""
	if not viajes:
		return {}
	salida = {}
	for c in frappe.get_all(
		"Cotizacion Transportista",
		filters={"transportista": supplier, "viaje": ["in", viajes]},
		fields=["name", "viaje", "status", "tarifa", "comision_estimada"],
		order_by="creation desc",
	):
		actual = salida.get(c.viaje)
		if not actual or (c.status == STATUS_OFERTA_ABIERTA and actual.status != STATUS_OFERTA_ABIERTA):
			salida[c.viaje] = c
	return salida


def mi_cotizacion(oferta, mostrar_comision=None):
	"""What the carrier sees of its own bid: the net "Ingreso por viaje" (tarifa − comision_estimada; on a Reseller trip
	the estimate is 0, so the tarifa); tarifa and comision leave only while the fee is shown (Option A)."""
	if not oferta:
		return None
	if mostrar_comision is None:
		mostrar_comision = comisiones.mostrar_comision_transportista()
	tarifa, comision = flt(oferta.get("tarifa")), flt(oferta.get("comision_estimada"))
	salida = {"name": oferta.get("name"), "status": oferta.get("status"), "ingreso": flt(tarifa - comision, 2)}
	if mostrar_comision:
		salida.update({"tarifa": tarifa, "comision": comision})
	return salida


def fila(r, c, viaje=None, oferta=None, mostrar_comision=None):
	"""One row of the list: the request as the carrier may see it, its channel, its trip (when published) and the
	carrier's own bid on it; the action is "cotizar" on an open trip without an open bid, "cotizado" with one."""
	abierto = bool(viaje and viaje.status == STATUS_VIAJE_ABIERTO and not cotizaciones_cerradas(viaje.fecha_limite_cotizacion))
	mia = mi_cotizacion(oferta, mostrar_comision)
	if mia and mia["status"] == STATUS_OFERTA_ABIERTA:
		accion = ACCION_COTIZADO
	elif abierto:
		accion = ACCION_COTIZAR
	else:
		accion = None
	return frappe._dict(
		cotizacion=r.name,
		folio=r.custom_folio_publico or r.name,
		canal=c,
		canal_etiqueta=etiqueta_canal(c),
		estado=r.estado,
		estado_etiqueta=_(ETIQUETAS_ESTADO.get(r.estado, r.estado)),
		origen=r.origen,
		destino=r.destino,
		fecha_viaje=str(r.fecha_viaje) if r.fecha_viaje else None,
		fecha_txt=formatdate(r.fecha_viaje) if r.fecha_viaje else "",
		tipo_de_unidad=r.tipo_de_unidad or "",
		carga=cstr(r.carga).strip()[:MAX_CARGA],
		distancia_km=flt(r.distancia_km, 1) or None,
		vigencia_txt=formatdate(r.vigencia_hasta) if r.vigencia_hasta else "",
		creado=str(r.creation)[:16] if r.creation else "",
		viaje=r.viaje,
		viaje_status=viaje.status if viaje else None,
		viaje_abierto=abierto,
		cierre_txt=get_datetime(viaje.fecha_limite_cotizacion).strftime("%d/%m/%Y %H:%M") if viaje and viaje.fecha_limite_cotizacion else "",
		mi_cotizacion=mia,
		accion=accion,
	)


def _slug(supplier):
	return frappe.db.get_value("Supplier", supplier, "custom_slug") if supplier else None


def consulta(slug, ver_whatsapp):
	"""(query, CF) of the carrier's open quotes: submitted, the carrier's slug, estado Enviada / Cotizada, without a trip or
	with a trip that is not Cancelado (2D carry), and the WhatsApp rows filtered here, before any limit (2D carry; the
	derivation rule yields WhatsApp only from the stamp, so the column test is exact)."""
	CF = frappe.qb.DocType("Cotizacion Flete")
	V = frappe.qb.DocType("Viaje")
	q = (
		frappe.qb.from_(CF)
		.left_join(V)
		.on(V.name == CF.viaje)
		.where((CF.docstatus == 1) & (CF.custom_transportista_slug == slug) & CF.estado.isin(list(ESTADOS_ABIERTOS)))
		.where(Criterion.any([V.name.isnull(), V.status != STATUS_VIAJE_CANCELADO]))
	)
	if not ver_whatsapp:
		q = q.where(Coalesce(CF.custom_origen_publico, "") != CANAL_WHATSAPP)
	return q, CF


def contar(supplier, plan=None):
	"""The exact count of the carrier's open quotes as the list shows them (a query, never a capped list's length)."""
	slug = _slug(supplier)
	if not slug:
		return 0
	q, CF = consulta(slug, whatsapp_habilitado(plan or plan_de(supplier)))
	filas_ = q.select(Count(CF.name)).run()
	return int(filas_[0][0]) if filas_ else 0


def listar(supplier, plan=None, mostrar_comision=None, limite=None):
	"""(rows, at the limit) of the carrier's open quotes, newest first, `limite` rows at most (MAX_COTIZACIONES); the
	WhatsApp rows only when Source B is enabled, filtered before the limit."""
	slug = _slug(supplier)
	if not slug:
		return [], False
	limite = limite or MAX_COTIZACIONES
	plan = plan or plan_de(supplier)
	if mostrar_comision is None:
		mostrar_comision = comisiones.mostrar_comision_transportista()
	q, CF = consulta(slug, whatsapp_habilitado(plan))
	rows = q.select(*[getattr(CF, c) for c in CAMPOS]).orderby(CF.creation, order=Order.desc).limit(limite).run(as_dict=True)
	viajes = _viajes([r.viaje for r in rows if r.viaje])
	ofertas = _mis_ofertas(supplier, list(viajes))
	salida = [fila(r, canal(r.custom_origen_publico, r.custom_transportista_slug), viajes.get(r.viaje), ofertas.get(r.viaje), mostrar_comision) for r in rows]
	return salida, len(rows) >= limite


def filas(supplier):
	return listar(supplier)[0]


def fila_por_viaje(supplier, viaje):
	"""The row of the carrier's quote that belongs to a trip, or None when the trip is not one of its quotes."""
	for f in filas(supplier):
		if f.viaje == viaje:
			return f
	return None


def vehiculos(supplier):
	"""The carrier's vehicles, as options of the inline bid form (the same data as portal.mis_vehiculos_options)."""
	return [
		{"value": v.name, "label": f"{v.name} · {cstr(v.make)} {cstr(v.model)}".strip(" ·")}
		for v in frappe.get_all("Vehicle", filters={"custom_transportista": supplier}, fields=["name", "make", "model"], order_by="name asc")
	]


def resumen(supplier):
	"""Everything the Cotizaciones Abiertas block needs, for one carrier."""
	plan = plan_de(supplier)
	mostrar = comisiones.mostrar_comision_transportista()
	lista, _al_limite = listar(supplier, plan, mostrar)
	total = contar(supplier, plan)  # a query: the list above is capped
	return {
		"supplier": supplier,
		"plan": plan,
		"filas": lista,
		"total": total,
		"ultima": lista[0] if lista else None,
		"canales": [{"canal": c, "etiqueta": etiqueta_canal(c)} for c in canales_visibles(plan)],
		"whatsapp_visible": whatsapp_habilitado(plan),
		"mostrar_comision": bool(mostrar),
		"estados": list(ESTADOS_ABIERTOS),
		"vehiculos": vehiculos(supplier),
		"maximo": MAX_COTIZACIONES,
		"truncado": total > len(lista),
	}


# --- the "Cotizar" action ---------------------------------------------------------------------------------------------------


def cotizar(supplier, viaje, tarifa, vehiculo, observaciones=None):
	"""The carrier's bid on an open trip: a new Cotizacion Transportista (Enviada), or its own open bid on that trip
	updated (price, vehicle, note), as api.whatsapp does. The controller re-checks the vehicle, the open trip and the
	deadline and moves the quote to Cotizada; nothing here touches the trip's status or its accepted bid."""
	datos = frappe.db.get_value("Viaje", viaje, ["status", "fecha_limite_cotizacion"], as_dict=True)
	if not datos:
		frappe.throw(_("El viaje {0} no existe.").format(viaje), frappe.DoesNotExistError)
	if datos.status != STATUS_VIAJE_ABIERTO:
		frappe.throw(_("Solo se puede cotizar un viaje en estado Abierto."), DatosInvalidos)
	if cotizaciones_cerradas(datos.fecha_limite_cotizacion):
		frappe.throw(_("Las cotizaciones de este viaje ya cerraron."), DatosInvalidos)
	if frappe.db.get_value("Vehicle", vehiculo, "custom_transportista") != supplier:
		frappe.throw(_("El vehículo no pertenece a este transportista."), DatosInvalidos)
	existente = frappe.db.get_value(
		"Cotizacion Transportista", {"viaje": viaje, "transportista": supplier, "status": STATUS_OFERTA_ABIERTA}, "name"
	)
	cot = frappe.get_doc("Cotizacion Transportista", existente) if existente else frappe.new_doc("Cotizacion Transportista")
	cot.update({"viaje": viaje, "transportista": supplier, "vehiculo": vehiculo, "tarifa": flt(tarifa)})
	if observaciones is not None:
		cot.observaciones = observaciones
	cot.flags.ignore_permissions = True
	cot.save()
	return cot, bool(existente)
