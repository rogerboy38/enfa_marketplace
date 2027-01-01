# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, now_datetime

from enfa_marketplace import comisiones
from enfa_marketplace.ordenes import crear_ordenes
from enfa_marketplace.portal import transportista_por_vehiculo

CAMPOS_BLOQUEADOS = ("viaje", "transportista", "vehiculo", "tarifa", "moneda", "precio_cliente")


class CotizacionTransportista(Document):
	def before_validate(self):
		if self.is_new() and frappe.flags.in_web_form:
			# portal: the carrier is always the logged-in user's Supplier, never a submitted value; a user with several
			# carriers is placed by the vehicle it chose, which belongs to exactly one of them (instructions-26123102)
			self.transportista = transportista_por_vehiculo(self.vehiculo)

	def validate(self):
		self.validate_bloqueo()
		self.validate_vehiculo()
		if self.is_new():
			self.validate_viaje_abierto()
		self.validate_fecha_limite()
		if self.status == "Enviada":
			self.calcular_precio_cliente()

	def on_update(self):
		if self.status == "Enviada":
			# a bid on a published quote's trip: the customer's quote is now Cotizada (instructions-26121804)
			from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.cotizacion_flete import avanzar_por_viaje

			avanzar_por_viaje(self.viaje, "Cotizada")

	def validate_bloqueo(self):
		"""An accepted quote is the price of record: its commercial fields can no longer change."""
		before = self.get_doc_before_save()
		if not before or before.status != "Aceptada":
			return
		cambios = [f for f in CAMPOS_BLOQUEADOS if str(before.get(f) or "") != str(self.get(f) or "")]
		if cambios or self.status != "Aceptada":
			frappe.throw(_("La cotización aceptada está bloqueada; no se puede modificar."))

	def validate_vehiculo(self):
		propietario = frappe.db.get_value("Vehicle", self.vehiculo, "custom_transportista")
		if propietario != self.transportista:
			frappe.throw(
				_("El vehículo {0} no pertenece al transportista {1}.").format(self.vehiculo, self.transportista)
			)

	def validate_viaje_abierto(self):
		if frappe.db.get_value("Viaje", self.viaje, "status") != "Abierto":
			frappe.throw(_("Solo se puede cotizar un viaje en estado Abierto."))

	def validate_fecha_limite(self):
		"""After the trip's bid deadline no new bids and no price or vehicle changes (Spec v6 K2). The customer can
		still accept a bid already sent."""
		if self.status != "Enviada":
			return
		before = self.get_doc_before_save()
		if before and before.tarifa == self.tarifa and before.vehiculo == self.vehiculo:
			return
		limite = frappe.db.get_value("Viaje", self.viaje, "fecha_limite_cotizacion")
		if limite and get_datetime(limite) <= now_datetime():
			frappe.throw(
				_("Las cotizaciones del viaje {0} cerraron el {1}.").format(
					self.viaje, frappe.format_value(limite, {"fieldtype": "Datetime"})
				),
				title=_("Cotizaciones cerradas"),
			)

	def calcular_precio_cliente(self):
		"""precio_cliente by the business model of the trip's Company (Spec v6 4.4):
		Marketplace: no markup, the customer pays the transporter's tarifa; the transporter also sees the
		platform fee at the current commission tier.
		Reseller: the Company's own price: the trip's accepted, submitted Cotizacion Flete, else the trip's
		precio_estimado, else tarifa / (1 - unit margin). No platform fee on the trip."""
		viaje = frappe.db.get_value(
			"Viaje", self.viaje, ["tier", "cotizacion_flete", "precio_estimado", "tipo_de_unidad"], as_dict=True
		) or frappe._dict()
		if viaje.tier == comisiones.TIER_RESELLER:
			self.precio_cliente = precio_reseller(viaje, self.tarifa)
			self.comision_estimada = 0
			return
		self.precio_cliente = flt(self.tarifa)
		porcentaje = comisiones.porcentaje_comision_viaje(self.viaje, self.transportista)
		self.comision_estimada = comisiones.monto_comision(self.tarifa, porcentaje)

	def aviso_precio(self, precio_estimado):
		"""Price guard (4.4): informational note when the bid is well above the estimate; never blocks."""
		umbral = flt(frappe.db.get_single_value("ENFA Settings", "umbral_aviso_precio"))
		if flt(precio_estimado) > 0 and umbral and flt(self.tarifa) > flt(precio_estimado) * (1 + umbral / 100):
			return _("Esta oferta es {0} % mayor que el precio estimado.").format(
				round((flt(self.tarifa) / flt(precio_estimado) - 1) * 100)
			)

	@frappe.whitelist()
	def aceptar(self):
		"""Accept this bid: assign the Viaje, reject the other open bids, create the platform documents (8.1).
		Returns the price-guard note, if any."""
		if not self.flags.ignore_permissions:
			self.check_permission("write")

		# lock the trip row (SELECT ... FOR UPDATE) so two simultaneous acceptances serialize;
		# the second one waits, then sees the trip is no longer Abierto
		viaje = frappe.get_doc("Viaje", self.viaje, for_update=True)
		if viaje.status != "Abierto":
			frappe.throw(_("El viaje {0} ya no está abierto.").format(viaje.name))
		if frappe.db.get_value(self.doctype, self.name, "status", for_update=True) != "Enviada":
			frappe.throw(_("Solo se puede aceptar una cotización en estado Enviada."))

		# the trip's business model is fixed here: re-read it from the Company (it may have changed since the trip
		# was opened), then recompute the price of record under the lock
		tier = comisiones.tier_de_company(viaje.company)
		if viaje.tier != tier:
			viaje.tier = tier
			viaje.db_set("tier", tier)
		self.calcular_precio_cliente()
		self.db_set({"status": "Aceptada", "precio_cliente": self.precio_cliente, "comision_estimada": self.comision_estimada})
		otras = frappe.get_all(
			"Cotizacion Transportista",
			filters={"viaje": self.viaje, "status": "Enviada", "name": ["!=", self.name]},
			pluck="name",
		)
		for name in otras:
			frappe.db.set_value("Cotizacion Transportista", name, "status", "Rechazada")

		viaje.cotizacion_aceptada = self.name
		viaje.status = "Asignado"
		viaje.precio_cliente = flt(self.precio_cliente)
		modelo = frappe.db.get_value("Supplier", self.transportista, "custom_modelo_operacion")
		viaje.modelo_transportista = modelo if modelo in ("Transportista Propio", "Agente de Carga") else None
		if viaje.tier == comisiones.TIER_MARKETPLACE:
			# commission snapshot at acceptance (8.1 step 3): later tier changes never touch this trip
			viaje.comision_porcentaje = comisiones.porcentaje_comision_viaje(viaje.name, self.transportista)
			viaje.comision_monto = comisiones.monto_comision(self.tarifa, viaje.comision_porcentaje)
		viaje.flags.ignore_permissions = True
		viaje.flags.via_aceptar = True
		viaje.save()
		crear_ordenes(viaje, self)
		# the customer accepted this bid: only now is the trip's quote Aceptada (instructions-26121804)
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.cotizacion_flete import avanzar_por_viaje

		avanzar_por_viaje(viaje.name, "Aceptada")
		if viaje.tier == comisiones.TIER_RESELLER:
			self.alerta_margen(viaje)
			return None  # the customer never sees how the carrier's tarifa compares (Spec v6 6.4)
		return self.aviso_precio(viaje.precio_estimado)

	def alerta_margen(self, viaje):
		"""Reseller margin guard (Spec v6 4.4): zero or negative margin is recorded on the Viaje timeline for staff;
		never shown to the customer and never blocks."""
		margen = flt(self.precio_cliente) - flt(self.tarifa)
		if margen <= 0:
			viaje.add_comment(
				"Comment",
				_("Alerta de margen: la tarifa del transportista ({0}) es mayor o igual al precio al cliente ({1}).").format(
					frappe.format_value(self.tarifa, {"fieldtype": "Currency"}),
					frappe.format_value(self.precio_cliente, {"fieldtype": "Currency"}),
				),
			)
		return margen


