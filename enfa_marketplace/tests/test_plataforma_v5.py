# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Spec v5 platform model: commission tiers, Free-tier acceptance (tracking SO + commission invoice, no PO),
shared tracking, consolidated trips, third-party guards and the 18-J report.

Each test creates its own records and rolls everything back. Needs Configuracion Plataforma seeded (after_install).
"""

import unittest

import frappe
from frappe.utils import add_days, flt, today

from enfa_marketplace import comisiones
from enfa_marketplace.enfa_marketplace.report.informativa_plataformas_18_j import informativa_plataformas_18_j as r18j

PREFIJO = "_Test ENFA v5"


class BaseV5(unittest.TestCase):
	"""Shared records and helpers; no tests of its own."""

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("test_v5")
		self.cfg = frappe.get_single("Configuracion Plataforma")
		# fixed fee rates, whatever the site runs with (the sandbox charges 0 %, instructions-26121602); rolled back
		self.cfg.porcentaje_comision = 1.8
		self.cfg.set("tramos_comision", [
			{"desde_usuarios": 1, "hasta_usuarios": 100, "porcentaje_comision": 1.8},
			{"desde_usuarios": 101, "hasta_usuarios": 500, "porcentaje_comision": 2.5},
			{"desde_usuarios": 501, "hasta_usuarios": 0, "porcentaje_comision": 3.5},
		])
		self.cfg.save()
		self.company = self.cfg.company_plataforma
		self.cliente = self.crear_cliente(f"{PREFIJO} Cliente")
		self.t1, self.v1 = self.crear_transportista("1", "Company")
		self.t2, self.v2 = self.crear_transportista("2", "Individual")
		self.unidad = self.asegurar_unidad()

	def tearDown(self):
		frappe.db.rollback(save_point="test_v5")
		frappe.set_user("Administrator")
		frappe.clear_cache(doctype="Configuracion Plataforma")

	# helpers

	def mostrar_comision(self, valor=1):
		frappe.db.set_single_value("Configuracion Plataforma", "mostrar_comision_transportista", valor)
		frappe.clear_document_cache("Configuracion Plataforma", "Configuracion Plataforma")

	def asegurar_unidad(self):
		"""A fresh site has no Tipo de Unidad: create one (rolled back with the savepoint)."""
		existente = frappe.db.get_value("Tipo de Unidad", {"activo": 1})
		if existente:
			return existente
		return frappe.get_doc(
			{"doctype": "Tipo de Unidad", "tipo_de_unidad": f"{PREFIJO} Unidad", "activo": 1, "margen_default": 25}
		).insert().name

	def crear_cliente(self, nombre):
		return frappe.get_doc(
			{"doctype": "Customer", "customer_name": nombre, "customer_type": "Company",
			 "customer_group": comisiones._grupo_clientes(), "territory": comisiones._hoja("Territory")}
		).insert().name

	def crear_transportista(self, n, tipo):
		sup = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"{PREFIJO} Transp {n}", "supplier_type": tipo,
			 "supplier_group": self.cfg.grupo_transportistas, "tax_id": f"TST0101{n}0AAA",
			 "custom_modelo_operacion": "Transportista Propio"}
		).insert().name
		veh = frappe.get_doc(
			{"doctype": "Vehicle", "license_plate": f"TST-V5-{n}", "make": "K", "model": "T", "last_odometer": 0,
			 "fuel_type": "Diesel", "uom": "Nos" if frappe.db.exists("UOM", "Nos") else "Unit",
			 "custom_transportista": sup}
		).insert().name
		return sup, veh

	def crear_viaje(self, **kw):
		data = {"doctype": "Viaje", "cliente": self.cliente, "fecha": add_days(today(), 3), "origen": "Saltillo, Coah.",
		        "destino": "Monterrey, NL", "status": "Abierto", "company": self.company}
		data.update(kw)
		return frappe.get_doc(data).insert()

	def ofertar(self, viaje, transportista, vehiculo, tarifa):
		return frappe.get_doc(
			{"doctype": "Cotizacion Transportista", "viaje": viaje, "transportista": transportista,
			 "vehiculo": vehiculo, "tarifa": tarifa}
		).insert()

	def viaje_aceptado(self, tarifa=20000, **kw):
		viaje = self.crear_viaje(**kw)
		gana = self.ofertar(viaje.name, self.t1, self.v1, tarifa)
		pierde = self.ofertar(viaje.name, self.t2, self.v2, tarifa + 1000)
		gana.aceptar()
		return frappe.get_doc("Viaje", viaje.name), gana, pierde

	def set_estado(self, viaje, status):
		doc = frappe.get_doc("Viaje", viaje)
		doc.status = status
		doc.save()
		return doc


class TestPlataformaV5(BaseV5):
	# commission tiers

	def test_tramo_por_numero_de_transportistas(self):
		cfg = frappe._dict(porcentaje_comision=1.8, tramos_comision=[
			frappe._dict(desde_usuarios=1, hasta_usuarios=100, porcentaje_comision=1.8),
			frappe._dict(desde_usuarios=101, hasta_usuarios=500, porcentaje_comision=2.5),
			frappe._dict(desde_usuarios=501, hasta_usuarios=0, porcentaje_comision=3.5),
		])
		esperado = {0: 1.8, 1: 1.8, 100: 1.8, 101: 2.5, 500: 2.5, 501: 3.5, 100000: 3.5}
		for activos, porcentaje in esperado.items():
			self.assertEqual(comisiones.porcentaje_por_tramo(cfg, activos), porcentaje, activos)

	def test_tramo_cuenta_proveedores_activos_del_grupo(self):
		antes = comisiones.transportistas_activos()
		frappe.db.set_value("Supplier", self.t2, "disabled", 1)
		self.assertEqual(comisiones.transportistas_activos(), antes - 1)

	def test_tramos_traslapados_rechazados(self):
		cfg = frappe.get_single("Configuracion Plataforma")
		cfg.append("tramos_comision", {"desde_usuarios": 50, "hasta_usuarios": 150, "porcentaje_comision": 2})
		self.assertRaises(frappe.ValidationError, cfg.save)

	# tier

	def test_tier_por_empresa(self):
		# v6: the tier is the Company's business model (default Marketplace)
		self.assertEqual(self.crear_viaje().tier, comisiones.TIER_MARKETPLACE)
		self.assertEqual(comisiones.tier_de_company("Empresa que no existe"), comisiones.TIER_MARKETPLACE)
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", comisiones.MODELO_RESELLER)
		self.assertEqual(self.crear_viaje().tier, comisiones.TIER_RESELLER)

	# Free-tier acceptance

	def test_aceptar_marketplace_crea_so_seguimiento_y_factura_comision(self):
		porcentaje = comisiones.porcentaje_comision_vigente()
		viaje, gana, pierde = self.viaje_aceptado(20000)
		self.assertEqual(flt(gana.precio_cliente), 20000)
		self.assertEqual(flt(gana.comision_estimada), comisiones.monto_comision(20000, porcentaje))
		self.assertEqual(frappe.db.get_value("Cotizacion Transportista", pierde.name, "status"), "Rechazada")

		self.assertEqual(viaje.status, "Asignado")
		self.assertEqual(flt(viaje.precio_cliente), 20000)
		self.assertEqual(flt(viaje.comision_porcentaje), porcentaje)
		self.assertEqual(flt(viaje.comision_monto), round(20000 * porcentaje / 100, 2))
		self.assertEqual(viaje.modelo_transportista, "Transportista Propio")
		self.assertFalse(viaje.purchase_order)
		self.assertFalse(frappe.db.exists("Purchase Order", {"custom_viaje": viaje.name}))

		so = frappe.get_doc("Sales Order", viaje.sales_order)
		self.assertEqual((so.docstatus, so.custom_orden_de_terceros, so.company), (1, 1, self.company))
		self.assertEqual(flt(so.grand_total), 20000)  # net: no taxes on orders
		self.assertFalse(so.taxes)
		self.assertEqual(so.custom_estado_viaje, "Asignado")

		si = frappe.get_doc("Sales Invoice", viaje.factura_comision)
		self.assertEqual((si.docstatus, si.custom_tipo_factura, si.company), (0, "Comision Plataforma", self.company))
		self.assertEqual(si.customer, frappe.db.get_value("Supplier", self.t1, "custom_cliente_comision"))
		self.assertEqual(flt(si.net_total), flt(viaje.comision_monto))
		self.assertEqual(si.taxes_and_charges, self.cfg.plantilla_impuestos_comision)
		iva = flt(frappe.db.get_value("Sales Taxes and Charges", {"parent": si.taxes_and_charges}, "rate"))
		self.assertAlmostEqual(flt(si.grand_total), round(flt(viaje.comision_monto) * (1 + iva / 100), 2), places=2)

	def test_comision_cero_sin_factura(self):
		# instructions-26121603: at 0 % (sandbox MVP) no commission invoice at all, at acceptance or on delivery
		self.cfg.porcentaje_comision = 0
		for t in self.cfg.tramos_comision:
			t.porcentaje_comision = 0
		self.cfg.save()
		antes = frappe.db.count("Sales Invoice", {"custom_tipo_factura": "Comision Plataforma"})
		viaje, gana, pierde = self.viaje_aceptado(20000)
		self.assertEqual((viaje.status, flt(viaje.comision_monto), flt(gana.comision_estimada)), ("Asignado", 0, 0))
		self.assertTrue(viaje.sales_order)  # the tracking order is still created
		self.assertFalse(viaje.factura_comision)
		for status in ("En Transito", "Entregado"):
			self.set_estado(viaje.name, status)
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "factura_comision"))
		self.assertFalse(frappe.db.exists("Sales Invoice", {"custom_viaje": viaje.name}))
		self.assertEqual(frappe.db.count("Sales Invoice", {"custom_tipo_factura": "Comision Plataforma"}), antes)

	def test_cliente_comision_y_party_link_se_crean_una_vez(self):
		primero = comisiones.cliente_comision(self.t1)
		self.assertEqual(comisiones.cliente_comision(self.t1), primero)
		self.assertEqual(frappe.db.count("Party Link", {"primary_party": self.t1, "secondary_party": primero}), 1)
		self.assertEqual(frappe.db.get_value("Customer", primero, "tax_id"), "TST010110AAA")

	def test_factura_desde_orden_de_terceros_rechazada(self):
		from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

		viaje, _, _ = self.viaje_aceptado()
		si = make_sales_invoice(viaje.sales_order)
		self.assertRaises(frappe.ValidationError, si.insert)

	def test_aviso_de_precio(self):
		viaje = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje.name, "precio_estimado", 10000)
		cara = self.ofertar(viaje.name, self.t1, self.v1, 13000)
		self.assertIn("30", cara.aceptar())
		viaje2 = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje2.name, "precio_estimado", 10000)
		self.assertIsNone(self.ofertar(viaje2.name, self.t1, self.v1, 12000).aceptar())

	# trip lifecycle and shared tracking

	def test_seguimiento_entrega_factura_y_cierre(self):
		viaje, _, _ = self.viaje_aceptado()
		self.set_estado(viaje.name, "En Transito")
		self.assertEqual(frappe.db.get_value("Sales Order", viaje.sales_order, "custom_estado_viaje"), "En Transito")
		self.assertEqual(frappe.db.get_value("Sales Invoice", viaje.factura_comision, "docstatus"), 0)

		entregado = self.set_estado(viaje.name, "Entregado")
		self.assertEqual(str(entregado.fecha_entrega), today())
		if self.cfg.momento_factura_comision == "Al entregar":
			self.assertEqual(frappe.db.get_value("Sales Invoice", viaje.factura_comision, "docstatus"), 1)

		self.set_estado(viaje.name, "Cerrado")
		so = frappe.db.get_value("Sales Order", viaje.sales_order, ["status", "custom_estado_viaje"], as_dict=True)
		self.assertEqual((so.status, so.custom_estado_viaje), ("Closed", "Cerrado"))

	def test_cancelar_borra_factura_borrador_y_cierra_so(self):
		viaje, _, _ = self.viaje_aceptado()
		factura = viaje.factura_comision
		self.set_estado(viaje.name, "Cancelado")
		self.assertFalse(frappe.db.exists("Sales Invoice", factura))
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "factura_comision"))
		self.assertEqual(frappe.db.get_value("Sales Order", viaje.sales_order, "status"), "Closed")

	def test_consolidado_comparte_estado(self):
		viaje, gana, _ = self.viaje_aceptado()
		otro_cliente = self.crear_cliente(f"{PREFIJO} Cliente 2")
		so2 = frappe.get_doc("Sales Order", viaje.sales_order).as_dict()

		def segunda_orden():
			return frappe.get_doc(
				{"doctype": "Sales Order", "customer": otro_cliente, "company": self.company,
				 "transaction_date": today(), "delivery_date": so2.delivery_date, "custom_viaje": viaje.name,
				 "items": [{"item_code": so2["items"][0].item_code, "qty": 1, "rate": 5000,
				            "delivery_date": so2.delivery_date}]}
			)

		self.assertRaises(frappe.ValidationError, segunda_orden().insert)
		frappe.db.set_value("Viaje", viaje.name, "consolidado", 1)
		otra = segunda_orden().insert()
		self.set_estado(viaje.name, "En Transito")
		estados = frappe.get_all("Sales Order", filters={"custom_viaje": viaje.name}, pluck="custom_estado_viaje")
		self.assertEqual(sorted(estados), ["En Transito", "En Transito"])

		# the second customer sees the consolidated trip on its portal (tracking only, no bids)
		from enfa_marketplace.portal import viajes_del_cliente

		vistos = {v.name: v for v in viajes_del_cliente(otro_cliente)}
		self.assertIn(viaje.name, vistos)
		self.assertFalse(vistos[viaje.name].es_propio)
		self.assertEqual(vistos[viaje.name].cotizaciones, [])
		self.assertTrue(otra.name)

	# 18-J information return

	def test_informativa_18j_cuenta_entregados_del_periodo(self):
		viaje, _, _ = self.viaje_aceptado(15000)
		filtros = {"company": self.company, "from_date": today(), "to_date": today(), "transportista": self.t1}
		self.assertEqual(r18j.execute(filtros)[1], [])  # Asignado: not reported
		self.set_estado(viaje.name, "En Transito")
		self.set_estado(viaje.name, "Entregado")
		filas = r18j.execute(filtros)[1]
		self.assertEqual(len(filas), 1)
		self.assertEqual((filas[0].viajes, flt(filas[0].total_tarifa), filas[0].rfc), (1, 15000, "TST010110AAA"))
		self.assertIn("Domicilio", filas[0].faltantes)


class TestRevisionBunny(BaseV5):
	"""Bunny review 2026-12-14: no carrier tarifa on the customer portal, no Purchase Order from a customer click,
	precio_cotizado / costo_cotizado on the Viaje."""

	def usuario(self, email, roles, cliente=None):
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Test v5", "send_welcome_email": 0,
			 "user_type": "Website User" if cliente else "System User", "roles": [{"role": r} for r in roles]}
		).insert(ignore_permissions=True)
		if cliente:
			customer = frappe.get_doc("Customer", cliente)
			customer.append("portal_users", {"user": user.name})
			customer.save()
		return user.name

	def como_reseller(self):
		"""v6: make the test site's company a Reseller (Company.custom_modelo_negocio)."""
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", comisiones.MODELO_RESELLER)

	def aceptar_conservando_sesion(self):
		"""Accept from the portal inside a simulated web session; return the trip and the session after it."""
		from enfa_marketplace.portal import aceptar_cotizacion

		usuario = self.usuario("test.v5.sesion@enfa.test", ["Customer"], cliente=self.cliente)
		viaje = self.crear_viaje()
		cot = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		frappe.set_user(usuario)
		frappe.local.session.sid = "sid-de-prueba"
		frappe.local.session.data = frappe._dict(marca="sesion-del-cliente")
		try:
			aceptar_cotizacion(cot.name)
			sesion = (frappe.session.user, frappe.local.session.sid, frappe.local.session.data.get("marca"))
		finally:
			frappe.set_user("Administrator")
		return frappe.get_doc("Viaje", viaje.name), usuario, sesion

	def test_aceptar_portal_conserva_sesion_marketplace(self):
		viaje, usuario, sesion = self.aceptar_conservando_sesion()
		self.assertEqual(sesion, (usuario, "sid-de-prueba", "sesion-del-cliente"))  # set_user would log out
		self.assertTrue(viaje.sales_order and viaje.factura_comision)

	def test_aceptar_portal_conserva_sesion_reseller(self):
		self.como_reseller()
		viaje, usuario, sesion = self.aceptar_conservando_sesion()
		self.assertEqual(sesion, (usuario, "sid-de-prueba", "sesion-del-cliente"))
		self.assertTrue(viaje.sales_order and viaje.purchase_order)  # v6: Reseller acceptance creates both

	def test_portal_cliente_sin_tarifa(self):
		from enfa_marketplace.portal import viajes_del_cliente

		viaje = self.crear_viaje()
		self.ofertar(viaje.name, self.t1, self.v1, 20000)
		self.ofertar(viaje.name, self.t2, self.v2, 21000)
		datos = viajes_del_cliente(self.cliente)
		ofertas = [c for v in datos for c in v.cotizaciones]
		self.assertEqual(len(ofertas), 2)
		for row in datos + ofertas:
			self.assertNotIn("tarifa", row)
			self.assertNotIn("comision_estimada", row)
			self.assertNotIn("comision_monto", row)
		self.assertEqual(sorted(flt(c.precio_cliente) for c in ofertas), [20000, 21000])

	def aceptar_desde_portal(self):
		from enfa_marketplace.portal import aceptar_cotizacion

		usuario = self.usuario("test.v5.cliente@enfa.test", ["Customer"], cliente=self.cliente)
		viaje = self.crear_viaje()
		cot = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		frappe.set_user(usuario)
		try:
			aceptar_cotizacion(cot.name)
		finally:
			frappe.set_user("Administrator")
		return frappe.get_doc("Viaje", viaje.name), usuario

	def test_aceptar_desde_portal_no_crea_po_marketplace(self):
		viaje, _ = self.aceptar_desde_portal()
		self.assertEqual(viaje.status, "Asignado")
		self.assertFalse(frappe.db.exists("Purchase Order", {"custom_viaje": viaje.name}))

	def test_aceptar_desde_portal_reseller_crea_po_y_so(self):
		# v6 (owner instruction 2026-12-14): a Reseller acceptance creates the real PO + SO, even from the portal
		self.como_reseller()
		viaje, _ = self.aceptar_desde_portal()
		self.assertEqual(viaje.tier, comisiones.TIER_RESELLER)
		self.assertTrue(viaje.purchase_order)
		self.assertEqual(frappe.db.get_value("Purchase Order", viaje.purchase_order, "docstatus"), 0)
		self.assertFalse(viaje.factura_comision)

	def test_orden_compra_solo_staff(self):
		self.como_reseller()
		viaje, cliente_usuario = self.aceptar_desde_portal()
		# re-creating the PO (after the acceptance one is gone) is staff only
		po_aceptacion = viaje.purchase_order
		frappe.db.set_value("Viaje", viaje.name, "purchase_order", None)
		frappe.delete_doc("Purchase Order", po_aceptacion)
		viaje = frappe.get_doc("Viaje", viaje.name)
		frappe.set_user(cliente_usuario)
		self.assertRaises(frappe.PermissionError, viaje.crear_orden_compra)
		frappe.set_user(self.usuario("test.v5.ops@enfa.test", ["Operaciones"]))
		po = frappe.get_doc("Purchase Order", viaje.crear_orden_compra())
		frappe.set_user("Administrator")
		self.assertEqual((po.docstatus, po.supplier, flt(po.grand_total)), (0, self.t1, 20000))
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "purchase_order"), po.name)
		self.assertRaises(frappe.ValidationError, frappe.get_doc("Viaje", viaje.name).crear_orden_compra)

	def test_orden_compra_nunca_en_marketplace(self):
		viaje, _, _ = self.viaje_aceptado()
		self.assertRaises(frappe.ValidationError, viaje.crear_orden_compra)

	def test_crear_viaje_copia_precio_y_costo(self):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.test_cotizacion_flete import _doc

		cf = _doc(cliente=self.cliente, origen="Saltillo, Coah.", destino="Monterrey, NL",
		          tipo_de_unidad=self.unidad, tarifas_manuales=1).insert()
		cf.crear_viaje()
		viaje = frappe.get_doc("Viaje", cf.viaje)
		self.assertTrue(flt(cf.precio_sugerido) > 0)
		self.assertEqual(flt(viaje.precio_cotizado), flt(cf.precio_sugerido))
		self.assertEqual(flt(viaje.costo_cotizado), flt(cf.costo_total))


