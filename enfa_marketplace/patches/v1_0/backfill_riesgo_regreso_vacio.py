import frappe
from frappe.utils import flt


def execute():
	"""Riesgo de Retorno used to be a manual MXN amount; it is now computed from Riesgo de Regreso Vacío %.

	Back-fill the percentage on existing quotes from their saved amount. Raw SQL: riesgo_retorno,
	costo_distancia and casetas are no longer DocType fields (columns are kept by Frappe).
	"""
	needed = ("riesgo_regreso_vacio", "riesgo_retorno", "costo_distancia", "casetas")
	if not all(frappe.db.has_column("Cotizacion Flete", c) for c in needed):
		return
	rows = frappe.db.sql(
		"""select name, riesgo_retorno, costo_distancia, casetas from `tabCotizacion Flete`
		where riesgo_retorno > 0""",
		as_dict=True,
	)
	for r in rows:
		base = flt(r.costo_distancia) + flt(r.casetas)
		if base <= 0:
			continue
		pct = min(flt(r.riesgo_retorno) / base * 100, 100)
		frappe.db.sql(
			"update `tabCotizacion Flete` set riesgo_regreso_vacio = %s where name = %s", (pct, r.name)
		)
