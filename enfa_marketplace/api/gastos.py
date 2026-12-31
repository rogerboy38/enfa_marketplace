# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Whitelisted endpoints of the carrier's costs (Phase 2B-1, instructions-26123009). Carriers hold no write on
Supplier or Viaje: every write here runs with ignore_permissions after an ownership check, the pattern of
api.transportista._actualizar. Fixed costs belong to the Supplier the user acts for (api.portal.supplier_del_usuario,
slug optional: a user with several carriers must pass the slug); per-trip costs belong to the trip's awarded carrier.
No UI is wired here (Phase 2B-2)."""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import now

from enfa_marketplace import gastos as modelo
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.api.transportista import ErrorEstado, viaje_del_transportista

MAX_FILAS = 60


def _filas(valor):
	if valor in (None, ""):
		return []
	filas = json.loads(valor) if isinstance(valor, str) else valor
	if not isinstance(filas, list):
		frappe.throw(_("Las filas deben ser una lista."))
	if len(filas) > MAX_FILAS:
		frappe.throw(_("Demasiadas filas (máximo {0}).").format(MAX_FILAS))
	return [f if isinstance(f, dict) else {} for f in filas]


def viaje_propio(viaje, slug=None):
	"""The trip, locked for update, when its awarded carrier is the session carrier (System Manager: by slug).
	403 for another carrier's trip or an unawarded one, 404 for an unknown trip."""
	transportista = supplier_del_usuario(slug)
	try:
		doc = viaje_del_transportista((viaje or "").strip(), transportista)
	except ErrorEstado as e:
		if e.datos["error"] == "viaje_no_encontrado":
			frappe.throw(_("Viaje no encontrado."), frappe.DoesNotExistError)
		frappe.throw(_("Este viaje no está adjudicado a su transportista."), frappe.PermissionError)
	return doc, transportista


def _fila_fija(f):
	return {"concepto": f.concepto, "descripcion": f.descripcion, "importe_mensual": f.importe_mensual, "notas": f.notas, "name": f.name}


def _fila_viaje(g):
	return {"concepto": g.concepto, "modo": g.modo, "importe": g.importe, "notas": g.notas, "capturado_en": g.capturado_en, "name": g.name}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def gastos_fijos(slug=None):
	"""The carrier's fixed monthly costs (its own Supplier only) and the catalogue; amounts are never prefilled."""
	supplier = supplier_del_usuario(slug)
	sup = frappe.get_doc("Supplier", supplier)
	filas = [_fila_fija(f) for f in (sup.get(modelo.CAMPO_FIJOS) or [])]
	return {"supplier": supplier, "filas": filas, "total_mensual": modelo.fijos_mensuales(supplier), **modelo.catalogo()}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def guardar_gastos_fijos(slug=None, filas=None):
	"""Replace the carrier's fixed monthly costs with the rows given (concepto, descripcion, importe_mensual, notas).
	Own Supplier only; invalid rows save nothing."""
	supplier = supplier_del_usuario(slug)
	limpias = [modelo.validar_fila_fija(f) for f in _filas(filas)]
	sup = frappe.get_doc("Supplier", supplier)
	sup.set(modelo.CAMPO_FIJOS, limpias)
	sup.flags.ignore_permissions = True
	sup.save()
	return {"ok": True, "filas": len(limpias), "total_mensual": modelo.fijos_mensuales(supplier)}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def gastos_viaje(viaje, slug=None):
	"""The trip's variable costs, its operational dates and the profitability figures (None until costs exist)."""
	doc, transportista = viaje_propio(viaje, slug)
	fechas = modelo.fechas_operativas(doc)
	return {
		"viaje": doc.name,
		"filas": [_fila_viaje(g) for g in (doc.get("gastos") or [])],
		"caja": doc.get("caja"),
		"fecha_carga_hora": fechas["carga"],
		"fecha_descarga_hora": fechas["descarga"],
		"fuente_fechas": fechas["fuente"],
		"rentabilidad": modelo.rentabilidad(doc, transportista),
		**modelo.catalogo(),
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def guardar_gastos_viaje(viaje, filas=None, slug=None, caja=None, fecha_carga_hora=None, fecha_descarga_hora=None):
	"""Replace the trip's variable costs (concepto, modo, importe, notas) and, when given, the trailer id and the
	load / unload date-times. Own awarded trip only; invalid rows save nothing."""
	doc, transportista = viaje_propio(viaje, slug)
	limpias = [modelo.validar_fila_viaje(f) for f in _filas(filas)]
	ahora = now()
	for fila in limpias:
		fila.update({"capturado_por": frappe.session.user, "capturado_en": ahora})
	doc.set("gastos", limpias)
	if caja is not None:
		doc.caja = (caja or "").strip()[:60] or None
	if fecha_carga_hora is not None:
		doc.fecha_carga_hora = fecha_carga_hora or None
	if fecha_descarga_hora is not None:
		doc.fecha_descarga_hora = fecha_descarga_hora or None
	doc.flags.ignore_permissions = True
	doc.save()
	return {"ok": True, "filas": len(limpias), "rentabilidad": modelo.rentabilidad(doc, transportista)}
