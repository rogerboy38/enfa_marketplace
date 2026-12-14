"""Taxes on marketplace documents (Spec v5, 4.2 F3, 8.3 and 9).

- Orders of a Viaje are always net, in every company: IVA and retentions exist only on invoices.
- The platform's commission invoice gets Configuracion Plataforma.plantilla_impuestos_comision.
- Free-tier freight is never invoiced by the platform (the transporter issues its own CFDI).
- Tenant freight invoices will use the Tenant's ENFA Tax Matrix (9.3, not built yet).

Rates live in the templates (data), never in code.
"""

import frappe
from frappe import _

# retired in v5 (Spec 3): disabled by patch retirar_plantilla_autotransporte, never deleted
TEMPLATE_AUTOTRANSPORTE = "Autotransporte Terrestre MX"
TEMPLATE_COMISION = "Plataforma - IVA 16"
# (account_name, parent group, rate, description): the seed row of the commission template, editable afterwards
FILA_IVA_COMISION = ("IVA", "Duties and Taxes", 16, "IVA Traslado 16%")


def _group(company, suffix):
	name = frappe.db.get_value(
		"Account", {"company": company, "is_group": 1, "account_name": suffix}, "name"
	) or frappe.db.get_value(
		"Account", {"company": company, "is_group": 1, "name": ["like", f"%{suffix} - %"]}, "name"
	)
	if not name:
		frappe.throw(_("No se encontró el grupo de cuentas {0} en {1}.").format(suffix, company))
	return name


def _account(company, account_name, group_suffix):
	name = frappe.db.get_value("Account", {"company": company, "account_name": account_name, "is_group": 0}, "name")
	if name:
		return name
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": account_name,
				"parent_account": _group(company, group_suffix),
				"account_type": "Tax",
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def ensure_plantilla_comision(company):
	"""Seed template for the commission CFDI: IVA traslado 16 % (8.3; the accountant confirms). Idempotent."""
	existing = frappe.db.get_value("Sales Taxes and Charges Template", {"title": TEMPLATE_COMISION, "company": company})
	if existing:
		return existing
	account_name, group, rate, description = FILA_IVA_COMISION
	return (
		frappe.get_doc(
			{
				"doctype": "Sales Taxes and Charges Template",
				"title": TEMPLATE_COMISION,
				"company": company,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": _account(company, account_name, group),
						"rate": rate,
						"description": description,
					}
				],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def viaje_de_factura(doc):
	"""Viaje of a Sales Order / Invoice: its own custom_viaje, else the one on a linked Sales Order."""
	if doc.get("custom_viaje"):
		return doc.custom_viaje
	for item in doc.get("items") or []:
		if item.get("sales_order"):
			viaje = frappe.db.get_value("Sales Order", item.sales_order, "custom_viaje")
			if viaje:
				return viaje
	return None


def aplicar_impuestos(doc, method=None):
	"""Sales Order / Sales Invoice before_validate (drafts only)."""
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	viaje = viaje_de_factura(doc)
	if viaje:
		doc.custom_viaje = viaje
	if doc.doctype == "Sales Order":
		if viaje:  # net orders (F3), even when the company has a default tax template
			doc.taxes_and_charges = None
			doc.set("taxes", [])
		return
	if doc.get("custom_tipo_factura") == "Comision Plataforma" and not doc.taxes_and_charges:
		aplicar_plantilla(doc, frappe.db.get_single_value("Configuracion Plataforma", "plantilla_impuestos_comision"))


def aplicar_plantilla(doc, template):
	if not template or frappe.db.get_value("Sales Taxes and Charges Template", template, "company") != doc.company:
		return
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.taxes_and_charges = template
	doc.set("taxes", [])
	for row in get_taxes_and_charges("Sales Taxes and Charges Template", template):
		doc.append("taxes", row)
