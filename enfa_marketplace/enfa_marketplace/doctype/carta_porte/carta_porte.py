# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

from enfa_marketplace import conductores


class CartaPorte(Document):
	def validate(self):
		self.validate_viaje_asignado()
		self.validate_fechas()
		self.validate_conductor()

	def validate_viaje_asignado(self):
		if not frappe.db.get_value("Viaje", self.viaje, "cotizacion_aceptada"):
			frappe.throw(_("El viaje {0} no tiene transportista asignado.").format(self.viaje))

	def validate_conductor(self):
		"""P7: the carta's driver defaults to the trip's and must match it when both are set."""
		conductores.validar_conductor_carta_porte(self)

	def validate_fechas(self):
		if not (self.carga_fecha and self.descarga_fecha):
			return
		carga = get_datetime(f"{self.carga_fecha} {self.carga_hora or '00:00:00'}")
		descarga = get_datetime(f"{self.descarga_fecha} {self.descarga_hora or '00:00:00'}")
		if descarga < carga:
			frappe.throw(_("La descarga no puede ser anterior a la carga."))
