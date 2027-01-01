"""Route cache in estimacion.calcular_ruta (instructions-26122008): a repeated origen → destino is answered from
frappe.cache instead of billing Google Routes again. Providers are mocked; the places are test-only strings so no real
quote ever shares a cache entry with these tests. Run through the console runner (allow_tests is off on enfa-test)."""

import unittest
from unittest.mock import MagicMock, patch

import frappe
import requests

from enfa_marketplace import estimacion

ORIGEN = "_Test Origen Ruta, Qro."
DESTINO = "_Test Destino Ruta, CDMX"
LLAVE = "ENFA Settings"
DIA = 86400


def respuesta_google(distancia_m=219100, duracion_s=12852, casetas="431"):
	"""The Routes API answer _ruta_google parses (one route with an MXN toll estimate)."""
	respuesta = MagicMock()
	respuesta.raise_for_status.return_value = None
	respuesta.json.return_value = {
		"routes": [
			{
				"distanceMeters": distancia_m,
				"duration": f"{duracion_s}s",
				"travelAdvisory": {"tollInfo": {"estimatedPrice": [{"currencyCode": "MXN", "units": casetas, "nanos": 0}]}},
			}
		]
	}
	return respuesta


def ruta_osm():
	return frappe._dict(distancia_km=234.9, duracion_horas=3.57, casetas_api=0, incluye_casetas=False, fuente="OpenStreetMap (sin casetas)")


def ttl(llave):
	return frappe.cache.ttl(frappe.cache.make_key(llave))


