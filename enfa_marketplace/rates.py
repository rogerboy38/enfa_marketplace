"""Rate resolution for Cotizacion Flete (spec 4.2): cost per km and per unit-day from the cost profiles."""

import frappe
from frappe.utils import flt


def costo_km_variable(tu):
	"""Diesel / km per litre + tires + maintenance + variable operator + other, per km."""
	diesel = flt(tu.precio_diesel) / flt(tu.rendimiento_km_l) if flt(tu.rendimiento_km_l) else 0
	return diesel + flt(tu.llantas_km) + flt(tu.mantenimiento_km) + flt(tu.operador_km) + flt(tu.otros_variables_km)


def resolver_tarifas(tipo_de_unidad, company):
	"""Return the rates snapshot for a quote, or None when the unit has no cost profile yet."""
	if not tipo_de_unidad:
		return None
	tu = frappe.get_cached_doc("Tipo de Unidad", tipo_de_unidad)
	if not flt(tu.rendimiento_km_l):
		return None
	dias_mes = tu.dias_operativos_mes or 24
	overhead_dia = 0
	perfil = frappe.db.get_value(
		"Perfil Costos Negocio", {"company": company}, ["overhead_mensual_total", "unidades_activas"], as_dict=True
	)
	if perfil:
		overhead_dia = flt(perfil.overhead_mensual_total) / (max(perfil.unidades_activas or 0, 1) * dias_mes)
	return frappe._dict(
		costo_km_variable=costo_km_variable(tu),
		costo_dia_fijo=flt(tu.operador_dia) + flt(tu.costo_fijo_unidad_dia) + overhead_dia,
		precio_diesel=flt(tu.precio_diesel),
		overhead_dia=overhead_dia,
		horas_operacion_dia=flt(tu.horas_operacion_dia) or 10,
		horas_carga_descarga=flt(tu.horas_carga_descarga),
		velocidad_promedio_kmh=flt(tu.velocidad_promedio_kmh) or 60,
		tiene_perfil_negocio=bool(perfil),
	)


@frappe.whitelist()
def get_tarifas(tipo_de_unidad, company):
	frappe.has_permission("Cotizacion Flete", "read", throw=True)
	return resolver_tarifas(tipo_de_unidad, company)
