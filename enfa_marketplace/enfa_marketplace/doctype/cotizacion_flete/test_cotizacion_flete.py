# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests import IntegrationTestCase

# the pricing tests build their own documents; auto-generated ERPNext records (Customer -> Loyalty Program ->
# Payment Gateway...) are not needed and break on benches without the payments app
IGNORE_TEST_RECORD_DEPENDENCIES = ["Customer", "Company", "Viaje", "Tipo de Unidad", "Currency"]

def _doc(**kw):
	"""Spec 2.4 worked example: Camioneta 3.5 t, 300 km, 5 h, 10 h/day, 5 h maneuver, Cv 6.50, Cf 1,800,
	tolls 450, risk 60 %, margin 25 %."""
	values = {
		"doctype": "Cotizacion Flete",
		"distancia_km": 300,
		"duracion_horas": 5,
		"horas_operacion_dia": 10,
		"dias_maniobra": 0.5,
		"costo_km_variable": 6.5,
		"costo_dia_fijo": 1800,
		"casetas_ida": 450,
		"factor_casetas": 1,
		"riesgo_regreso_vacio": 60,
		"margen_objetivo": 25,
	}
	values.update(kw)
	return frappe.get_doc(values)


class TestCotizacionFlete(IntegrationTestCase):
	def test_spec_worked_example(self):
		doc = _doc()
		doc.calcular()
		self.assertAlmostEqual(doc.dias_ida, 0.5)
		self.assertAlmostEqual(doc.costo_ida, 2400)
		self.assertAlmostEqual(doc.costo_fijo_ida, 1800)
		self.assertAlmostEqual(doc.costo_regreso_completo, 3300)
		self.assertAlmostEqual(doc.costo_regreso_esperado, 1980)
		self.assertAlmostEqual(doc.costo_total, 6180)
		self.assertAlmostEqual(doc.precio_sugerido, 8240)

	def test_riesgo_bounds(self):
		for pct, costo, precio in ((0, 4200, 5600), (100, 7500, 10000)):
			doc = _doc(riesgo_regreso_vacio=pct)
			doc.calcular()
			self.assertAlmostEqual(doc.costo_total, costo)
			self.assertAlmostEqual(doc.precio_sugerido, precio)

	def test_riesgo_out_of_range(self):
		self.assertRaises(frappe.ValidationError, _doc(riesgo_regreso_vacio=120).calcular)

	def test_dias_override_kept(self):
		doc = _doc(dias_ida=2, dias_regreso=1)
		doc.calcular()
		self.assertAlmostEqual(doc.costo_fijo_ida, (2 + 0.5) * 1800)
		self.assertAlmostEqual(doc.costo_regreso_completo, 300 * 6.5 + 450 + 1 * 1800)

	def test_dias_regreso_minimo(self):
		"""ENFA Settings.dias_regreso_minimo: the return leg counts at least that many days (instructions-26122007);
		the outbound days win when they are longer, and a return typed on the quote is kept."""
		anterior = frappe.db.get_single_value("ENFA Settings", "dias_regreso_minimo")

		def fijar(minimo):
			frappe.db.set_single_value("ENFA Settings", "dias_regreso_minimo", minimo)
			frappe.clear_cache(doctype="ENFA Settings")

		try:
			for minimo, esperado in ((1, 1), (0.2, 0.5), (0, 0.5)):
				fijar(minimo)
				doc = _doc()
				doc.calcular()
				self.assertAlmostEqual(doc.dias_ida, 0.5)
				self.assertAlmostEqual(doc.dias_regreso, esperado)
				self.assertAlmostEqual(doc.costo_regreso_completo, 300 * 6.5 + 450 + esperado * 1800)
			fijar(1)
			doc = _doc(dias_regreso=0.3)
			doc.calcular()
			self.assertAlmostEqual(doc.dias_regreso, 0.3)
		finally:
			fijar(anterior or 0)
