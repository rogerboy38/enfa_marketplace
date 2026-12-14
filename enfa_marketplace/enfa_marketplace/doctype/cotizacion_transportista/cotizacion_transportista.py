# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from enfa_marketplace import comisiones
from enfa_marketplace.ordenes import crear_ordenes
from enfa_marketplace.portal import require_party

CAMPOS_BLOQUEADOS = ("viaje", "transportista", "vehiculo", "tarifa", "moneda", "precio_cliente")


class CotizacionTransportista(Document):
	def before_validate(self):
		if self.is_new() and frappe.flags.in_web_form:
			# portal: the carrier is always the logged-in user's Supplier, never a submitted value
			self.transportista = require_party("Supplier")

	def validate(self):
		self.validate_bloqueo()
		self.validate_vehiculo()
		if self.is_new():
			self.validate_viaje_abierto()
		if self.status == "Enviada":
			self.calcular_precio_cliente()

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

	def calcular_precio_cliente(self):
		"""v5: the platform adds no markup; the customer pays the transporter's tarifa. On a Marketplace trip the
		transporter also sees the platform fee at the current commission tier."""
		self.precio_cliente = flt(self.tarifa)
		tier = frappe.db.get_value("Viaje", self.viaje, "tier")
		self.comision_estimada = (
			comisiones.monto_comision(self.tarifa, comisiones.porcentaje_comision_vigente())
			if tier == comisiones.TIER_MARKETPLACE
			else 0
		)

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

		self.db_set("status", "Aceptada")
		otras = frappe.get_all(
			"Cotizacion Transportista",
			filters={"viaje": self.viaje, "status": "Enviada", "name": ["!=", self.name]},
			pluck="name",
		)
		for name in otras:
			frappe.db.set_value("Cotizacion Transportista", name, "status", "Rechazada")

		viaje.cotizacion_aceptada = self.name
		viaje.status = "Asignado"
		viaje.precio_cliente = flt(self.tarifa)
		modelo = frappe.db.get_value("Supplier", self.transportista, "custom_modelo_operacion")
		viaje.modelo_transportista = modelo if modelo in ("Transportista Propio", "Agente de Carga") else None
		if comisiones.tier_de_company(viaje.company) == comisiones.TIER_MARKETPLACE:
			# commission snapshot at acceptance (8.1 step 3): later tier changes never touch this trip
			viaje.comision_porcentaje = comisiones.porcentaje_comision_vigente()
			viaje.comision_monto = comisiones.monto_comision(self.tarifa, viaje.comision_porcentaje)
		viaje.flags.ignore_permissions = True
		viaje.flags.via_aceptar = True
		viaje.save()
		crear_ordenes(viaje, self)
		return self.aviso_precio(viaje.precio_estimado)
