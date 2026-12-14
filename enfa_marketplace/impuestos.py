"""Mexican freight taxes: 'Autotransporte Terrestre MX' sales template, applied to Sales Invoices of a Viaje
(and to Sales Orders only when ENFA Settings.impuestos_en_orden_de_venta is on; off by default because the
retentions happen at invoicing).

Rows (all On Net Total): IVA traslado +16 %, Retención IVA autotransporte -4 %, Retención ISR -4 %.
Total = Subtotal + IVA - Ret. IVA - Ret. ISR. Rates live in the template (data), not in code; the accountant can edit them.
"""

import frappe
from frappe import _

TEMPLATE_TITLE = "Autotransporte Terrestre MX"

# (account_name, parent group suffix, rate, description)
ROWS = [
	("IVA", "Duties and Taxes", 16, "IVA Traslado 16%"),
	("IVA Retenido Autotransporte", "Tax Assets", -4, "Retención IVA 4% (autotransporte)"),
	("ISR Retenido", "Tax Assets", -4, "Retención ISR 4%"),
]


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


def ensure_template_autotransporte(company):
	"""Create the tax accounts (if missing) and the sales template for the company; idempotent."""
	existing = frappe.db.get_value("Sales Taxes and Charges Template", {"title": TEMPLATE_TITLE, "company": company})
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Sales Taxes and Charges Template",
			"title": TEMPLATE_TITLE,
			"company": company,
			"taxes": [
				{
					"charge_type": "On Net Total",
					"account_head": _account(company, account_name, group),
					"rate": rate,
					"description": description,
				}
				for account_name, group, rate, description in ROWS
			],
		}
	).insert(ignore_permissions=True)
	return doc.name


def ensure_for_default_company():
	company = frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return
	template = ensure_template_autotransporte(company)
	if not frappe.db.get_single_value("ENFA Settings", "plantilla_impuestos_factura"):
		frappe.db.set_single_value("ENFA Settings", "plantilla_impuestos_factura", template)


def viaje_de_factura(doc):
	"""Viaje of a Sales Invoice: its own custom_viaje, else the one on a linked Sales Order."""
	if doc.get("custom_viaje"):
		return doc.custom_viaje
	for item in doc.get("items") or []:
		if item.get("sales_order"):
			viaje = frappe.db.get_value("Sales Order", item.sales_order, "custom_viaje")
			if viaje:
				return viaje
	return None


def aplicar_plantilla_viaje(doc, method=None):
	"""Sales Order / Sales Invoice before_validate: a draft for a Viaje gets the freight template unless one is chosen."""
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	viaje = viaje_de_factura(doc)
	if not viaje:
		return
	doc.custom_viaje = viaje
	if doc.taxes_and_charges:  # chosen by the user or copied from the Sales Order
		return
	if doc.doctype == "Sales Order" and not frappe.db.get_single_value("ENFA Settings", "impuestos_en_orden_de_venta"):
		return
	template = frappe.db.get_single_value("ENFA Settings", "plantilla_impuestos_factura")
	if not template or frappe.db.get_value("Sales Taxes and Charges Template", template, "company") != doc.company:
		template = frappe.db.get_value(
			"Sales Taxes and Charges Template", {"title": TEMPLATE_TITLE, "company": doc.company}
		)
	if not template:
		return
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.taxes_and_charges = template
	doc.set("taxes", [])
	for row in get_taxes_and_charges("Sales Taxes and Charges Template", template):
		doc.append("taxes", row)
