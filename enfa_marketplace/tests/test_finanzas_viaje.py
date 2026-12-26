# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Viaje financial pipeline (instructions-26121901, part 2): states derived from the trip's standard Sales / Purchase
Invoices and their payments, cancellation reverts, delivery and supplier guards. Reseller trips (the Company sells
and buys the freight). Each test rolls back."""

import frappe

from enfa_marketplace.tests.test_modelo_negocio_v6 import BaseV6


class TestFinanzasViaje(BaseV6):
	def setUp(self):
		super().setUp()
		self.como_reseller()

	def viaje_reseller(self, entregar=True):
		viaje, gana, _ = self.viaje_aceptado()
		viaje = frappe.get_doc("Viaje", viaje.name)
		if entregar:
			viaje.estado_operativo = "Entregado"
			viaje.save()
		return viaje

	def estados(self, viaje):
		return frappe.db.get_value("Viaje", viaje, ["estado_financiero_cliente", "estado_financiero_transportista"])

	def factura_venta(self, viaje):
		from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

		so = frappe.get_doc("Sales Order", viaje.sales_order)
		so.submit()
		si = make_sales_invoice(so.name)
		si.insert()
		return si

	def factura_compra(self, viaje):
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice

		po = frappe.get_doc("Purchase Order", viaje.purchase_order)
		po.submit()
		pi = make_purchase_invoice(po.name)
		pi.bill_no = "TEST-FIN-1"
		return pi

	def pagar(self, dt, name):
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		pe = get_payment_entry(dt, name)
		pe.reference_no, pe.reference_date = "TEST-FIN", frappe.utils.today()
		pe.insert()
		pe.submit()
		return pe

	def test_venta_facturado_pagado_y_cancelacion_revierte(self):
		viaje = self.viaje_reseller()
		self.assertEqual(self.estados(viaje.name), ("Pendiente de factura", "Pendiente de liquidación"))
		si = self.factura_venta(viaje)
		self.assertEqual(self.estados(viaje.name)[0], "Pendiente de factura")  # a draft is not an invoice
		si.submit()
		self.assertEqual(self.estados(viaje.name)[0], "Facturado")
		pe = self.pagar("Sales Invoice", si.name)
		self.assertEqual(self.estados(viaje.name)[0], "Pagado")
		pe.cancel()
		self.assertEqual(self.estados(viaje.name)[0], "Facturado")
		si.reload()
		si.cancel()
		self.assertEqual(self.estados(viaje.name)[0], "Pendiente de factura")

	def test_compra_liquidacion_y_cancelacion(self):
		viaje = self.viaje_reseller()
		pi = self.factura_compra(viaje)
		pi.insert()
		pi.submit()
		self.assertEqual(self.estados(viaje.name)[1], "Pendiente de liquidación")
		pe = self.pagar("Purchase Invoice", pi.name)
		self.assertEqual(self.estados(viaje.name)[1], "Liquidado")
		pe.cancel()
		self.assertEqual(self.estados(viaje.name)[1], "Pendiente de liquidación")

	def test_factura_antes_de_entregado_rechazada(self):
		viaje = self.viaje_reseller(entregar=False)
		si = self.factura_venta(viaje)  # the draft is allowed
		self.assertRaisesRegex(frappe.ValidationError, "aún no está Entregado", si.submit)
		pi = self.factura_compra(viaje)
		pi.insert()
		self.assertRaisesRegex(frappe.ValidationError, "aún no está Entregado", pi.submit)
		# configurable for the customer invoice (pre-invoicing)
		frappe.db.set_single_value("Configuracion Plataforma", "permitir_factura_antes_de_entrega", 1)
		frappe.clear_document_cache("Configuracion Plataforma", "Configuracion Plataforma")
		si.reload()
		si.submit()
		self.assertEqual(self.estados(viaje.name)[0], "Facturado")

	def test_compra_solo_del_transportista_adjudicado(self):
		from enfa_marketplace.ordenes import item_servicio_flete

		viaje = self.viaje_reseller()  # t1 wins
		# a stand-alone invoice (not from the PO, whose own supplier check would fire first)
		pi = frappe.get_doc(
			{"doctype": "Purchase Invoice", "supplier": self.t2, "company": viaje.company, "bill_no": "TEST-FIN-2",
			 "currency": viaje.moneda, "custom_viaje": viaje.name,
			 "items": [{"item_code": item_servicio_flete(), "qty": 1, "rate": 1000}]}
		)
		self.assertRaisesRegex(frappe.ValidationError, "transportista adjudicado", pi.insert)
		pi.supplier = self.t1
		pi.insert()  # the awarded carrier may invoice without the PO too

	def test_compra_requiere_viaje_adjudicado(self):
		abierto = self.crear_viaje()
		viaje = self.viaje_reseller()
		pi = self.factura_compra(viaje)
		pi.custom_viaje = abierto.name
		self.assertRaisesRegex(frappe.ValidationError, "no está adjudicado", pi.insert)

	def test_factura_comision_no_cuenta_como_factura_cliente(self):
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", "Marketplace")
		frappe.db.set_single_value("Configuracion Plataforma", "momento_factura_comision", "Al aceptar")
		frappe.clear_document_cache("Configuracion Plataforma", "Configuracion Plataforma")
		viaje, _, _ = self.viaje_aceptado(20000)  # commission invoice submitted at acceptance, before delivery
		self.assertEqual(frappe.db.get_value("Sales Invoice", viaje.factura_comision, "docstatus"), 1)
		self.assertEqual(self.estados(viaje.name)[0], "Pendiente de factura")
