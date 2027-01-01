# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Inicio, the dashboard of the carrier admin workspace, Phase 2D (instructions-27010104). UI phase: no new DocType or
field; every figure is a query over the carrier's own trips and quotes as 2B-1 / 2B-2 / 2C left them.

Blocks (the owner's list):
- Cotizaciones abiertas: the count (a query, never the length of a capped list) and the newest row with its channel tag,
  from cotizaciones.py (2C) with the two carries of this phase: a quote whose trip is Cancelado is out of the count and
  the list, and the hidden WhatsApp rows are filtered before the 200-row limit.
- Fletes de hoy: the En espera trips (fletes.py, Option C) whose loading date-time `fecha_carga_hora` (the carrier's own
  capture, 2B-1) falls today or, without one, whose trip date `fecha` is today.
- En curso ahora: the En curso trips with their operational state, and how many sit in each state.
- Terminados recientes: the Terminado trips (Entregado, or Cerrado) of the last DIAS_RECIENTES days by closing date,
  else delivery date, else trip date; the incidencias flagged (`hubo_incidencias` Sí, with `incidencia_tipo`).
- Rentabilidad: only on the trips with a per-trip cost above zero (gastos.capturado_viaje: D3, and review F2 of PR #22:
  fixed costs alone are not a capture): the count of such trips by query and, on the most recent MAX_RENTABILIDAD of
  them, gastos.rentabilidad per trip (Ruling 1: ingreso − variable − fijo_prorrateado) summed as "Ingreso por viaje",
  Costo (fletes.costo: the variable costs plus the prorated fixed costs) and Rentabilidad with the margin, plus a row per
  trip. Without a capture the explanatory empty state, never a fake number. Never precio_cliente, costo_cotizado or
  precio_cotizado (gastos.py reads none of them); tarifa and the fee only while mostrar_comision_transportista is on
  (Option A, fletes.ingreso). The Gastos UI that feeds it is 2E: the dashboard reads what 2B-1 persists.
- Combustible: the PETROIntelligence national-average widget (regular, premium, diésel; the owner accepted the Free
  national source, per-state later) in a sandboxed iframe with a title; the block says it is an external source.

Not on the dashboard (owner): the public page's status / verification badge and the cotizador copy-link block.
Dates leave as text without timezone (formatdate, or "%d/%m/%Y %H:%M" for a date-time), an empty date as "". Counts
are queries; the lists are capped (MAX_FILAS) and the payload says so (`truncado`)."""

import frappe
from frappe import _
from frappe.query_builder import Criterion, Order
from frappe.query_builder.functions import Coalesce, Count
from frappe.utils import add_days, flt, formatdate, get_datetime, getdate, today

from enfa_marketplace import comisiones, conductores, cotizaciones, fletes, gastos

PETRO_URL = "https://petrointelligence.com/api/api_precios.html?consulta=nac"
PETRO_TITULO = "Precios de combustible, promedio nacional (PETROIntelligence)"
PETRO_FUENTE = "PETROIntelligence"
# the widget runs its own script and calls its own API (allow-scripts, allow-same-origin); it can never navigate the
# workspace, open popups or submit forms (no allow-top-navigation, allow-popups or allow-forms)
PETRO_SANDBOX = "allow-scripts allow-same-origin"
MAX_FILAS = 20  # rows per list block; the counts are queries
MAX_RENTABILIDAD = 50  # trips whose profitability is computed: the most recent with a captured cost
DIAS_RECIENTES = 30
INCIDENCIA_SI = "Sí"
CAMPOS = tuple(fletes.CAMPOS_LISTA) + ("fecha_carga_hora", "incidencia_tipo")  # never tarifa, comision_monto or precio_cliente


# --- queries ------------------------------------------------------------------------------------------------------------


def _viaje():
	return frappe.qb.DocType("Viaje")


def _vacio(columna):
	return Coalesce(columna, "") == ""


def base(V, supplier):
	"""The carrier's own awarded trips that may belong to a bucket (fletes.filas' filters as a query condition)."""
	return (V.transportista == supplier) & (Coalesce(V.cotizacion_aceptada, "") != "") & V.status.notin(list(fletes.EXCLUIDOS))


def condicion_bucket(V, b, estados):
	"""The query twin of fletes.bucket for one bucket (the legacy rows without estado_operativo by their status too)."""
	vacio = _vacio(V.estado_operativo)
	if b == fletes.ESPERA:
		return (V.status != fletes.STATUS_CERRADO) & Criterion.any([V.estado_operativo == estados[0], vacio & (V.status == "Asignado")])
	if b == fletes.CURSO:
		return (V.status != fletes.STATUS_CERRADO) & Criterion.any([V.estado_operativo.isin(list(estados[1:-1])), vacio & (V.status == "En Transito")])
	return Criterion.any([V.status == fletes.STATUS_CERRADO, V.estado_operativo == estados[-1], vacio & (V.status == fletes.ESTADO_ENTREGADO)])


def contar(V, condicion):
	filas = frappe.qb.from_(V).select(Count(V.name)).where(condicion).run()
	return int(filas[0][0]) if filas else 0


def consultar(V, condicion, orden, limite=None):
	"""The rows of a block (CAMPOS), `orden` = [(term, descending), …], at most `limite` (MAX_FILAS, read at call time)."""
	q = frappe.qb.from_(V).select(*[getattr(V, c) for c in CAMPOS]).where(condicion)
	for termino, desc in orden:
		q = q.orderby(termino, order=Order.desc if desc else Order.asc)
	return q.limit(limite or MAX_FILAS).run(as_dict=True)


# --- rows -----------------------------------------------------------------------------------------------------------------


def _fecha_hora_txt(valor):
	"""A date-time as text without timezone: the system date format (like every date of the page) plus HH:MM."""
	return f"{formatdate(valor)} {get_datetime(valor).strftime('%H:%M')}" if valor else ""


def _fecha_txt(valor):
	return formatdate(valor) if valor else ""


def fila(v, estados, nombres_conductor, desde):
	"""One dashboard row: the fletes.py row (state, sub-state, badge, driver) plus the loading date-time, the end date
	and the incidencia flag. No money."""
	r = fletes.clasificar(v, estados, 0, None, nombres_conductor, desde, sin_bucket=True)
	incidencia = v.get("hubo_incidencias") == INCIDENCIA_SI
	tipo = (v.get("incidencia_tipo") or None) if incidencia else None
	r.update(
		carga_txt=_fecha_hora_txt(v.get("fecha_carga_hora")),
		entrega_txt=_fecha_txt(v.get("fecha_entrega")),
		cierre_txt=_fecha_txt(v.get("fecha_cierre")),
		fin_txt=_fecha_txt(v.get("fecha_cierre") or v.get("fecha_entrega") or v.get("fecha")),
		incidencia=incidencia,
		incidencia_tipo=tipo,
		incidencia_txt=(_("Incidencia") + (f": {_(tipo)}" if tipo else "")) if incidencia else "",
	)
	return r


def filas(V, condicion, orden, estados, desde, limite=None):
	viajes = consultar(V, condicion, orden, limite)
	nombres = fletes._nombres_conductor({v.conductor for v in viajes if v.conductor})
	return [fila(v, estados, nombres, desde) for v in viajes]


# --- blocks ---------------------------------------------------------------------------------------------------------------


def bloque_cotizaciones(supplier):
	"""Count by query and the newest open quote with its channel tag (cotizaciones.py, with the 2D carries)."""
	plan = cotizaciones.plan_de(supplier)
	lista, _truncado = cotizaciones.listar(supplier, plan, comisiones.mostrar_comision_transportista(), limite=1)
	return {
		"total": cotizaciones.contar(supplier, plan),
		"ultima": lista[0] if lista else None,
		"canales": [{"canal": c, "etiqueta": cotizaciones.etiqueta_canal(c)} for c in cotizaciones.canales_visibles(plan)],
	}


def bloque_hoy(supplier, estados, desde, hoy):
	"""En espera trips loading today: fecha_carga_hora within today, or, without one, fecha = today."""
	V = _viaje()
	inicio, fin = f"{hoy} 00:00:00", f"{add_days(hoy, 1)} 00:00:00"
	cond = base(V, supplier) & condicion_bucket(V, fletes.ESPERA, estados) & Criterion.any([
		(V.fecha_carga_hora >= inicio) & (V.fecha_carga_hora < fin),
		V.fecha_carga_hora.isnull() & (V.fecha == hoy),
	])
	total = contar(V, cond)
	lista = filas(V, cond, [(V.fecha_carga_hora, False), (V.fecha, False), (V.creation, False)], estados, desde)
	return {"total": total, "filas": lista, "truncado": total > len(lista), "fecha": str(hoy)}


def bloque_en_curso(supplier, estados, desde):
	V = _viaje()
	cond = base(V, supplier) & condicion_bucket(V, fletes.CURSO, estados)
	total = contar(V, cond)
	por_estado = {}
	for estado, n in frappe.qb.from_(V).select(V.estado_operativo, Count(V.name)).where(cond).groupby(V.estado_operativo).run():
		por_estado[estado or "En Transito"] = int(n)
	lista = filas(V, cond, [(V.modified, True)], estados, desde)
	return {
		"total": total,
		"filas": lista,
		"truncado": total > len(lista),
		"por_estado": [{"estado": e, "n": por_estado[e]} for e in estados[1:-1] if e in por_estado] + [{"estado": e, "n": n} for e, n in por_estado.items() if e not in estados],
	}


def bloque_terminados(supplier, estados, desde, hoy):
	"""Terminado trips of the last DIAS_RECIENTES days by closing, else delivery, else trip date; incidencias counted."""
	V = _viaje()
	fin = Coalesce(V.fecha_cierre, V.fecha_entrega, V.fecha)
	cond = base(V, supplier) & condicion_bucket(V, fletes.TERMINADO, estados) & (fin >= add_days(hoy, -DIAS_RECIENTES))
	total = contar(V, cond)
	lista = filas(V, cond, [(fin, True), (V.modified, True)], estados, desde)
	return {
		"total": total,
		"con_incidencias": contar(V, cond & (V.hubo_incidencias == INCIDENCIA_SI)),
		"filas": lista,
		"truncado": total > len(lista),
		"dias": DIAS_RECIENTES,
	}


def viajes_con_gastos(supplier, limite=None):
	"""(count, names) of the carrier's awarded trips with a per-trip cost row above zero (D3): the count by query, the
	names of the most recent `limite` of them (MAX_RENTABILIDAD, read at call time)."""
	limite = limite or MAX_RENTABILIDAD
	V = _viaje()
	G = frappe.qb.DocType("Gasto Viaje")
	q = (
		frappe.qb.from_(V)
		.join(G)
		.on(G.parent == V.name)
		.where(base(V, supplier) & (G.parenttype == "Viaje") & (G.parentfield == "gastos") & (G.importe > 0))
	)
	conteo = q.select(Count(V.name).distinct()).run()
	nombres = (
		q.select(V.name, V.fecha, V.creation)
		.distinct()
		.orderby(V.fecha, order=Order.desc)
		.orderby(V.creation, order=Order.desc)
		.limit(limite)
		.run()
	)
	return (int(conteo[0][0]) if conteo else 0), [r[0] for r in nombres]


def bloque_rentabilidad(supplier, user=None):
	"""Profitability over the trips with captured costs (never estimated from platform data); the empty state otherwise."""
	mostrar = comisiones.mostrar_comision_transportista()
	capturados, nombres = viajes_con_gastos(supplier)
	lista, considerados = [], 0
	suma_ingreso = suma_costo = suma_rent = 0.0
	for nombre in nombres:
		doc = frappe.get_doc("Viaje", nombre)
		rent = gastos.rentabilidad(doc, supplier, user)
		c = fletes.costo(rent)
		i = fletes.ingreso(rent)
		f = {
			"viaje": nombre,
			"origen": doc.origen,
			"destino": doc.destino,
			"fecha_txt": _fecha_txt(doc.fecha),
			"status": doc.status,
			"ingreso": i.get("monto"),
			"costo": c.get("total"),
			"rentabilidad": rent.get("rentabilidad"),
			"nota_prorrateo": rent.get("nota_prorrateo"),
		}
		if i.get("mostrar_comision") and "tarifa" in i:
			f.update(tarifa=i.get("tarifa"), comision_monto=i.get("comision_monto"))
		if f["rentabilidad"] is not None:
			considerados += 1
			suma_ingreso += flt(f["ingreso"])
			suma_costo += flt(f["costo"])
			suma_rent += flt(f["rentabilidad"])
		lista.append(f)
	return {
		"sin_gastos": capturados == 0,
		"capturados": capturados,
		"considerados": considerados,
		"filas": lista,
		"ingreso": flt(suma_ingreso, 2) if considerados else None,
		"costo": flt(suma_costo, 2) if considerados else None,
		"rentabilidad": flt(suma_rent, 2) if considerados else None,
		"margen_pct": flt(suma_rent / suma_ingreso * 100, 1) if (considerados and suma_ingreso > 0) else None,
		"estimado_por_km": any(f.get("nota_prorrateo") for f in lista),
		"mostrar_comision": bool(mostrar),
		"etiqueta_ingreso": _(gastos.ETIQUETA_INGRESO),
		"maximo": MAX_RENTABILIDAD,
		"truncado": capturados > len(nombres),
	}


def combustible():
	return {"url": PETRO_URL, "titulo": _(PETRO_TITULO), "fuente": PETRO_FUENTE, "sandbox": PETRO_SANDBOX}


def resumen(supplier, user=None):
	"""Everything the Inicio block needs, for one carrier (`user` picks the km/day row of Ruling 2; the session user by
	default)."""
	estados = fletes.estados_operativos()
	desde = conductores.exigencia_desde()
	hoy = getdate(today())
	return {
		"supplier": supplier,
		"hoy": str(hoy),
		"hoy_txt": formatdate(hoy),
		"cotizaciones": bloque_cotizaciones(supplier),
		"fletes_hoy": bloque_hoy(supplier, estados, desde, hoy),
		"en_curso": bloque_en_curso(supplier, estados, desde),
		"terminados": bloque_terminados(supplier, estados, desde, hoy),
		"rentabilidad": bloque_rentabilidad(supplier, user),
		"combustible": combustible(),
		"maximo": MAX_FILAS,
		"dias_recientes": DIAS_RECIENTES,
	}
