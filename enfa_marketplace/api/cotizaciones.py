# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Whitelisted endpoints of Cotizaciones Abiertas (Phase 2C, instructions-27010101). Ownership first through
api.portal.supplier_del_usuario (the carrier's own slug; the slug names the carrier for a user with several; System
Manager by slug); crafted input → 400 (DatosInvalidos); the bid runs with ignore_permissions after the checks, the
pattern of the 2B endpoints. Nothing here accepts a bid: the customer does (portal.aceptar_cotizacion)."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from enfa_marketplace import comisiones
from enfa_marketplace import cotizaciones as modelo
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos
from enfa_marketplace.gastos import importe_valido, texto

MAX_ID = 140
MAX_OBSERVACIONES = 500


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def cotizaciones_abiertas(slug=None):
	"""The carrier's open quotes with their channel, the count and the newest, the carrier's own bid on each published
	trip (Option A figures) and its vehicles for the inline bid form."""
	return modelo.resumen(supplier_del_usuario(slug))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def cotizar(viaje, tarifa, vehiculo, observaciones=None, slug=None):
	"""The "Cotizar" row action: the carrier's bid (Cotizacion Transportista, Enviada) on the open trip of one of its
	quotes; its own open bid on that trip is updated instead of duplicated. Never an acceptance. Returns the bid, what
	the carrier sees of it (only `ingreso` while the fee is hidden) and the refreshed row of the list."""
	supplier = supplier_del_usuario(slug)
	viaje = texto(viaje, MAX_ID, "viaje")
	vehiculo = texto(vehiculo, MAX_ID, "vehiculo")
	observaciones = texto(observaciones, MAX_OBSERVACIONES, "observaciones")
	if not viaje or not vehiculo:
		frappe.throw(_("Indica el viaje y el vehículo."), DatosInvalidos)
	monto = importe_valido(tarifa, "tarifa")
	if not monto or monto <= 0:
		frappe.throw(_("La tarifa debe ser mayor que cero."), DatosInvalidos)
	cot, actualizada = modelo.cotizar(supplier, viaje, monto, vehiculo, observaciones)
	mostrar = comisiones.mostrar_comision_transportista()
	return {
		"ok": True,
		"cotizacion": cot.name,
		"actualizada": actualizada,
		"viaje": viaje,
		"status": cot.status,
		"mi_cotizacion": modelo.mi_cotizacion(cot.as_dict(), mostrar),
		"fila": modelo.fila_por_viaje(supplier, viaje),
	}
