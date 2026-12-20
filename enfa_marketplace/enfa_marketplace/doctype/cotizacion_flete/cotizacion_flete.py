# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
import requests
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, today

from enfa_marketplace.rates import resolver_tarifas

ROUTES_API = "https://routes.googleapis.com/directions/v2:computeRoutes"

# State machine (instructions-26121804): Borrador → (submit) Enviada → (first carrier bid) Cotizada → (the customer
# accepts a bid) Aceptada. Rechazada / Expirada end a quote that was not accepted. Aceptada and the end states are final.
TRANSICIONES = {
	"Enviada": ("Cotizada", "Aceptada", "Rechazada", "Expirada"),
	"Cotizada": ("Aceptada", "Rechazada", "Expirada"),
}
# what a trip event moves the quote to, and from which states (bid → Cotizada, award → Aceptada)
AVANCE_POR_VIAJE = {"Cotizada": ("Enviada",), "Aceptada": ("Cotizada",)}


def dias_regreso_minimo():
	"""Least number of days the return leg counts in a quote (ENFA Settings; 0 = same as the outbound days)."""
	return flt(frappe.db.get_single_value("ENFA Settings", "dias_regreso_minimo"))


class CotizacionFlete(Document):
	def before_validate(self):
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)
		self.set_valores_tipo_de_unidad()
		if self.docstatus == 0:
			self.set_tarifas()

	def validate(self):
		self.validate_estado()
		if self.docstatus == 0:
			self.calcular()

	def on_submit(self):
		self.db_set("estado", "Enviada")

	def before_update_after_submit(self):
		# validate() does not run on Update after Submit; estado changes happen here
		self.validate_estado()

	def on_update_after_submit(self):
		# a Desk quote with no trip yet: the customer accepted the price, so its Viaje opens now. A published quote
		# (publicar) already has its trip; there Aceptada comes from the customer accepting a carrier bid.
		if self.estado == "Aceptada" and not self.viaje:
			self.crear_viaje()

	@frappe.whitelist()
	def confirmar_aceptacion(self, bid_name=None):
		"""Desk fallback: staff record the customer's acceptance (e.g. by phone). Same path as the WhatsApp bot."""
		self.check_permission("write")
		return confirmar_aceptacion_cliente(self.name, bid_name)

	def publicar(self):
		"""Enviada → carriers: open the quote's Viaje (Abierto, fans out to carriers). The quote stays Enviada; the
		first bid moves it to Cotizada and the customer's acceptance of a bid to Aceptada (avanzar_por_viaje)."""
		if self.docstatus != 1 or self.estado != "Enviada":
			frappe.throw(_("Solo se publica una cotización Enviada."))
		if not self.viaje:
			self.crear_viaje()

	def set_tarifas(self):
		"""Snapshot rates from the cost profiles (spec 4.2) unless the user captures them manually."""
		self._velocidad = 60
		t = None if self.tarifas_manuales else resolver_tarifas(self.tipo_de_unidad, self.company)
		if not t:
			self.set_defaults_from_settings()
			return
		self.costo_km_variable = t.costo_km_variable
		self.costo_dia_fijo = t.costo_dia_fijo
		self.precio_diesel_usado = t.precio_diesel
		self.overhead_dia_usado = t.overhead_dia
		self.horas_operacion_dia = t.horas_operacion_dia
		self._velocidad = t.velocidad_promedio_kmh
		if not flt(self.dias_maniobra):
			self.dias_maniobra = t.horas_carga_descarga / t.horas_operacion_dia
		if not t.tiene_perfil_negocio:
			frappe.msgprint(
				_("No hay Perfil Costos Negocio para {0}: el Costo Día Fijo no incluye overhead.").format(self.company),
				indicator="orange",
				alert=True,
			)

	def set_defaults_from_settings(self):
		"""Manual rates (or unit without cost profile): fall back to ENFA Settings defaults."""
		if not self.costo_km_variable:
			self.costo_km_variable = flt(frappe.db.get_single_value("ENFA Settings", "costo_por_km_default"))
		if not self.costo_dia_fijo:
			self.costo_dia_fijo = flt(frappe.db.get_single_value("ENFA Settings", "costo_fijo_dia_default"))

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
		if cambio or (self.is_new() and not flt(self.margen_objetivo)):
			self.margen_objetivo = margen
		if cambio and flt(self.casetas_ida_api):
			self.casetas_ida = flt(self.casetas_ida_api) * flt(self.factor_casetas)

	def calcular_dias(self):
		"""Days default from duration / operating hours; values already set are user overrides. The return leg
		counts at least ENFA Settings.dias_regreso_minimo (instructions-26122007): on a short route the unit still
		loses the better part of a day finding a return load; 0 keeps the return equal to the outbound days."""
		horas_dia = flt(self.horas_operacion_dia) or 10
		if not flt(self.duracion_horas) and flt(self.distancia_km):
			self.duracion_horas = flt(self.distancia_km) / getattr(self, "_velocidad", 60)
		if not flt(self.dias_ida):
			self.dias_ida = flt(self.duracion_horas) / horas_dia
		if not flt(self.dias_regreso):
			self.dias_regreso = max(flt(self.dias_ida), dias_regreso_minimo())

	def calcular(self):
		"""Regreso completo = Km x Cv + Casetas + Dias regreso x Cf; esperado = Riesgo% x completo.
		Costo = Km x Cv + Casetas + (Dias ida + maniobra) x Cf + Regreso esperado; Precio = Costo / (1 - Margen)."""
		if flt(self.margen_objetivo) >= 100:
			frappe.throw(_("El margen debe ser menor a 100%."))
		if not 0 <= flt(self.riesgo_regreso_vacio) <= 100:
			frappe.throw(_("El Riesgo de Regreso Vacío debe estar entre 0% y 100%."))
		if self.casetas_ida is None or (flt(self.casetas_ida_api) and not flt(self.casetas_ida)):
			self.casetas_ida = flt(self.casetas_ida_api) * flt(self.factor_casetas or 1)
		self.calcular_dias()

		km_cv = flt(self.distancia_km) * flt(self.costo_km_variable)
		self.costo_ida = km_cv + flt(self.casetas_ida)
		self.costo_fijo_ida = (flt(self.dias_ida) + flt(self.dias_maniobra)) * flt(self.costo_dia_fijo)
		self.costo_regreso_completo = km_cv + flt(self.casetas_ida) + flt(self.dias_regreso) * flt(self.costo_dia_fijo)
		self.costo_regreso_esperado = flt(self.riesgo_regreso_vacio) / 100 * self.costo_regreso_completo
		self.costo_total = self.costo_ida + self.costo_fijo_ida + self.costo_regreso_esperado
		self.precio_sugerido = self.costo_total / (1 - flt(self.margen_objetivo) / 100)
		self.utilidad_estimada = self.precio_sugerido - self.costo_total

	def validate_estado(self):
		if self.docstatus == 0 and self.estado != "Borrador":
			frappe.throw(_("Una cotización sin enviar debe estar en Borrador; envíela (Submit) primero."))
		before = self.get_doc_before_save()
		if before and before.docstatus == 1 and before.estado != self.estado:
			if before.estado == "Aceptada" and self.viaje:
				frappe.throw(_("La cotización ya generó el viaje {0}; no puede cambiar de estado.").format(self.viaje))
			if self.estado not in TRANSICIONES.get(before.estado, ()):
				frappe.throw(_("Una cotización {0} no puede pasar a {1}.").format(_(before.estado), _(self.estado)))
		if self.estado == "Cotizada" and not self.viaje:
			frappe.throw(_("Solo una cotización publicada (con viaje) recibe ofertas de transportistas."))
		if self.estado == "Aceptada" and flt(self.precio_sugerido) <= 0:
			frappe.throw(_("No se puede aceptar una cotización con precio 0."))
		if self.estado == "Aceptada" and before and before.estado != "Aceptada" and self.viaje:
			# published quote: Aceptada only from Cotizada, through the customer's acceptance of a carrier bid
			# (confirmar_aceptacion_cliente / CotizacionTransportista.aceptar). Without a trip (Desk) Aceptada opens it.
			if before.estado != "Cotizada":
				frappe.throw(_("El viaje {0} aún no tiene ofertas de transportistas.").format(self.viaje))
			if not frappe.db.get_value("Viaje", self.viaje, "cotizacion_aceptada"):
				frappe.throw(_("El cliente debe aceptar una oferta de transportista del viaje {0}.").format(self.viaje))

	def crear_viaje(self):
		"""The accepted quote opens its Viaje. flags.valores_viaje adds trip fields the quote does not carry
		(e.g. peso_kg from the WhatsApp channel); flags.ignore_permissions also applies to the new Viaje."""
		if not self.cliente:
			frappe.throw(_("Asigne el cliente a la cotización {0} antes de crear el viaje.").format(self.name))
		viaje = frappe.get_doc(
			{
				"doctype": "Viaje",
				"cliente": self.cliente,
				"company": self.company,
				"fecha": self.fecha_viaje or self.fecha or today(),
				"status": "Abierto",
				"origen": self.origen,
				"destino": self.destino,
				"distancia_km": self.distancia_km,
				"tipo_de_unidad": self.tipo_de_unidad,
				"carga": self.carga,
				"cotizacion_flete": self.name,
				"precio_cotizado": self.precio_sugerido,
				"costo_cotizado": self.costo_total,
				**(self.flags.valores_viaje or {}),
			}
		).insert(ignore_permissions=bool(self.flags.ignore_permissions))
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
		self.casetas_ida_api = flt(mxn.get("units")) + flt(mxn.get("nanos")) / 1e9 if mxn else 0
		self.casetas_ida = self.casetas_ida_api * flt(self.factor_casetas or 1)
		self.dias_ida = self.dias_regreso = 0  # recompute from the new duration
		self.calcular()


