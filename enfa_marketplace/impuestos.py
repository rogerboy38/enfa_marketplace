"""Taxes on marketplace documents (Spec v6, 4.2 F3, 8.3 and 9).

- Orders of a Viaje (Sales Order and Purchase Order) are always net, in every company: IVA and retentions exist
  only on invoices.
- Invoice templates come from the ENFA Tax Matrix of the invoice's Company, resolved by the business model of that
  Company (Company.custom_modelo_negocio):
  Marketplace: only the platform's commission invoice (rule "Factura de Comision"; fallback
  Configuracion Plataforma.plantilla_impuestos_comision). Marketplace freight is never invoiced by the platform:
  the transporter issues its own CFDI.
  Reseller: the Company's Sales Invoice to the customer ("Factura de Venta") and the transporter's Purchase
  Invoice to the Company ("Factura de Compra").
- No rule: the invoice keeps the taxes it has and gets custom_revision_fiscal = 1 for the accountant.
- Rules are applied once, when the invoice is created; later manual changes by the accountant are kept.

Rates live in the templates (data), never in code.
"""

import frappe
from frappe import _

from enfa_marketplace import comisiones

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
			_sin_impuestos(doc)
		return
	if not doc.is_new():
		return  # resolved once, on creation; the accountant's later changes stand
	if doc.get("custom_tipo_factura") == comisiones.TIPO_FACTURA_COMISION:
		_aplicar_regla(doc, "Factura de Comision", viaje, fallback=_plantilla_comision_config(doc.company))
	elif viaje and comisiones.modelo_negocio(doc.company) == comisiones.MODELO_RESELLER:
		_aplicar_regla(doc, "Factura de Venta", viaje)


def aplicar_impuestos_compra(doc, method=None):
	"""Purchase Order / Purchase Invoice before_validate (drafts only): Viaje orders net; a Reseller's Purchase
	Invoice gets its "Factura de Compra" rule."""
	if doc.docstatus != 0 or doc.get("is_return"):
		return
	viaje = viaje_de_compra(doc)
	if not viaje:
		return
	doc.custom_viaje = viaje
	if doc.doctype == "Purchase Order":
		_sin_impuestos(doc)
		return
	if doc.is_new() and comisiones.modelo_negocio(doc.company) == comisiones.MODELO_RESELLER:
		_aplicar_regla(doc, "Factura de Compra", viaje)


def viaje_de_compra(doc):
	if doc.get("custom_viaje"):
		return doc.custom_viaje
	for item in doc.get("items") or []:
		if item.get("purchase_order"):
			viaje = frappe.db.get_value("Purchase Order", item.purchase_order, "custom_viaje")
			if viaje:
				return viaje
	return None


def _sin_impuestos(doc):
	doc.taxes_and_charges = None
	doc.set("taxes", [])


def _plantilla_comision_config(company):
	template = frappe.db.get_single_value("Configuracion Plataforma", "plantilla_impuestos_comision")
	if template and frappe.db.get_value("Sales Taxes and Charges Template", template, "company") == company:
		return template
	return None


def llaves_de_viaje(viaje, cliente=None, transportista=None):
	"""Matrix keys of a trip: the customer and the transporter (regime + person type), the transporter's model.
	transportista overrides the trip's (a bid not yet accepted)."""
	v = frappe.db.get_value("Viaje", viaje, ["cliente", "transportista", "modelo_transportista"], as_dict=True) or {}
	v = frappe._dict(v)
	if transportista:
		v.transportista = transportista
		modelo = frappe.db.get_value("Supplier", transportista, "custom_modelo_operacion")
		v.modelo_transportista = modelo if modelo in ("Transportista Propio", "Agente de Carga") else None
	llaves = {"modelo_transportista": v.get("modelo_transportista")}
	cliente = cliente or v.get("cliente")
	if cliente:
		c = frappe.db.get_value("Customer", cliente, ["custom_regimen_fiscal", "customer_type"], as_dict=True) or {}
		llaves.update(customer_regimen=c.get("custom_regimen_fiscal"), customer_persona=_persona(c.get("customer_type")))
	if v.get("transportista"):
		s = frappe.db.get_value("Supplier", v["transportista"], ["custom_regimen_fiscal", "supplier_type"], as_dict=True) or {}
		llaves.update(carrier_regimen=s.get("custom_regimen_fiscal"), carrier_persona=_persona(s.get("supplier_type")))
	return llaves


def _persona(tipo):
	return {"Individual": "Fisica", "Company": "Moral"}.get(tipo)


def resolver_regla(company, aplica_a, llaves):
	"""The most specific active ENFA Tax Matrix row of the company for this invoice type, or None (Spec v6 9.3).

	Only rows of the company's current business model are read; a key with no value only matches a wildcard.
	Pure lookup, no side effects."""
	from enfa_marketplace.enfa_marketplace.doctype.enfa_tax_matrix.enfa_tax_matrix import COMODIN, LLAVES

	rows = frappe.get_all(
		"ENFA Tax Matrix",
		filters={"activo": 1, "company": company, "aplica_a": aplica_a, "modelo_negocio": comisiones.modelo_negocio(company)},
		fields=["name", "prioridad", "tax_template", "purchase_tax_template", "comision_enfa", *LLAVES],
	)
	candidatas = []
	for row in rows:
		especificas = 0
		for llave in LLAVES:
			valor = row.get(llave)
			if valor in COMODIN:
				continue
			if valor != llaves.get(llave):
				break
			especificas += 1
		else:
			candidatas.append((-especificas, row.prioridad or 0, row.name, row))
	return min(candidatas, key=lambda c: c[:3])[3] if candidatas else None


def _aplicar_regla(doc, aplica_a, viaje, fallback=None):
	cliente = doc.get("customer") if aplica_a == "Factura de Venta" else None
	regla = resolver_regla(doc.company, aplica_a, llaves_de_viaje(viaje, cliente) if viaje else {})
	doc.custom_regla_fiscal = regla.name if regla else None
	template = (regla.purchase_tax_template if aplica_a == "Factura de Compra" else regla.tax_template) if regla else fallback
	doc.custom_revision_fiscal = 0 if (regla or template) else 1
	if template:
		aplicar_plantilla(doc, template)


def aplicar_plantilla(doc, template):
	doctype = "Purchase Taxes and Charges Template" if doc.doctype in ("Purchase Invoice", "Purchase Order") else "Sales Taxes and Charges Template"
	if not template or frappe.db.get_value(doctype, template, "company") != doc.company:
		return
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	doc.taxes_and_charges = template
	doc.set("taxes", [])
	for row in get_taxes_and_charges(doctype, template):
		doc.append("taxes", row)
