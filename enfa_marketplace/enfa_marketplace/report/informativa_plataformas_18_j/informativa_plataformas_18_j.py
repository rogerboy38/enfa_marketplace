# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Monthly information return of a digital intermediation platform (LIVA art. 18-J fr. III, Spec v5 10.1).

One row per transporter: identification (RFC, CURP, regime, fiscal address, CLABE) and the Marketplace trips it
delivered in the period (status Entregado / Cerrado), with their total tarifa. The platform reports even though it
does not collect the price. Period date = fecha_entrega (else fecha_cierre, else the trip date).
The SAT layout of the export is pending the accountant (Spec 12); use Export (CSV / Excel) meanwhile.
"""

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, today

from enfa_marketplace.comisiones import TIER_MARKETPLACE


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.from_date:
		filters.from_date = get_first_day(add_months(today(), -1))
	if not filters.to_date:
		filters.to_date = get_last_day(filters.from_date)
	return columns(), datos(filters)


def columns():
	return [
		{"fieldname": "transportista", "label": _("Transportista"), "fieldtype": "Link", "options": "Supplier", "width": 160},
		{"fieldname": "nombre", "label": _("Nombre / Razón Social"), "fieldtype": "Data", "width": 200},
		{"fieldname": "tipo_persona", "label": _("Persona"), "fieldtype": "Data", "width": 80},
		{"fieldname": "rfc", "label": _("RFC"), "fieldtype": "Data", "width": 130},
		{"fieldname": "curp", "label": _("CURP"), "fieldtype": "Data", "width": 170},
		{"fieldname": "regimen_fiscal", "label": _("Régimen"), "fieldtype": "Data", "width": 80},
		{"fieldname": "domicilio_fiscal", "label": _("Domicilio Fiscal"), "fieldtype": "Data", "width": 260},
		{"fieldname": "codigo_postal", "label": _("C.P."), "fieldtype": "Data", "width": 70},
		{"fieldname": "clabe", "label": _("CLABE"), "fieldtype": "Data", "width": 170},
		{"fieldname": "viajes", "label": _("Viajes"), "fieldtype": "Int", "width": 70},
		{"fieldname": "total_tarifa", "label": _("Total Tarifas (sin IVA)"), "fieldtype": "Currency", "width": 150},
		{"fieldname": "total_comision", "label": _("Comisión Plataforma"), "fieldtype": "Currency", "width": 140},
		{"fieldname": "faltantes", "label": _("Datos Faltantes"), "fieldtype": "Data", "width": 160},
	]


def datos(filters):
	conditions = ["v.tier = %(tier)s", "v.status in ('Entregado', 'Cerrado')",
	              "coalesce(v.fecha_entrega, v.fecha_cierre, v.fecha) between %(from_date)s and %(to_date)s"]
	if filters.company:
		conditions.append("v.company = %(company)s")
	if filters.transportista:
		conditions.append("v.transportista = %(transportista)s")
	rows = frappe.db.sql(
		f"""select v.transportista, count(*) as viajes, sum(v.tarifa) as total_tarifa,
			sum(v.comision_monto) as total_comision
		from `tabViaje` v
		where {' and '.join(conditions)}
		group by v.transportista
		order by v.transportista""",
		dict(filters, tier=TIER_MARKETPLACE),
		as_dict=True,
	)
	for row in rows:
		sup = frappe.db.get_value(
			"Supplier", row.transportista,
			["supplier_name", "supplier_type", "tax_id", "custom_curp", "custom_regimen_fiscal", "custom_clabe"],
			as_dict=True,
		) or frappe._dict()
		direccion = direccion_fiscal(row.transportista)
		fisica = sup.supplier_type == "Individual"
		row.update(
			{
				"nombre": sup.supplier_name,
				"tipo_persona": _("Física") if fisica else _("Moral"),
				"rfc": sup.tax_id,
				"curp": sup.custom_curp,
				"regimen_fiscal": sup.custom_regimen_fiscal,
				"clabe": sup.custom_clabe,
				"domicilio_fiscal": direccion.texto,
				"codigo_postal": direccion.pincode,
			}
		)
		faltan = [label for label, ok in (("RFC", sup.tax_id), ("CURP", sup.custom_curp or not fisica),
		                                   (_("Domicilio"), direccion.texto)) if not ok]
		row.faltantes = ", ".join(faltan)
	return rows


def direccion_fiscal(transportista):
	"""The transporter's primary (else billing, else any) address."""
	rows = frappe.db.sql(
		"""select a.address_line1, a.address_line2, a.city, a.state, a.pincode, a.country
		from `tabAddress` a join `tabDynamic Link` dl on dl.parent = a.name and dl.parenttype = 'Address'
		where dl.link_doctype = 'Supplier' and dl.link_name = %s and a.disabled = 0
		order by a.is_primary_address desc, (a.address_type = 'Billing') desc, a.creation
		limit 1""",
		transportista,
		as_dict=True,
	)
	if not rows:
		return frappe._dict(texto=None, pincode=None)
	a = rows[0]
	partes = [a.address_line1, a.address_line2, a.city, a.state, a.pincode, a.country]
	return frappe._dict(texto=", ".join(p for p in partes if p), pincode=a.pincode)