# quote states whose price is the one offered to the customer (Rechazada / Expirada are not)
ESTADOS_PRECIO_VIGENTE = ("Enviada", "Cotizada", "Aceptada")


def precio_reseller(viaje, tarifa):
	"""Reseller price priority (Spec v6 4.4): the trip's submitted Cotizacion Flete while its price stands (Enviada,
	Cotizada or Aceptada: bids now arrive before the customer accepts, instructions-26121804) > precio_estimado >
	tarifa / (1 - margin)."""
	if viaje.cotizacion_flete:
		flete = frappe.db.get_value(
			"Cotizacion Flete", viaje.cotizacion_flete, ["precio_sugerido", "estado", "docstatus"], as_dict=True
		)
		if flete and flete.docstatus == 1 and flete.estado in ESTADOS_PRECIO_VIGENTE and flt(flete.precio_sugerido) > 0:
			return flt(flete.precio_sugerido)
	if flt(viaje.precio_estimado) > 0:
		return flt(viaje.precio_estimado)
	margen = flt(frappe.db.get_value("Tipo de Unidad", viaje.tipo_de_unidad, "margen_default")) if viaje.tipo_de_unidad else 0
	margen = margen if 0 <= margen < 100 else 0
	return round(flt(tarifa) / (1 - margen / 100), 2)
