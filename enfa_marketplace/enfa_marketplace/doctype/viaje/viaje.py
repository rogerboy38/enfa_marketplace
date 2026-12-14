# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from enfa_marketplace.portal import require_party


class Viaje(Document):
	def before_validate(self):
		if self.is_new() and frappe.flags.in_web_form:
			# portal request: the customer is always the logged-in user's Customer, open for carrier quotes
			self.cliente = require_party("Customer")
			self.status = "Abierto"
		if not self.company:
			self.company = frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
				"Global Defaults", "default_company"
			)

	def validate(self):
		self.validate_ruta()
		self.validate_rating()
		self.validate_asignacion()

	def validate_ruta(self):
		if self.origen and self.destino and self.origen.strip().casefold() == self.destino.strip().casefold():
			frappe.throw(_("Origen y destino no pueden ser iguales."))

	def validate_rating(self):
		if self.rating and self.status != "Entregado":
			frappe.throw(_("Solo se puede calificar un viaje entregado."))

	def validate_asignacion(self):
		"""The accepted quote (and with it the price) changes only through Cotizacion Transportista.aceptar()."""
		before = self.get_doc_before_save()
		if not before or self.flags.via_aceptar:
			return
		if (before.cotizacion_aceptada or "") != (self.cotizacion_aceptada or ""):
			frappe.throw(_("La cotización aceptada solo se asigna con «Aceptar cotización»."))
		if before.status == "Abierto" and self.status in ("Asignado", "En Transito", "Entregado"):
			if not self.cotizacion_aceptada:
				frappe.throw(_("Acepte una cotización de transportista antes de asignar el viaje."))
