# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from enfa_marketplace.rates import costo_km_variable


class TipodeUnidad(Document):
	def validate(self):
		if flt(self.precio_diesel) and not flt(self.rendimiento_km_l):
			frappe.throw(_("Capture el Rendimiento (km/L) para calcular el costo de diésel."))
		self.costo_km_variable = costo_km_variable(self)
