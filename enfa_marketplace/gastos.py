# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier costs and profitability, Phase 2B-1 (instructions-26123009; decisions Phase 1 v2 / Phase 2B).

Two levels, both captured by the carrier from its workspace and never prefilled:

- fixed monthly costs of the carrier: `Supplier.custom_gastos_fijos` (child `Gasto Fijo Transportista`: seguro, pagos,
  permisos, depreciación, salario, IMSS base, otro; importe mensual);
- variable and operator costs of one trip: `Viaje.gastos` (child `Gasto Viaje`: llantas, mantenimiento, refacciones,
  combustible, casetas, viáticos, comidas, otro; a mode per entry: Subestimado / Realista (recomendado) / Conservador /
  Exacto, "Tengo el número exacto").

Profitability of a trip (documented here, no dashboard block yet):

	rentabilidad = ingreso − variable − fijo_prorrateado

- ingreso is the carrier's revenue: `tarifa − comision_monto` on a Marketplace trip (the platform fee, shown to the
  carrier only while Configuracion Plataforma.mostrar_comision_transportista is on), `tarifa` on a Reseller trip.
  `precio_cliente` is never the carrier's revenue.
- variable is the sum of the trip's `gastos`; fijo_prorrateado prorates the fixed monthly total: by days when the
  trip has `fecha` and `fecha_entrega` (set when it reaches Entregado), `fijos / 30 × días`; by distance when the days
  are missing, `fijos / 30 × distancia_km / KM_POR_DIA_PRORRATEO`; nothing when neither is known.
- the result is None until the carrier has captured costs (no fixed and no per-trip rows): "Rentabilidad only if
  Gastos filled". The platform's own pricing inputs (Tipo de Unidad costs, ENFA Settings defaults, Cotizacion Flete
  costo_*, Viaje.costo_cotizado / precio_cotizado) are never read here: they are not the carrier's costs.

Operational dates of a trip (2B-1): `Viaje.fecha_carga_hora` / `fecha_descarga_hora`, else the trip's Carta Porte
(`carga_fecha` + `carga_hora`, `descarga_fecha` + `descarga_hora`) when one exists."""

import frappe
from frappe.utils import cint, flt, get_datetime, getdate

from enfa_marketplace import comisiones

CONCEPTOS_FIJOS = ("Seguro", "Pagos", "Permisos", "Depreciación", "Salario", "IMSS base", "Otro")
CONCEPTOS_VIAJE = ("Llantas", "Mantenimiento", "Refacciones", "Combustible", "Casetas", "Viáticos", "Comidas", "Otro")
MODOS = ("Subestimado", "Realista", "Conservador", "Exacto")  # Realista = recomendado; Exacto = "Tengo el número exacto"
MODO_DEFAULT = "Realista"
DIAS_MES = 30
KM_POR_DIA_PRORRATEO = 500  # km fallback: a trip's distance stands for distancia_km / 500 days of fixed costs
CAMPO_FIJOS = "custom_gastos_fijos"


def fechas_operativas(viaje):
	"""{"carga", "descarga", "fuente"}: the trip's own fecha_carga_hora / fecha_descarga_hora, else the latest Carta
	Porte of the trip (date + time), else None. `viaje` is a Viaje document or name."""
	doc = viaje if hasattr(viaje, "name") else frappe.get_doc("Viaje", viaje)
	carga = get_datetime(doc.get("fecha_carga_hora")) if doc.get("fecha_carga_hora") else None
	descarga = get_datetime(doc.get("fecha_descarga_hora")) if doc.get("fecha_descarga_hora") else None
	fuente = "viaje" if (carga or descarga) else None
	if not (carga and descarga):
		carta = frappe.get_all(
			"Carta Porte",
			filters={"viaje": doc.name},
			fields=["carga_fecha", "carga_hora", "descarga_fecha", "descarga_hora"],
			order_by="creation desc",
			limit=1,
		)
		if carta:
			c = carta[0]
			if not carga and c.carga_fecha:
				carga = get_datetime(f"{c.carga_fecha} {c.carga_hora or '00:00:00'}")
				fuente = fuente or "carta_porte"
			if not descarga and c.descarga_fecha:
				descarga = get_datetime(f"{c.descarga_fecha} {c.descarga_hora or '00:00:00'}")
				fuente = fuente or "carta_porte"
	return {"carga": carga, "descarga": descarga, "fuente": fuente}


def fijos_mensuales(supplier):
	"""Sum of the carrier's fixed monthly costs (0 when nothing captured)."""
	if not supplier or not frappe.db.has_column("Gasto Fijo Transportista", "importe_mensual"):
		return 0.0
	rows = frappe.get_all(
		"Gasto Fijo Transportista",
		filters={"parenttype": "Supplier", "parent": supplier, "parentfield": CAMPO_FIJOS},
		fields=["importe_mensual"],
	)
	return flt(sum(flt(r.importe_mensual) for r in rows), 2)


