# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase


def _doc(**kw):
	values = {
		"doctype": "Cotizacion Flete",
		"distancia_km": 2586.8,
		"costo_por_km": 12.5,
		"casetas_base": 7025,
		"factor_casetas": 1,
		"dias": 3,
		"costo_fijo_dia": 3500,
		"margen": 25,
		"riesgo_regreso_vacio": 60,
	}
	values.update(kw)
	return frappe.get_doc(values)


class TestCotizacionFlete(IntegrationTestCase):
	def test_riesgo_pct_drives_amount(self):
		doc = _doc()
		doc.calcular()
		self.assertAlmostEqual(doc.riesgo_retorno, 23616, places=2)
		self.assertAlmostEqual(doc.costo_total, 73476, places=2)
		self.assertAlmostEqual(doc.precio, 97968, places=2)

	def test_riesgo_bounds(self):
		for pct, riesgo in ((0, 0), (100, 39360)):
			doc = _doc(riesgo_regreso_vacio=pct)
			doc.calcular()
			self.assertAlmostEqual(doc.riesgo_retorno, riesgo, places=2)

	def test_riesgo_out_of_range(self):
		doc = _doc(riesgo_regreso_vacio=120)
		self.assertRaises(frappe.ValidationError, doc.calcular)
