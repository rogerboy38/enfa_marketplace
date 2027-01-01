# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from enfa_marketplace import comisiones


class ConfiguracionPlataforma(Document):
	@property
	def transportistas_activos(self):
		return comisiones.transportistas_activos(self.grupo_transportistas)

	@property
	def porcentaje_comision_vigente(self):
		return comisiones.porcentaje_por_tramo(self, self.transportistas_activos)

	def validate(self):
		self.validate_tramos()
		self.validate_cuentas()

	def validate_tramos(self):
		"""Each tier is [desde, hasta] (hasta 0 = no upper limit); tiers may not overlap; 0 <= % <= 100."""
		for value in [self.porcentaje_comision, self.porcentaje_comision_tenant_default] + [
			t.porcentaje_comision for t in self.tramos_comision
		]:
			if not 0 <= flt(value) <= 100:
				frappe.throw(_("Los porcentajes de comisión deben estar entre 0 y 100."))
		rangos = []
		for t in self.tramos_comision:
			desde, hasta = cint(t.desde_usuarios), cint(t.hasta_usuarios) or float("inf")
			if desde < 1 or hasta < desde:
				frappe.throw(_("Fila {0}: el rango de transportistas no es válido.").format(t.idx))
			for otro_desde, otro_hasta, idx in rangos:
				if desde <= otro_hasta and otro_desde <= hasta:
					frappe.throw(_("Los tramos de las filas {0} y {1} se traslapan.").format(idx, t.idx))
			rangos.append((desde, hasta, t.idx))

	def validate_cuentas(self):
		if self.cuenta_comision:
			cuenta = frappe.db.get_value(
				"Account", self.cuenta_comision, ["company", "root_type", "is_group"], as_dict=True
			)
			if cuenta.company != self.company_plataforma or cuenta.root_type != "Income" or cuenta.is_group:
				frappe.throw(_("La cuenta de comisión debe ser una cuenta de ingresos (no grupo) de {0}.").format(
					self.company_plataforma))
		if self.plantilla_impuestos_comision and frappe.db.get_value(
			"Sales Taxes and Charges Template", self.plantilla_impuestos_comision, "company"
		) != self.company_plataforma:
			frappe.throw(_("La plantilla de impuestos de comisión debe pertenecer a {0}.").format(self.company_plataforma))
