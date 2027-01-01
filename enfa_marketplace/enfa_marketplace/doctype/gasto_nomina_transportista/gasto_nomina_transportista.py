# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Payroll part of a carrier's fixed monthly costs (Ruling 5, instructions-26123010): Salario and IMSS base live here,
apart from Supplier.custom_gastos_fijos, so that the Operaciones role (read on Supplier) never reads a salary. The only
DocType permission is System Manager; the carrier captures its own rows through api.gastos (ignore_permissions)."""

import frappe
from frappe import _
from frappe.model.document import Document


class GastoNominaTransportista(Document):
	def validate(self):
		from enfa_marketplace import gastos

		if self.concepto not in gastos.CONCEPTOS_NOMINA:
			frappe.throw(_("Concepto de nómina no válido: {0}.").format(self.concepto or "—"))
		self.importe_mensual = gastos.importe_valido(self.importe_mensual, "importe mensual") or 0