class TestRutaCache(unittest.TestCase):
	def setUp(self):
		self.anterior = frappe.db.get_value("Singles", {"doctype": LLAVE, "field": "ruta_cache_dias"}, "value", order_by=None)
		self.fijar_dias(30)
		self.limpiar()

	def tearDown(self):
		self.limpiar()
		self.fijar_dias(estimacion.RUTA_CACHE_DIAS_DEFAULT if self.anterior in (None, "") else self.anterior)

	def fijar_dias(self, dias):
		frappe.db.set_single_value(LLAVE, "ruta_cache_dias", dias)
		frappe.clear_cache(doctype=LLAVE)

	def limpiar(self):
		for proveedor in ("google", "osm"):
			frappe.cache.delete_value(estimacion.llave_cache_ruta(proveedor, ORIGEN, DESTINO))

	def test_hit_evita_google(self):
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		) as post:
			primera = estimacion.calcular_ruta(ORIGEN, DESTINO)
			segunda = estimacion.calcular_ruta(ORIGEN, DESTINO)
		self.assertEqual(post.call_count, 1)
		self.assertEqual((primera.distancia_km, primera.casetas_api, primera.fuente), (219.1, 431, "Google Maps"))
		self.assertEqual(dict(primera), dict(segunda))
		self.assertTrue(frappe.cache.get_value(estimacion.llave_cache_ruta("google", ORIGEN, DESTINO), expires=True))

	def test_variantes_comparten_entrada(self):
		variantes = (
			("  _test ORIGEN ruta,   qro. ", "_TEST destino RUTA, cdmx"),
			("_Test Orígen Rutá, Qro.", "_Test Déstino Ruta, CDMX"),
		)
		for origen, destino in variantes:
			self.assertEqual(
				estimacion.llave_cache_ruta("google", origen, destino), estimacion.llave_cache_ruta("google", ORIGEN, DESTINO)
			)
		self.assertNotEqual(
			estimacion.llave_cache_ruta("google", DESTINO, ORIGEN), estimacion.llave_cache_ruta("google", ORIGEN, DESTINO)
		)
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		) as post:
			estimacion.calcular_ruta(ORIGEN, DESTINO)
			for origen, destino in variantes:
				self.assertEqual(estimacion.calcular_ruta(origen, destino).distancia_km, 219.1)
		self.assertEqual(post.call_count, 1)

	def test_ttl_desde_ajustes(self):
		self.fijar_dias(3)
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		):
			estimacion.calcular_ruta(ORIGEN, DESTINO)
		restante = ttl(estimacion.llave_cache_ruta("google", ORIGEN, DESTINO))
		self.assertTrue(3 * DIA - 10 < restante <= 3 * DIA, restante)

	def test_cero_desactiva(self):
		self.fijar_dias(0)
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		) as post:
			estimacion.calcular_ruta(ORIGEN, DESTINO)
			estimacion.calcular_ruta(ORIGEN, DESTINO)
		self.assertEqual(post.call_count, 2)
		self.assertIsNone(frappe.cache.get_value(estimacion.llave_cache_ruta("google", ORIGEN, DESTINO), expires=True))

	def test_fallos_no_se_guardan(self):
		llave = estimacion.llave_cache_ruta("google", ORIGEN, DESTINO)
		sin_ruta = respuesta_google()
		sin_ruta.json.return_value = {"routes": []}
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"):
			with patch("enfa_marketplace.estimacion.requests.post", side_effect=requests.Timeout()):
				self.assertRaises(requests.Timeout, estimacion.calcular_ruta, ORIGEN, DESTINO)
			self.assertIsNone(frappe.cache.get_value(llave, expires=True))
			with patch("enfa_marketplace.estimacion.requests.post", return_value=sin_ruta) as post:
				self.assertIsNone(estimacion.calcular_ruta(ORIGEN, DESTINO))
				self.assertIsNone(estimacion.calcular_ruta(ORIGEN, DESTINO))
			self.assertEqual(post.call_count, 2)
			self.assertIsNone(frappe.cache.get_value(llave, expires=True))
			with patch("enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()) as post:
				self.assertEqual(estimacion.calcular_ruta(ORIGEN, DESTINO).distancia_km, 219.1)
			self.assertEqual(post.call_count, 1)

	def test_osm_ttl_corto_y_no_sombrea_a_google(self):
		with patch("enfa_marketplace.estimacion.google_api_key", return_value=None), patch(
			"enfa_marketplace.estimacion._ruta_osm", return_value=ruta_osm()
		) as osm:
			primera = estimacion.calcular_ruta(ORIGEN, DESTINO)
			segunda = estimacion.calcular_ruta(ORIGEN, DESTINO)
		self.assertEqual(osm.call_count, 1)
		self.assertEqual((primera.fuente, segunda.distancia_km), ("OpenStreetMap (sin casetas)", 234.9))
		restante = ttl(estimacion.llave_cache_ruta("osm", ORIGEN, DESTINO))
		self.assertTrue(DIA - 10 < restante <= DIA, restante)
		self.assertIsNone(frappe.cache.get_value(estimacion.llave_cache_ruta("google", ORIGEN, DESTINO), expires=True))
		# a Google key configured later gets a real Google route, not the OSM entry
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		) as post:
			self.assertEqual(estimacion.calcular_ruta(ORIGEN, DESTINO).fuente, "Google Maps")
		self.assertEqual(post.call_count, 1)

	def test_osm_respeta_un_cache_mas_corto(self):
		self.fijar_dias(0)
		with patch("enfa_marketplace.estimacion.google_api_key", return_value=None), patch(
			"enfa_marketplace.estimacion._ruta_osm", return_value=ruta_osm()
		) as osm:
			estimacion.calcular_ruta(ORIGEN, DESTINO)
			estimacion.calcular_ruta(ORIGEN, DESTINO)
		self.assertEqual(osm.call_count, 2)

	def test_desk_calcular_ruta_usa_el_cache(self):
		doc = frappe.new_doc("Cotizacion Flete")
		doc.update({"origen": ORIGEN, "destino": DESTINO, "factor_casetas": 2.5, "margen_objetivo": 25, "riesgo_regreso_vacio": 60})
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=respuesta_google()
		) as post:
			doc.calcular_ruta()
			doc.calcular_ruta()
		self.assertEqual(post.call_count, 1)
		self.assertEqual((doc.fuente_ruta, doc.distancia_km, doc.casetas_ida_api, doc.casetas_ida), ("Google Maps", 219.1, 431, 1077.5))
		self.assertTrue(doc.dias_ida and doc.dias_regreso)

	def test_desk_sin_llave_y_sin_ruta(self):
		doc = frappe.new_doc("Cotizacion Flete")
		doc.update({"origen": ORIGEN, "destino": DESTINO})
		with patch("enfa_marketplace.estimacion.google_api_key", return_value=None):
			self.assertRaises(frappe.ValidationError, doc.calcular_ruta)
		sin_ruta = respuesta_google()
		sin_ruta.json.return_value = {"routes": []}
		with patch("enfa_marketplace.estimacion.google_api_key", return_value="llave-de-prueba"), patch(
			"enfa_marketplace.estimacion.requests.post", return_value=sin_ruta
		):
			self.assertRaises(frappe.ValidationError, doc.calcular_ruta)
