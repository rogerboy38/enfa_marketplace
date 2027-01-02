# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Gastos of the carrier admin workspace, Phase 2E (instructions-27010108): the page /transportista/<slug>/gastos and the
live Gastos block of /admin. UI phase: no new DocType or field; the data is the 2B-1 model (gastos.py, api/gastos.py) and
every write goes through its whitelisted endpoints (ownership first, ignore_permissions after: carriers hold no Supplier
or Viaje write).

- The fixed-costs form: the seven concepts of the catalogue (Seguro, Pagos, Permisos, Depreciación, Salario, IMSS base,
  Otro) as rows the carrier fills or leaves empty; a saved row shows its amount, a concept without one an empty amount.
  Amounts are never prefilled (no platform default, no suggestion). Salario / IMSS base are stored apart (Gasto Nomina
  Transportista, System Manager only; Ruling 5) but the carrier sees one list, as api.gastos presents it. km/day is not
  on the page (owner: it surfaces only in the Rentabilidad fallback note "estimado por km; faltan fechas").
- Per-trip costs are captured on the flete detail (the 2B-2 table, api.gastos.guardar_gastos_viaje); the page lists the
  carrier's awarded trips with their capture state (a per-trip row above zero, D3; fixed costs alone are no capture, F2)
  and links each one to its detail. Counts are queries (inicio.contar, inicio.viajes_con_gastos), never a capped list's
  length; the list is capped (MAX_VIAJES) and the payload says so.
- Rentabilidad stays where it was wired: the Inicio block (2D) and the flete detail (2B-2) read gastos.rentabilidad; the
  page only states the rule (days with the delivery date, else km with the note) and points at them.
- Read-only (Ruling 4): a Cerrado or Cancelado trip takes no per-trip writes (api.gastos, 400 "Viaje cerrado — no se
  pueden modificar gastos."); the fixed-costs form is carrier-level and stays editable."""

import frappe
from frappe.utils import flt

from enfa_marketplace import fletes, gastos, inicio

MAX_VIAJES = 20  # trips listed on the page (fletes.filas order, newest first); the counts are queries


def url(slug):
	return f"/transportista/{slug}/gastos"


def _fila(concepto, guardada=None):
	importe = flt(guardada.importe_mensual) if guardada else 0.0
	return {
		"concepto": concepto,
		"descripcion": (guardada.descripcion if guardada else None) or "",
		"importe_mensual": importe if importe > 0 else "",  # a stored 0 is a blank amount (D3): it shows empty
		"notas": (guardada.notas if guardada else None) or "",
		"guardada": bool(guardada),
		"nomina": gastos.es_nomina(concepto),
	}


def filas_formulario(supplier):
	"""The fixed-cost rows as the form shows them: the saved rows of both stores (gastos.filas_fijas) in catalogue order
	and, for every concept without a saved row, one empty row. Amounts are never prefilled."""
	por_concepto = {}
	for f in gastos.filas_fijas(supplier):
		por_concepto.setdefault(f.concepto, []).append(f)
	filas = []
	for concepto in gastos.CONCEPTOS_FIJOS:
		for guardada in por_concepto.get(concepto) or [None]:
			filas.append(_fila(concepto, guardada))
	return filas


def resumen_fijos(supplier):
	"""The counts of the block and the page: the concepts with an amount above zero, the monthly total."""
	filas = gastos.filas_fijas(supplier)
	capturados = [c for c in gastos.CONCEPTOS_FIJOS if any(f.concepto == c and flt(f.importe_mensual) > 0 for f in filas)]
	return {
		"total_mensual": gastos.fijos_mensuales(supplier),
		"conceptos_capturados": capturados,
		"n_capturados": len(capturados),
		"n_conceptos": len(gastos.CONCEPTOS_FIJOS),
		"sin_fijos": not capturados,
	}


def contar_viajes(supplier):
	"""(the carrier's awarded trips of the three buckets, those with a captured per-trip cost), both by query."""
	V = inicio._viaje()
	total = inicio.contar(V, inicio.base(V, supplier))
	capturados, _nombres = inicio.viajes_con_gastos(supplier, limite=1)
	return total, capturados


def viajes(supplier, limite=None):
	"""The carrier's awarded trips (fletes.filas: the three buckets, newest first) with their capture state: the sum of the
	per-trip rows when one is above zero (gastos.capturado_viaje), else "sin capturar"; `limite` rows at most (MAX_VIAJES,
	read at call time). No platform price, no tarifa: the carrier's own costs only."""
	limite = limite or MAX_VIAJES
	salida = []
	for f in fletes.filas(supplier)[:limite]:
		doc = frappe.get_doc("Viaje", f.viaje)
		capturado = gastos.capturado_viaje(doc)
		salida.append({
			"viaje": f.viaje,
			"origen": f.origen,
			"destino": f.destino,
			"fecha_txt": f.fecha_txt,
			"status": f.status,
			"estado_operativo": f.estado_operativo,
			"bucket": f.bucket,
			"bucket_etiqueta": f.bucket_etiqueta,
			"sub_estado_etiqueta": f.sub_estado_etiqueta,
			"editable": f.editable,
			"capturado": capturado,
			"gastos_viaje": gastos.variable_viaje(doc) if capturado else None,
			"filas_gastos": len(doc.get("gastos") or []),
		})
	return salida


def bloque(supplier, slug):
	"""The Gastos block of /admin (the shell's placeholder made live): the fixed-cost counts, the trips with and without
	captured costs, the link to the page."""
	total, capturados = contar_viajes(supplier)
	return {
		"url": url(slug),
		"fijos": resumen_fijos(supplier),
		"viajes_total": total,
		"viajes_capturados": capturados,
		"viajes_sin_capturar": max(total - capturados, 0),
	}


def resumen(supplier, slug):
	"""Everything the Gastos page needs, for one carrier."""
	total, capturados = contar_viajes(supplier)
	lista = viajes(supplier)
	return {
		"supplier": supplier,
		"slug": slug,
		"url": url(slug),
		"fijos": {"filas": filas_formulario(supplier), **resumen_fijos(supplier)},
		"catalogo": gastos.catalogo(),
		"viajes": {
			"filas": lista,
			"total": total,
			"capturados": capturados,
			"sin_capturar": max(total - capturados, 0),
			"truncado": total > len(lista),
			"maximo": MAX_VIAJES,
		},
		"nota_km": gastos.NOTA_KM,
	}