def confirmar_aceptacion_cliente(cotizacion_flete, bid_name=None):
	"""The customer accepted an offer (instructions-26121805): Cotizada → Aceptada. Awards the trip through
	CotizacionTransportista.aceptar() (chosen bid Aceptada, the other open bids Rechazada, Viaje Asignado, orders),
	which also moves this quote to Aceptada. bid_name: the chosen Cotizacion Transportista; empty = the best open
	offer (cheapest precio_cliente, then earliest, as listar_cotizaciones shows them). Idempotent: confirming the
	already-accepted bid again returns the same result; another bid after the award is refused. Callers check that
	the customer may act on this quote (the WhatsApp endpoint, or Desk write permission)."""
	cf = frappe.get_doc("Cotizacion Flete", cotizacion_flete)
	if cf.docstatus != 1 or not cf.viaje:
		frappe.throw(_("La cotización {0} no está publicada a transportistas.").format(cf.name))
	aceptada = frappe.db.get_value("Viaje", cf.viaje, "cotizacion_aceptada")

	def resultado(cotizacion, aviso=None):
		return frappe._dict(cotizacion_flete=cf.name, estado=frappe.db.get_value(cf.doctype, cf.name, "estado"),
		                    viaje=cf.viaje, cotizacion=cotizacion, aviso=aviso)

	if cf.estado == "Aceptada":
		if aceptada and (not bid_name or bid_name == aceptada):
			return resultado(aceptada)
		frappe.throw(_("La cotización {0} ya fue aceptada con la oferta {1}.").format(cf.name, aceptada or "-"))
	if cf.estado != "Cotizada":
		frappe.throw(
			_("Solo se acepta una cotización Cotizada (con ofertas); {0} está {1}.").format(cf.name, _(cf.estado))
		)
	if bid_name:
		bid = frappe.db.get_value("Cotizacion Transportista", bid_name, ["viaje", "status"], as_dict=True)
		if not bid or bid.viaje != cf.viaje:
			frappe.throw(_("La oferta {0} no es del viaje {1}.").format(bid_name, cf.viaje))
	else:
		bid_name = frappe.db.get_value(
			"Cotizacion Transportista",
			{"viaje": cf.viaje, "status": "Enviada"},
			"name",
			order_by="precio_cliente asc, creation asc",
		)
		if not bid_name:
			frappe.throw(_("El viaje {0} no tiene ofertas abiertas.").format(cf.viaje))
	cot = frappe.get_doc("Cotizacion Transportista", bid_name)
	cot.flags.ignore_permissions = True
	aviso = cot.aceptar()  # refuses a bid that is not Enviada or a trip that is no longer Abierto
	return resultado(cot.name, aviso)


def avanzar_por_viaje(viaje, estado):
	"""Move the trip's quote to Cotizada (a carrier bid arrived) or Aceptada (the customer accepted a bid) when it is
	in a state that leads there; otherwise (Desk quote already Aceptada, ended, none) leave it as it is."""
	name = frappe.db.get_value("Viaje", viaje, "cotizacion_flete")
	if not name:
		return
	cf = frappe.get_doc("Cotizacion Flete", name)
	if cf.docstatus != 1 or cf.viaje != viaje or cf.estado not in AVANCE_POR_VIAJE[estado]:
		return
	cf.estado = estado
	cf.flags.ignore_permissions = True
	cf.save()


def expirar_cotizaciones():
	"""Daily: Enviada quotes past vigencia_hasta become Expirada. A published quote (with a trip) lives with its trip."""
	for name in frappe.get_all(
		"Cotizacion Flete",
		filters={"docstatus": 1, "estado": "Enviada", "vigencia_hasta": ["<", today()], "viaje": ["is", "not set"]},
		pluck="name",
	):
		frappe.db.set_value("Cotizacion Flete", name, "estado", "Expirada")