def variable_viaje(doc):
	return flt(sum(flt(g.importe) for g in (doc.get("gastos") or [])), 2)


def ingreso_transportista(doc):
	"""(amount, detail) of what the carrier earns on the trip; None until a bid is accepted. Never precio_cliente."""
	if not doc.get("cotizacion_aceptada") or doc.get("tarifa") in (None, ""):
		return None, {"base": None}
	tarifa = flt(doc.tarifa)
	if doc.get("tier") == comisiones.TIER_MARKETPLACE:
		comision = flt(doc.get("comision_monto"))
		return flt(tarifa - comision, 2), {"base": "tarifa − comision_monto", "tarifa": tarifa, "comision_monto": comision}
	return flt(tarifa, 2), {"base": "tarifa", "tarifa": tarifa}


def dias_viaje(doc):
	"""Days the trip took, from `fecha` to `fecha_entrega` inclusive; None until delivered."""
	if not (doc.get("fecha") and doc.get("fecha_entrega")):
		return None
	return max(1, (getdate(doc.fecha_entrega) - getdate(doc.fecha)).days + 1)


def prorrateo_fijos(doc, fijos):
	"""(amount, base, days) of the fixed costs that belong to the trip: by days, else by distance, else None."""
	fijos = flt(fijos)
	if not fijos:
		return 0.0, None, dias_viaje(doc)
	dias = dias_viaje(doc)
	if dias:
		return flt(fijos / DIAS_MES * dias, 2), "dias", dias
	km = flt(doc.get("distancia_km"))
	if km > 0:
		return flt(fijos / DIAS_MES * km / KM_POR_DIA_PRORRATEO, 2), "km", None
	return None, None, None


def rentabilidad(viaje, supplier=None):
	"""Profitability of a trip for its carrier, or None values until costs are captured."""
	doc = viaje if hasattr(viaje, "name") else frappe.get_doc("Viaje", viaje)
	supplier = supplier or doc.get("transportista")
	fijos = fijos_mensuales(supplier)
	variable = variable_viaje(doc)
	capturado = bool(doc.get("gastos")) or bool(fijos)
	ingreso, detalle = ingreso_transportista(doc)
	fijo_prorrateado, base, dias = prorrateo_fijos(doc, fijos)
	resultado = None
	if capturado and ingreso is not None and fijo_prorrateado is not None:
		resultado = flt(ingreso - variable - fijo_prorrateado, 2)
	return {
		"ingreso": ingreso,
		"ingreso_detalle": detalle,
		"variable": variable,
		"fijos_mensuales": fijos,
		"fijo_prorrateado": fijo_prorrateado,
		"base_prorrateo": base,
		"dias": dias,
		"km_por_dia_prorrateo": KM_POR_DIA_PRORRATEO,
		"capturado": capturado,
		"rentabilidad": resultado,
	}


def validar_fila_fija(fila):
	concepto = (fila.get("concepto") or "").strip()
	if concepto not in CONCEPTOS_FIJOS:
		frappe.throw(frappe._("Concepto de gasto fijo no válido: {0}.").format(concepto or "—"))
	importe = fila.get("importe_mensual")
	if importe not in (None, "") and flt(importe) < 0:
		frappe.throw(frappe._("El importe mensual no puede ser negativo."))
	return {
		"concepto": concepto,
		"descripcion": (fila.get("descripcion") or "").strip()[:140] or None,
		"importe_mensual": flt(importe) if importe not in (None, "") else None,
		"notas": (fila.get("notas") or "").strip()[:500] or None,
	}


def validar_fila_viaje(fila):
	concepto = (fila.get("concepto") or "").strip()
	if concepto not in CONCEPTOS_VIAJE:
		frappe.throw(frappe._("Concepto de gasto del viaje no válido: {0}.").format(concepto or "—"))
	modo = (fila.get("modo") or MODO_DEFAULT).strip()
	if modo not in MODOS:
		frappe.throw(frappe._("Modo de captura no válido: {0}.").format(modo))
	importe = fila.get("importe")
	if importe not in (None, "") and flt(importe) < 0:
		frappe.throw(frappe._("El importe no puede ser negativo."))
	return {
		"concepto": concepto,
		"modo": modo,
		"importe": flt(importe) if importe not in (None, "") else None,
		"notas": (fila.get("notas") or "").strip()[:500] or None,
	}


def catalogo():
	"""What the workspace forms need: the fixed lists (never amounts)."""
	return {
		"conceptos_fijos": list(CONCEPTOS_FIJOS),
		"conceptos_viaje": list(CONCEPTOS_VIAJE),
		"modos": list(MODOS),
		"modo_default": MODO_DEFAULT,
		"km_por_dia_prorrateo": KM_POR_DIA_PRORRATEO,
		"dias_mes": DIAS_MES,
	}


def es_entero_positivo(valor):
	return cint(valor) > 0
