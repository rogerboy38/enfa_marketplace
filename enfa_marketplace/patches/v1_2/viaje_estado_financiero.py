"""Viaje financial states (instructions-26121901): recompute them for trips that already have a submitted Sales or
Purchase Invoice; every other trip keeps the column defaults (Pendiente de factura / Pendiente de liquidación)."""

import frappe

from enfa_marketplace.finanzas import recalcular


def execute():
	viajes = set()
	for dt in ("Sales Invoice", "Purchase Invoice"):
		viajes.update(frappe.get_all(dt, filters={"docstatus": 1, "custom_viaje": ["is", "set"]}, pluck="custom_viaje"))
	for viaje in viajes:
		recalcular(viaje)
