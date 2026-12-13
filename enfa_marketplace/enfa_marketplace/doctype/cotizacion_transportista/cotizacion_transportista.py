# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class CotizacionTransportista(Document):
	def validate(self):
		self.validate_vehiculo()
		if self.is_new():
			self.validate_viaje_abierto()

	def validate_vehiculo(self):
		propietario = frappe.db.get_value("Vehicle", self.vehiculo, "custom_transportista")
		if propietario != self.transportista:
			frappe.throw(
				_("El vehículo {0} no pertenece al transportista {1}.").format(self.vehiculo, self.transportista)
			)

	def validate_viaje_abierto(self):
		if frappe.db.get_value("Viaje", self.viaje, "status") != "Abierto":
			frappe.throw(_("Solo se puede cotizar un viaje en estado Abierto."))

	@frappe.whitelist()
	def aceptar(self):
		"""Accept this quote: assign it to the Viaje and reject the other open quotes."""
		self.check_permission("write")
		if self.status != "Enviada":
			frappe.throw(_("Solo se puede aceptar una cotización en estado Enviada."))

		viaje = frappe.get_doc("Viaje", self.viaje)
		if viaje.status != "Abierto":
			frappe.throw(_("El viaje {0} ya no está abierto.").format(viaje.name))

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
		viaje.save()
