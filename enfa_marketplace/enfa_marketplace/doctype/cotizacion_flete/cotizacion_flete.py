# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, today

ROUTES_API = "https://routes.googleapis.com/directions/v2:computeRoutes"


class CotizacionFlete(Document):
	def before_validate(self):
		self.set_defaults_from_settings()
		self.set_valores_tipo_de_unidad()

	def validate(self):
		self.calcular()
		self.validate_aceptada()

	def on_update(self):
		if self.status == "Aceptada" and not self.viaje:
			self.crear_viaje()

	def set_defaults_from_settings(self):
		if not self.costo_por_km:
			self.costo_por_km = flt(frappe.db.get_single_value("ENFA Settings", "costo_por_km_default"))
		if not self.costo_fijo_dia:
			self.costo_fijo_dia = flt(frappe.db.get_single_value("ENFA Settings", "costo_fijo_dia_default"))

	def set_valores_tipo_de_unidad(self):
		"""New doc: fill empty factor/margen from the unit. Unit changed later: refresh both (same as the form)."""
		if not self.tipo_de_unidad:
			return
		before = self.get_doc_before_save()
		cambio = bool(before) and before.tipo_de_unidad != self.tipo_de_unidad
		factor, margen = frappe.db.get_value(
			"Tipo de Unidad", self.tipo_de_unidad, ["factor_casetas", "margen_default"]
		)
		if cambio or not flt(self.factor_casetas):
			self.factor_casetas = factor
		if cambio or (self.is_new() and not flt(self.margen)):
			self.margen = margen

	def calcular(self):
		"""Costo = Km x Costo/Km + Casetas + Dias x Costo fijo/dia + Riesgo de retorno; Precio = Costo / (1 - Margen).

		Riesgo de retorno = Riesgo de Regreso Vacio % x (Costo por Distancia + Casetas): the expected cost of
		driving back empty. Fixed daily cost is not included because Dias already covers the round trip.
		"""
		if flt(self.margen) >= 100:
			frappe.throw(_("El margen debe ser menor a 100%."))
		if not 0 <= flt(self.riesgo_regreso_vacio) <= 100:
			frappe.throw(_("El Riesgo de Regreso Vacío debe estar entre 0% y 100%."))
		self.casetas = flt(self.casetas_base) * flt(self.factor_casetas or 1)
		self.costo_distancia = flt(self.distancia_km) * flt(self.costo_por_km)
		self.costo_dias = flt(self.dias) * flt(self.costo_fijo_dia)
		self.riesgo_retorno = flt(self.riesgo_regreso_vacio) / 100 * (self.costo_distancia + self.casetas)
		self.costo_total = self.costo_distancia + self.casetas + self.costo_dias + flt(self.riesgo_retorno)
		self.precio = self.costo_total / (1 - flt(self.margen) / 100)
		self.utilidad = self.precio - self.costo_total

	def validate_aceptada(self):
		before = self.get_doc_before_save()
		if before and before.status == "Aceptada" and self.status != "Aceptada" and self.viaje:
			frappe.throw(_("La cotización ya generó el viaje {0}; no puede cambiar de estado.").format(self.viaje))
		if self.status == "Aceptada" and flt(self.precio) <= 0:
			frappe.throw(_("No se puede aceptar una cotización con precio 0."))

	def crear_viaje(self):
		viaje = frappe.get_doc(
			{
				"doctype": "Viaje",
				"cliente": self.cliente,
				"fecha": self.fecha_viaje or self.fecha or today(),
				"status": "Abierto",
				"origen": self.origen,
				"destino": self.destino,
				"distancia_km": self.distancia_km,
				"tipo_de_unidad": self.tipo_de_unidad,
				"carga": self.carga,
				"cotizacion_flete": self.name,
			}
		).insert()
		self.db_set("viaje", viaje.name)
		frappe.msgprint(_("Viaje {0} creado.").format(frappe.bold(viaje.name)), alert=True)

	@frappe.whitelist()
	def calcular_ruta(self):
		"""Fill distancia_km, duracion_horas and casetas_base from Google Maps Routes API."""
		api_key = frappe.get_single("ENFA Settings").get_password("google_maps_api_key", raise_exception=False)
		if not api_key:
			frappe.throw(_("No hay Google Maps API key en ENFA Settings. Use captura Manual."))
		response = requests.post(
			ROUTES_API,
			headers={
				"X-Goog-Api-Key": api_key,
				"X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.travelAdvisory.tollInfo",
			},
			json={
				"origin": {"address": self.origen},
				"destination": {"address": self.destino},
				"travelMode": "DRIVE",
				"extraComputations": ["TOLLS"],
				"languageCode": "es-MX",
				"regionCode": "MX",
			},
			timeout=20,
		)
		if not response.ok:
			frappe.throw(_("Google Maps respondió {0}: {1}").format(response.status_code, response.text[:300]))
		routes = response.json().get("routes") or []
		if not routes:
			frappe.throw(_("Google Maps no encontró ruta entre {0} y {1}.").format(self.origen, self.destino))
		route = routes[0]
		self.fuente_ruta = "Google Maps"
		self.distancia_km = flt(route.get("distanceMeters")) / 1000
		self.duracion_horas = flt(str(route.get("duration", "0s")).rstrip("s")) / 3600
		precios = (route.get("travelAdvisory") or {}).get("tollInfo", {}).get("estimatedPrice") or []
		mxn = next((p for p in precios if p.get("currencyCode") == "MXN"), precios[0] if precios else None)
		self.casetas_base = flt(mxn.get("units")) + flt(mxn.get("nanos")) / 1e9 if mxn else 0
		self.calcular()
