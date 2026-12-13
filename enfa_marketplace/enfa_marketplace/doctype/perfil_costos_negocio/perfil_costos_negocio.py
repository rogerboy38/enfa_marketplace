# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import flt


class PerfilCostosNegocio(Document):
	def validate(self):
		self.overhead_mensual_total = sum(flt(row.importe_mensual) for row in self.lineas)
		self.overhead_unidad_mes = self.overhead_mensual_total / max(self.unidades_activas or 0, 1)
