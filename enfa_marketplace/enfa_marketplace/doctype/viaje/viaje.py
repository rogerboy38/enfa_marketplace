# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class Viaje(Document):
	def validate(self):
		self.validate_ruta()
		self.validate_rating()

	def validate_ruta(self):
		if self.origen and self.destino and self.origen.strip().casefold() == self.destino.strip().casefold():
			frappe.throw(_("Origen y destino no pueden ser iguales."))

	def validate_rating(self):
		if self.rating and self.status != "Entregado":
			frappe.throw(_("Solo se puede calificar un viaje entregado."))