class TestAuditoria(BaseV5):
	"""Repo audit 2026-12-14 (instructions-26121325): items 3, 4, 5 and 7."""

	def test_cerrado_a_asignado_sin_cotizacion_rechazado(self):
		viaje = self.crear_viaje()
		frappe.db.set_value("Viaje", viaje.name, "status", "Cerrado")
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.status = "Asignado"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_peso_kg(self):
		self.assertEqual(flt(self.crear_viaje(peso_kg=18500).peso_kg), 18500)

	def test_whatsapp_e164(self):
		sup = frappe.get_doc("Supplier", self.t1)
		sup.custom_whatsapp = "+52 1 55-1234-5678"
		sup.save()
		self.assertEqual(sup.custom_whatsapp, "+5215512345678")
		for malo in ("5215512345678", "+0123456789", "+52 55 abc"):
			sup.custom_whatsapp = malo
			self.assertRaises(frappe.ValidationError, sup.save)
		otro = frappe.get_doc("Supplier", self.t2)
		otro.custom_whatsapp = "+5215512345678"
		self.assertRaises(frappe.ValidationError, otro.save)  # unique per DocType
		vacio = frappe.get_doc("Supplier", self.t2)
		vacio.custom_whatsapp = "  "
		vacio.save()
		self.assertIsNone(vacio.custom_whatsapp)

	def test_fanout_solo_al_entrar_a_abierto(self):
		from unittest.mock import patch

		with patch("frappe.enqueue") as enqueue:
			viaje = self.crear_viaje()  # new trip saved as Abierto
			self.assertEqual(enqueue.call_count, 1)
			self.assertEqual(enqueue.call_args.kwargs["viaje"], viaje.name)
			viaje.carga = "cambio"
			viaje.save()  # still Abierto: no second fan-out
			self.assertEqual(enqueue.call_count, 1)
			borrador = self.crear_viaje(status="Borrador")
			self.assertEqual(enqueue.call_count, 1)
			borrador.status = "Abierto"
			borrador.save()
			self.assertEqual(enqueue.call_count, 2)

	def test_fanout_destinatarios_y_sin_sender(self):
		from enfa_marketplace.api import whatsapp

		frappe.db.set_value("Supplier", self.t1, "custom_whatsapp", "+5215500000001")
		viaje = self.crear_viaje()
		nombres = [d.name for d in whatsapp.destinatarios_nueva_carga(viaje)]
		self.assertIn(self.t1, nombres)
		self.assertNotIn(self.t2, nombres)  # no WhatsApp number
		whatsapp.fanout_nueva_carga(viaje.name)  # no sender hook registered: logs only, never raises

	# estimate outside the save transaction (cold route cache)

	def test_guardar_desde_portal_no_llama_servicios_de_ruta(self):
		from unittest.mock import patch

		frappe.cache.delete_keys("enfa_estimado:")
		ruta = "enfa_marketplace.estimacion.estimar_ruta"
		with patch(ruta, side_effect=AssertionError("routing service called inside the save")), patch(
			"enfa_marketplace.enfa_marketplace.doctype.viaje.viaje.require_party", return_value=self.cliente
		), patch("frappe.enqueue") as enqueue:
			frappe.flags.in_web_form = True
			try:
				viaje = self.crear_viaje(origen="Origen Sin Cache", destino="Destino Sin Cache",
				                         tipo_de_unidad=self.unidad_con_costos(), status=None)
			finally:
				frappe.flags.in_web_form = False
		metodos = [c.args[0] for c in enqueue.call_args_list]
		self.assertIn("enfa_marketplace.estimacion.estimar_viaje", metodos)
		self.assertFalse(viaje.precio_estimado)
		self.assertEqual(viaje.status, "Abierto")

	def test_estimar_viaje_en_segundo_plano(self):
		from unittest.mock import patch

		from enfa_marketplace import estimacion

		frappe.cache.delete_keys("enfa_estimado:")
		viaje = self.crear_viaje(origen="Origen Job", destino="Destino Job", tipo_de_unidad=self.unidad_con_costos())
		ruta = frappe._dict(distancia_km=300, duracion_horas=5, casetas_api=0, incluye_casetas=False, fuente="Prueba")
		with patch("enfa_marketplace.estimacion.estimar_ruta", return_value=ruta):
			estimacion.estimar_viaje(viaje.name)
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertTrue(flt(doc.precio_estimado) > 0)
		self.assertEqual((flt(doc.distancia_km), doc.fuente_estimado), (300, "Prueba"))

	def unidad_con_costos(self):
		nombre = f"{PREFIJO} Unidad con Costos"
		if not frappe.db.exists("Tipo de Unidad", nombre):
			frappe.get_doc({"doctype": "Tipo de Unidad", "tipo_de_unidad": nombre, "activo": 1,
			                "precio_diesel": 25, "rendimiento_km_l": 2.5, "operador_dia": 800}).insert()
		return nombre
