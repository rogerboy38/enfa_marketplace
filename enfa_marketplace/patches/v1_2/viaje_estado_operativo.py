"""Viaje.estado_operativo (instructions-26121901) for trips awarded before the field existed, from their tracking
status: Asignado → Adjudicado, En Transito → En camino a recolección (the earliest moving step, so the carrier can
still advance it), Entregado / Cerrado → Entregado, an awarded trip later Cancelado → Adjudicado.
No log rows are written for the backfill. Fresh installs have no trips."""

import frappe

DESDE_STATUS = {
	"Asignado": "Adjudicado",
	"En Transito": "En camino a recolección",
	"Entregado": "Entregado",
	"Cerrado": "Entregado",
}


def execute():
	for v in frappe.get_all(
		"Viaje",
		filters={"cotizacion_aceptada": ["is", "set"], "estado_operativo": ["in", ["", None]]},
		fields=["name", "status"],
	):
		estado = DESDE_STATUS.get(v.status, "Adjudicado")
		frappe.db.set_value("Viaje", v.name, "estado_operativo", estado, update_modified=False)
