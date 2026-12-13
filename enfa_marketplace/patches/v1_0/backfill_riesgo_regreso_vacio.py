import frappe
from frappe.utils import flt


def execute():
	"""Riesgo de Retorno used to be a manual MXN amount; it is now computed from Riesgo de Regreso Vacío %.

	Back-fill the percentage on existing quotes so their saved amount (and price) do not change on the next save.
	"""
	if not frappe.db.has_column("Cotizacion Flete", "riesgo_regreso_vacio"):
		return
	rows = frappe.get_all(
		"Cotizacion Flete",
		filters={"riesgo_retorno": [">", 0]},
		fields=["name", "riesgo_retorno", "riesgo_regreso_vacio", "costo_distancia", "casetas"],
	)
	for r in rows:
		if flt(r.riesgo_regreso_vacio):
			continue
		base = flt(r.costo_distancia) + flt(r.casetas)
		if base <= 0:
			continue
		pct = min(flt(r.riesgo_retorno) / base * 100, 100)
		frappe.db.set_value("Cotizacion Flete", r.name, "riesgo_regreso_vacio", pct, update_modified=False)
