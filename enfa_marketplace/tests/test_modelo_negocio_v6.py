# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Spec v6: business model per Company (Company.custom_modelo_negocio = Marketplace / Reseller).

- Viaje.tier mirrors the Company's model and is fixed once a bid is accepted.
- Marketplace acceptance: tracking SO + commission invoice, no PO (covered in test_plataforma_v5).
- Reseller acceptance: real draft PO (tarifa) + real draft SO (precio_cliente), both net, no commission.
- The customer portal never shows the carrier's tarifa, in either model.
- ENFA Tax Matrix: per Company, resolved by the Company's model (commission rules for Marketplace; sales and
  purchase rules for Reseller), applied once when the invoice is created.

Each test creates its own records and rolls everything back.
"""

import frappe
from frappe.utils import flt

from enfa_marketplace import comisiones, impuestos
from enfa_marketplace.tests.test_plataforma_v5 import BaseV5


class BaseV6(BaseV5):
	def setUp(self):
		super().setUp()
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", comisiones.MODELO_MARKETPLACE)
		self.abbr = frappe.get_cached_value("Company", self.company, "abbr")

	def como_reseller(self):
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", comisiones.MODELO_RESELLER)

	def cuenta_impuesto(self, nombre, grupo_tipo="Liability"):
		existente = frappe.db.get_value("Account", {"company": self.company, "account_name": nombre, "is_group": 0})
		if existente:
			return existente
		padre = frappe.db.get_value(
			"Account", {"company": self.company, "is_group": 1, "root_type": grupo_tipo}, "name", order_by="lft desc"
		)
		return frappe.get_doc(
			{"doctype": "Account", "company": self.company, "account_name": nombre, "parent_account": padre,
			 "account_type": "Tax", "is_group": 0}
		).insert().name

	def plantilla_venta(self, titulo, filas):
		return frappe.get_doc(
			{"doctype": "Sales Taxes and Charges Template", "title": f"_Test v6 {titulo}", "company": self.company,
			 "taxes": [{"charge_type": "On Net Total", "account_head": self.cuenta_impuesto(cuenta), "rate": tasa,
			            "description": cuenta} for cuenta, tasa in filas]}
		).insert().name

	def plantilla_compra(self, titulo, filas):
		return frappe.get_doc(
			{"doctype": "Purchase Taxes and Charges Template", "title": f"_Test v6 {titulo}", "company": self.company,
			 "taxes": [{"category": "Total", "charge_type": "On Net Total", "add_deduct_tax": accion,
			            "account_head": self.cuenta_impuesto(cuenta, "Asset" if accion == "Add" else "Liability"),
			            "rate": tasa, "description": cuenta} for cuenta, tasa, accion in filas]}
		).insert().name

	def regla(self, **kw):
		data = {"doctype": "ENFA Tax Matrix", "company": self.company, "regla": "_Test v6", "activo": 1}
		data.update(kw)
		return frappe.get_doc(data).insert()


class TestModeloNegocioV6(BaseV6):
	def test_campo_company_y_default(self):
		meta = frappe.get_meta("Company")
		campo = meta.get_field("custom_modelo_negocio")
		self.assertEqual(campo.options.split("\n"), ["Marketplace", "Reseller"])
		self.assertEqual(campo.default, "Marketplace")
		self.assertEqual(comisiones.modelo_negocio(None), comisiones.MODELO_MARKETPLACE)

	def test_tier_sigue_a_la_empresa_y_se_fija_al_aceptar(self):
		abierto = self.crear_viaje()
		self.assertEqual(abierto.tier, comisiones.TIER_MARKETPLACE)
		viaje, _, _ = self.viaje_aceptado()
		self.como_reseller()
		# an open trip follows its Company; an accepted one keeps the model it was accepted under
		self.assertEqual(frappe.get_doc("Viaje", abierto.name).save().tier, comisiones.TIER_RESELLER)
		self.assertEqual(frappe.get_doc("Viaje", viaje.name).save().tier, comisiones.TIER_MARKETPLACE)

	def test_aceptar_reseller_crea_po_y_so_reales_netos(self):
		self.como_reseller()
		viaje = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje.name, "precio_estimado", 25000)
		gana = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		self.assertIsNone(gana.aceptar())  # no price note to the customer on Reseller trips
		viaje = frappe.get_doc("Viaje", viaje.name)
		gana.reload()

		self.assertEqual(viaje.tier, comisiones.TIER_RESELLER)
		self.assertEqual(flt(gana.precio_cliente), 25000)  # the reseller's price, not the carrier's tarifa
		self.assertEqual(flt(viaje.precio_cliente), 25000)
		self.assertEqual(flt(gana.comision_estimada), 0)
		self.assertFalse(viaje.factura_comision)
		self.assertFalse(viaje.comision_monto)

		so = frappe.get_doc("Sales Order", viaje.sales_order)
		self.assertEqual((so.docstatus, so.custom_orden_de_terceros, so.customer), (0, 0, self.cliente))
		self.assertEqual((flt(so.grand_total), len(so.taxes)), (25000, 0))
		po = frappe.get_doc("Purchase Order", viaje.purchase_order)
		self.assertEqual((po.docstatus, po.supplier, po.custom_viaje), (0, self.t1, viaje.name))
		self.assertEqual((flt(po.grand_total), len(po.taxes)), (20000, 0))

	def test_precio_reseller_sin_estimado_usa_margen(self):
		self.como_reseller()
		unidad = frappe.db.get_value("Tipo de Unidad", {"activo": 1}, ["name", "margen_default"], as_dict=True)
		viaje = self.crear_viaje(tipo_de_unidad=unidad.name)
		cot = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		margen = flt(unidad.margen_default)
		self.assertEqual(flt(cot.precio_cliente), round(20000 / (1 - margen / 100), 2))

	def test_alerta_de_margen_solo_en_bitacora(self):
		self.como_reseller()
		viaje = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje.name, "precio_estimado", 15000)
		self.ofertar(viaje.name, self.t1, self.v1, 20000).aceptar()
		comentarios = frappe.get_all(
			"Comment", filters={"reference_doctype": "Viaje", "reference_name": viaje.name, "comment_type": "Comment"},
			pluck="content",
		)
		self.assertTrue(any("Alerta de margen" in c for c in comentarios))

	def test_portal_nunca_muestra_tarifa_en_ambos_modelos(self):
		from enfa_marketplace.portal import viajes_del_cliente

		for modelo in comisiones.MODELOS_NEGOCIO:
			frappe.db.set_value("Company", self.company, "custom_modelo_negocio", modelo)
			viaje = self.crear_viaje()
			frappe.db.set_value("Viaje", viaje.name, "precio_estimado", 30000)
			self.ofertar(viaje.name, self.t1, self.v1, 20000)
			datos = [v for v in viajes_del_cliente(self.cliente) if v.name == viaje.name]
			ofertas = [c for v in datos for c in v.cotizaciones]
			for fila in datos + ofertas:
				self.assertNotIn("tarifa", fila)
				self.assertNotIn("comision_estimada", fila)
			esperado = 20000 if modelo == comisiones.MODELO_MARKETPLACE else 30000
			self.assertEqual([flt(c.precio_cliente) for c in ofertas], [esperado], modelo)

	def test_portal_transportista_sin_comision_en_reseller(self):
		from enfa_marketplace.portal import comision_para_tarifa

		viaje = self.crear_viaje()
		usuario = frappe.get_doc(
			{"doctype": "User", "email": "test.v6.transp@enfa.test", "first_name": "Test v6", "send_welcome_email": 0,
			 "user_type": "Website User", "roles": [{"role": "Supplier"}]}
		).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", self.t1)
		sup.append("portal_users", {"user": usuario.name})
		sup.save()
		frappe.set_user(usuario.name)
		try:
			# display off (the default, sandbox MVP): no fee data reaches the carrier at all
			self.assertEqual(comision_para_tarifa(20000, viaje.name), {"mostrar": False})
			frappe.set_user("Administrator")
			self.mostrar_comision()
			frappe.set_user(usuario.name)
			market = comision_para_tarifa(20000, viaje.name)
			frappe.set_user("Administrator")
			self.como_reseller()
			frappe.get_doc("Viaje", viaje.name).save()
			frappe.set_user(usuario.name)
			reseller = comision_para_tarifa(20000, viaje.name)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual((market["mostrar"], market["modelo"]), (True, "Marketplace"))
		self.assertTrue(market["comision"] > 0)
		self.assertEqual((reseller["modelo"], reseller["comision"], reseller["neto"]), ("Reseller", 0, 20000))


class TestTaxMatrixV6(BaseV6):
	def test_validaciones(self):
		venta = self.plantilla_venta("IVA 16", [("_Test v6 IVA", 16)])
		# a Reseller rule type on a Marketplace model is refused, and vice versa
		self.assertRaises(frappe.ValidationError, self.regla, modelo_negocio="Marketplace", aplica_a="Factura de Venta",
		                  tax_template=venta)
		self.assertRaises(frappe.ValidationError, self.regla, modelo_negocio="Reseller", aplica_a="Factura de Comision",
		                  tax_template=venta)
		# a purchase rule needs a purchase template
		self.assertRaises(frappe.ValidationError, self.regla, modelo_negocio="Reseller", aplica_a="Factura de Compra")
		# same keys and priority twice
		self.regla(modelo_negocio="Reseller", aplica_a="Factura de Venta", tax_template=venta)
		self.assertRaises(frappe.ValidationError, self.regla, modelo_negocio="Reseller", aplica_a="Factura de Venta",
		                  tax_template=venta)
		# commission rows ignore customer keys and require 0-100 %
		r = self.regla(modelo_negocio="Marketplace", aplica_a="Factura de Comision", tax_template=venta,
		               customer_regimen="601", comision_enfa=3)
		self.assertEqual(r.customer_regimen, "*")
		self.assertRaises(frappe.ValidationError, self.regla, modelo_negocio="Marketplace",
		                  aplica_a="Factura de Comision", tax_template=venta, prioridad=1, comision_enfa=150)

	def test_resolver_especificidad_prioridad_y_modelo(self):
		self.como_reseller()
		general = self.plantilla_venta("IVA 16", [("_Test v6 IVA", 16)])
		moral = self.plantilla_venta("IVA 16 Ret 4", [("_Test v6 IVA", 16), ("_Test v6 Ret IVA", -4)])
		self.regla(modelo_negocio="Reseller", aplica_a="Factura de Venta", tax_template=general, regla="general")
		esp = self.regla(modelo_negocio="Reseller", aplica_a="Factura de Venta", tax_template=moral,
		                 customer_persona="Moral", regla="moral")
		llaves = {"customer_persona": "Moral", "customer_regimen": "601"}
		self.assertEqual(impuestos.resolver_regla(self.company, "Factura de Venta", llaves).name, esp.name)
		self.assertEqual(impuestos.resolver_regla(self.company, "Factura de Venta", {"customer_persona": "Fisica"}).tax_template, general)
		# rows of the other model are never read
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", "Marketplace")
		self.assertIsNone(impuestos.resolver_regla(self.company, "Factura de Venta", llaves))
		# never another company's rows
		self.assertIsNone(impuestos.resolver_regla("Empresa que no existe", "Factura de Venta", llaves))

	def test_reseller_factura_venta_y_compra_toman_la_matriz(self):
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice
		from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

		self.como_reseller()
		venta = self.plantilla_venta("Venta IVA 16 Ret 4", [("_Test v6 IVA", 16), ("_Test v6 Ret IVA", -4)])
		compra = self.plantilla_compra(
			"Compra IVA 16 Ret 4", [("_Test v6 IVA acreditable", 16, "Add"), ("_Test v6 IVA retenido", 4, "Deduct")]
		)
		rv = self.regla(modelo_negocio="Reseller", aplica_a="Factura de Venta", tax_template=venta)
		rc = self.regla(modelo_negocio="Reseller", aplica_a="Factura de Compra", purchase_tax_template=compra,
		                modelo_transportista="Transportista Propio")
		viaje = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje.name, "precio_estimado", 25000)
		self.ofertar(viaje.name, self.t1, self.v1, 20000).aceptar()
		viaje = frappe.get_doc("Viaje", viaje.name)

		so = frappe.get_doc("Sales Order", viaje.sales_order)
		so.submit()
		si = make_sales_invoice(so.name)
		si.insert()
		self.assertEqual((si.custom_viaje, si.custom_regla_fiscal, si.custom_revision_fiscal), (viaje.name, rv.name, 0))
		self.assertEqual(si.taxes_and_charges, venta)
		self.assertAlmostEqual(flt(si.grand_total), 25000 * 1.12, places=2)

		po = frappe.get_doc("Purchase Order", viaje.purchase_order)
		po.submit()
		pi = make_purchase_invoice(po.name)
		pi.bill_no = "TEST-V6-1"
		pi.insert()
		self.assertEqual((pi.custom_viaje, pi.custom_regla_fiscal, pi.custom_revision_fiscal), (viaje.name, rc.name, 0))
		self.assertEqual(pi.taxes_and_charges, compra)
		self.assertAlmostEqual(flt(pi.grand_total), 20000 * 1.12, places=2)

		# applied once: a manual change by the accountant stands on the next save
		si.taxes_and_charges = None
		si.set("taxes", [])
		si.save()
		self.assertFalse(si.taxes)

	def test_reseller_sin_regla_marca_revision(self):
		from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

		self.como_reseller()
		viaje, _, _ = self.viaje_aceptado()
		so = frappe.get_doc("Sales Order", viaje.sales_order)
		so.submit()
		si = make_sales_invoice(so.name)
		si.insert()
		self.assertEqual((si.custom_regla_fiscal, si.custom_revision_fiscal), (None, 1))

	def test_marketplace_comision_usa_regla_y_porcentaje(self):
		especial = self.plantilla_venta("Comision especial", [("_Test v6 IVA", 16)])
		regla = self.regla(modelo_negocio="Marketplace", aplica_a="Factura de Comision", tax_template=especial,
		                   comision_enfa=4)
		viaje, gana, _ = self.viaje_aceptado(20000)
		self.assertEqual(flt(viaje.comision_porcentaje), 4)
		self.assertEqual(flt(viaje.comision_monto), 800)
		self.assertEqual(flt(gana.comision_estimada), 800)
		si = frappe.get_doc("Sales Invoice", viaje.factura_comision)
		self.assertEqual((si.taxes_and_charges, si.custom_regla_fiscal, si.custom_revision_fiscal),
		                 (especial, regla.name, 0))
		self.assertFalse(viaje.purchase_order)

	def test_marketplace_sin_regla_usa_plantilla_de_configuracion(self):
		viaje, _, _ = self.viaje_aceptado(20000)
		si = frappe.get_doc("Sales Invoice", viaje.factura_comision)
		self.assertEqual(si.taxes_and_charges, self.cfg.plantilla_impuestos_comision)
		self.assertEqual((si.custom_regla_fiscal, si.custom_revision_fiscal), (None, 0))
		self.assertEqual(flt(viaje.comision_porcentaje), comisiones.porcentaje_comision_vigente())

	def test_solo_system_manager_cambia_comision(self):
		venta = self.plantilla_venta("IVA 16", [("_Test v6 IVA", 16)])
		contador = frappe.get_doc(
			{"doctype": "User", "email": "test.v6.contador@enfa.test", "first_name": "Test v6", "send_welcome_email": 0,
			 "roles": [{"role": "Accounts Manager"}]}
		).insert(ignore_permissions=True)
		frappe.set_user(contador.name)
		try:
			self.assertRaises(frappe.PermissionError, self.regla, modelo_negocio="Marketplace",
			                  aplica_a="Factura de Comision", tax_template=venta, comision_enfa=1)
			sin_fee = self.regla(modelo_negocio="Marketplace", aplica_a="Factura de Comision", tax_template=venta)
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(sin_fee.name)
