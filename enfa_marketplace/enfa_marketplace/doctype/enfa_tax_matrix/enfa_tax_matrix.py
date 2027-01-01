# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""ENFA Tax Matrix (Spec v6, 9): per-Company rules that pick the tax template of an invoice. The resolver lives in
enfa_marketplace.impuestos.resolver_regla; rates live in the templates (DATA), never in code."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

COMODIN = ("*", "Cualquiera")
LLAVES = ("customer_regimen", "customer_persona", "carrier_regimen", "carrier_persona", "modelo_transportista")
# which invoice types each business model uses (Spec v6 9.1)
APLICA_POR_MODELO = {
	"Marketplace": ("Factura de Comision",),
	"Reseller": ("Factura de Venta", "Factura de Compra"),
}


class ENFATaxMatrix(Document):
	def validate(self):
		self.validate_modelo()
		self.validate_llaves()
		self.validate_plantillas()
		self.validate_comision()
		self.validate_duplicado()

	def validate_modelo(self):
		if self.aplica_a not in APLICA_POR_MODELO.get(self.modelo_negocio, ()):
			frappe.throw(
				_("Una regla {0} no aplica al modelo {1}: Marketplace solo usa Factura de Comision; Reseller usa Factura de Venta y Factura de Compra.").format(
					self.aplica_a, self.modelo_negocio
				)
			)

	def validate_llaves(self):
		if self.aplica_a != "Factura de Venta":
			# only the Reseller's Sales Invoice has the end customer as receiver
			self.customer_regimen, self.customer_persona = "*", "Cualquiera"

	def validate_plantillas(self):
		if self.aplica_a == "Factura de Compra":
			self.tax_template = None
			if not self.purchase_tax_template:
				frappe.throw(_("Indique la Plantilla de Impuestos (Compra)."))
			self._misma_empresa("Purchase Taxes and Charges Template", self.purchase_tax_template)
		else:
			self.purchase_tax_template = None
			if not self.tax_template:
				frappe.throw(_("Indique la Plantilla de Impuestos (Venta)."))
			self._misma_empresa("Sales Taxes and Charges Template", self.tax_template)

	def _misma_empresa(self, doctype, template):
		if frappe.db.get_value(doctype, template, "company") != self.company:
			frappe.throw(_("La plantilla {0} no pertenece a la empresa {1}.").format(template, self.company))

	def validate_comision(self):
		if self.aplica_a != "Factura de Comision":
			self.comision_enfa = 0
		if not 0 <= flt(self.comision_enfa) <= 100:
			frappe.throw(_("La comisión debe estar entre 0 y 100 %."))
		before = self.get_doc_before_save()
		if flt(self.comision_enfa) != flt(before.comision_enfa if before else 0):
			# the fee belongs to the platform, not to the Tenant's accountant
			frappe.only_for("System Manager")

	def validate_duplicado(self):
		if not self.activo:
			return
		filtros = {k: self.get(k) for k in ("company", "modelo_negocio", "aplica_a", *LLAVES)}
		filtros.update({"activo": 1, "prioridad": self.prioridad or 0, "name": ["!=", self.name or ""]})
		otra = frappe.db.get_value("ENFA Tax Matrix", filtros)
		if otra:
			frappe.throw(_("Ya existe la regla activa {0} con las mismas condiciones y prioridad.").format(otra))
