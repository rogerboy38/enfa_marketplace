"""Viaje financial pipeline (instructions-26121901, part 2) on standard ERPNext documents: Sales Invoice, Purchase
Invoice, Payment Entry / Journal Entry. Nothing is invoiced here; the invoices link to the trip by custom_viaje.

Rule: Viaje.estado_financiero_cliente / estado_financiero_transportista are DERIVED, never set by hand. They are
recomputed from the trip's submitted invoices every time one of them, or a payment against one, is submitted or
cancelled. So a cancellation reverts the state by itself:
- cliente: no submitted Sales Invoice → Pendiente de factura; all of them with outstanding 0 → Pagado; else Facturado.
  The platform's commission invoice (custom_tipo_factura = Comision Plataforma, billed to the carrier) and credit
  notes are not customer invoices and are left out.
- transportista: all submitted Purchase Invoices with outstanding 0 (and at least one) → Liquidado; else
  Pendiente de liquidación.
Not covered by a hook: Payment Reconciliation / unreconcile, which update outstanding without a document event; the
next submit or cancel on the trip, or recalcular(viaje), brings the state up to date.

Guards: a customer Sales Invoice is submitted only once the trip is Entregado (unless Configuracion Plataforma
permits invoicing before delivery); a Purchase Invoice needs an awarded trip, the awarded carrier as supplier, and an
Entregado trip to be submitted. Drafts are allowed, so the accountant can prepare them.
"""

import frappe
from frappe import _
from frappe.utils import flt

from enfa_marketplace import comisiones

CLIENTE_PENDIENTE, CLIENTE_FACTURADO, CLIENTE_PAGADO = "Pendiente de factura", "Facturado", "Pagado"
TRANSPORTISTA_PENDIENTE, TRANSPORTISTA_LIQUIDADO = "Pendiente de liquidación", "Liquidado"
ENTREGADO = "Entregado"


def _saldadas(facturas):
	return all(flt(f.outstanding_amount) <= 0 for f in facturas)


def recalcular(viaje):
	"""Recompute both financial states of a trip from its submitted invoices; writes only what changed."""
	if not viaje or not frappe.db.exists("Viaje", viaje):
		return
	ventas = [
		f
		for f in frappe.get_all(
			"Sales Invoice",
			filters={"custom_viaje": viaje, "docstatus": 1, "is_return": 0},
			fields=["name", "outstanding_amount", "custom_tipo_factura"],
		)
		if f.custom_tipo_factura != comisiones.TIPO_FACTURA_COMISION
	]
	compras = frappe.get_all(
		"Purchase Invoice",
		filters={"custom_viaje": viaje, "docstatus": 1, "is_return": 0},
		fields=["name", "outstanding_amount"],
	)
	nuevo = {
		"estado_financiero_cliente": (
			CLIENTE_PENDIENTE if not ventas else CLIENTE_PAGADO if _saldadas(ventas) else CLIENTE_FACTURADO
		),
		"estado_financiero_transportista": (
			TRANSPORTISTA_LIQUIDADO if compras and _saldadas(compras) else TRANSPORTISTA_PENDIENTE
		),
	}
	actual = frappe.db.get_value("Viaje", viaje, list(nuevo), as_dict=True)
	cambios = {k: v for k, v in nuevo.items() if actual.get(k) != v}
	if cambios:
		frappe.db.set_value("Viaje", viaje, cambios, update_modified=False)


def _viaje_entregado(viaje):
	return frappe.db.get_value("Viaje", viaje, "estado_operativo") == ENTREGADO


def _es_factura_cliente(doc):
	return doc.get("custom_viaje") and not doc.get("is_return") and (
		doc.get("custom_tipo_factura") != comisiones.TIPO_FACTURA_COMISION
	)


# Sales Invoice


def validar_envio_factura_venta(doc, method=None):
	"""before_submit: the customer is invoiced for a delivered trip only (configurable)."""
	if not _es_factura_cliente(doc) or comisiones.config().permitir_factura_antes_de_entrega:
		return
	if not _viaje_entregado(doc.custom_viaje):
		frappe.throw(
			_("El viaje {0} aún no está Entregado: no se puede enviar la factura al cliente.").format(doc.custom_viaje),
			title=_("Viaje no entregado"),
		)


# Purchase Invoice


def validar_factura_compra(doc, method=None):
	"""validate: only for an awarded trip, and only from the awarded carrier."""
	if not doc.get("custom_viaje") or doc.get("is_return"):
		return
	from enfa_marketplace.api.transportista import transportista_adjudicado

	adjudicado = transportista_adjudicado(doc.custom_viaje)
	if not adjudicado:
		frappe.throw(_("El viaje {0} no está adjudicado: no admite Factura de Compra.").format(doc.custom_viaje))
	if doc.supplier != adjudicado:
		frappe.throw(
			_("Solo el transportista adjudicado ({0}) puede facturar el viaje {1}.").format(adjudicado, doc.custom_viaje),
			title=_("Proveedor no adjudicado"),
		)


def validar_envio_factura_compra(doc, method=None):
	"""before_submit: the carrier's invoice is booked for a delivered trip only."""
	if doc.get("custom_viaje") and not doc.get("is_return") and not _viaje_entregado(doc.custom_viaje):
		frappe.throw(
			_("El viaje {0} aún no está Entregado: no se puede enviar la Factura de Compra.").format(doc.custom_viaje),
			title=_("Viaje no entregado"),
		)


# submit / cancel of invoices and payments


def al_cambiar_factura(doc, method=None):
	"""Sales / Purchase Invoice on_submit, on_cancel (a credit note recomputes the trip of its own custom_viaje)."""
	recalcular(doc.get("custom_viaje"))


def al_cambiar_pago(doc, method=None):
	"""Payment Entry / Journal Entry on_submit, on_cancel: recompute the trips of the invoices it pays."""
	if doc.doctype == "Payment Entry":
		refs = [(r.reference_doctype, r.reference_name) for r in doc.get("references") or []]
	else:
		refs = [(r.reference_type, r.reference_name) for r in doc.get("accounts") or []]
	viajes = set()
	for dt, name in refs:
		if dt in ("Sales Invoice", "Purchase Invoice") and name:
			viajes.add(frappe.db.get_value(dt, name, "custom_viaje"))
	for viaje in viajes - {None, ""}:
		recalcular(viaje)
