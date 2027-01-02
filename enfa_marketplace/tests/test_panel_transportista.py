# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2A shell (instructions-26123005 / 26123006): /transportista/<slug>/admin access
rules, header fallbacks, the shell menu, and the pruning of the stock Supplier rows of the portal menu for carriers.
Every test rolls back its records."""

import frappe

from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2, BaseOperacion
from enfa_marketplace.tests.test_public_api import SLUG

CLIENTE_PORTAL = "zz.panel.cliente@test.enfa"
RUTAS_STOCK_SUPPLIER = ("/rfq", "/supplier-quotations", "/purchase-orders", "/purchase-invoices")


class BasePanel(BaseOperacion):
	def setUp(self):
		super().setUp()
		self.ruta = f"/transportista/{SLUG}/admin"

	def pagina(self, usuario, ruta):
		from frappe.utils import set_request
		from frappe.website.serve import get_response

		frappe.set_user(usuario)
		frappe.flags.redirect_location = None
		set_request(method="GET", path=ruta)
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.set_user("Administrator")

	def html(self, usuario, ruta, status=200):
		r = self.pagina(usuario, ruta)
		self.assertEqual(r.status_code, status, (usuario, ruta))
		return r.get_data(as_text=True)

	def usuario_cliente(self):
		"""A customer portal user: Website User with the Customer role and a Portal User row on the test Customer."""
		if not frappe.db.exists("User", CLIENTE_PORTAL):
			frappe.get_doc(
				{"doctype": "User", "email": CLIENTE_PORTAL, "first_name": "ZZ Cliente", "send_welcome_email": 0,
				 "user_type": "Website User", "roles": [{"role": "Customer"}]}
			).insert(ignore_permissions=True)
		# the row is inserted directly: Customer.save would re-save the primary Contact (ERPNext), which this test
		# does not need and must not depend on
		if not frappe.db.exists("Portal User", {"parenttype": "Customer", "parent": self.cliente, "user": CLIENTE_PORTAL}):
			frappe.get_doc(
				{"doctype": "Portal User", "parenttype": "Customer", "parent": self.cliente, "parentfield": "portal_users",
				 "user": CLIENTE_PORTAL}
			).insert(ignore_permissions=True)
		return CLIENTE_PORTAL

	def filas_menu(self):
		"""Portal Settings rows as Frappe hands them to the hook: (route, role) of the enabled rows."""
		ps = frappe.get_single("Portal Settings")
		return [{"title": r.title, "route": r.route, "role": r.role, "enabled": r.enabled} for r in ps.menu if r.enabled]


class TestAcceso(BasePanel):
	def test_hooks_registrados(self):
		self.assertIn("enfa_marketplace.panel_transportista.podar_menu_portal", frappe.get_hooks("update_website_context"))
		reglas = {(r["from_route"], r["to_route"]) for r in frappe.get_hooks("website_route_rules")}
		self.assertIn(("/transportista/<slug>/admin", "transportista/admin"), reglas)

	def test_no_cache(self):
		from enfa_marketplace.www.transportista import admin

		self.assertEqual(admin.no_cache, 1)
		r = self.pagina(USUARIO_T1, self.ruta)
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("max-age=300", r.headers.get("Cache-Control", ""))

	def test_invitado_302(self):
		r = self.pagina("Guest", self.ruta)
		self.assertEqual(r.status_code, 302)
		self.assertIn("/login?redirect-to=%2Ftransportista%2F", r.headers["Location"])
		self.assertIn("%2Fadmin", r.headers["Location"])

	def test_otro_transportista_403(self):
		self.assertEqual(self.pagina(USUARIO_T2, self.ruta).status_code, 403)

	def test_dueno_200(self):
		html = self.html(USUARIO_T1, self.ruta)
		self.assertIn('id="ws-menu"', html)
		self.assertIn("Panel de", html)

	def test_system_manager_cualquier_slug_y_404(self):
		self.assertEqual(self.pagina("Administrator", self.ruta).status_code, 200)
		self.assertIn("Vista de staff", self.html("Administrator", self.ruta))
		self.assertEqual(self.pagina("Administrator", "/transportista/no-existe-zz/admin").status_code, 404)

	def test_transportista_es_portal_user_de_supplier(self):
		frappe.set_user(USUARIO_T1)
		try:
			self.assertTrue(panel.es_transportista())
		finally:
			frappe.set_user("Administrator")
		self.assertFalse(panel.es_transportista("Administrator"))
		self.assertFalse(panel.es_transportista("Guest"))
		self.assertFalse(panel.es_transportista(self.usuario_cliente()))


class TestCabeceraYMenu(BasePanel):
	def test_menu_del_shell(self):
		html = self.html(USUARIO_T1, self.ruta)
		for etiqueta in ("Inicio", "Cotizaciones Abiertas", "Fletes", "En espera", "En curso", "Terminado", "Gastos",
		                 "Mi cuenta", "Mi operación", "Viajes Abiertos", "Cotizar Viaje", "Abrir Gastos"):  # 2E: the last placeholder is gone, the Gastos block is live
			self.assertIn(etiqueta, html, etiqueta)
		for enlace in ('href="/me"', f'href="/transportista/{SLUG}/operacion"', 'href="/viajes-abiertos"',
		               'href="/cotizar-viaje"', 'id="menu-fletes"', 'id="fletes-espera"', 'id="gastos"'):
			self.assertIn(enlace, html, enlace)
		for ausente in ("Solicitar Viaje", "Mis Viajes", "/solicitar-viaje", "/mis-viajes", "Monitoreo", "Vehículos"):
			self.assertNotIn(ausente, html, ausente)

	def test_sin_sidebar_ni_filas_stock(self):
		html = self.html(USUARIO_T1, self.ruta)
		self.assertNotIn("web-sidebar", html)
		self.assertNotIn("sidebar-item", html)
		for ruta in RUTAS_STOCK_SUPPLIER:
			self.assertNotIn(f'href="{ruta}"', html, ruta)
		# the same page for the staff: no stock rows either (the page never sets show_sidebar)
		html = self.html("Administrator", self.ruta)
		self.assertNotIn("web-sidebar", html)
		for ruta in RUTAS_STOCK_SUPPLIER:
			self.assertNotIn(f'href="{ruta}"', html, ruta)

	def test_logo_en_cadena(self):
		nombre = frappe.db.get_value("Supplier", self.t1, "supplier_name")
		# 1. the approved copy on the Supplier
		frappe.db.set_value("Supplier", self.t1, "custom_logo", "/files/zz-logo-supplier.png")
		html = self.html(USUARIO_T1, self.ruta)
		self.assertIn('class="ws-logo" src="/files/zz-logo-supplier.png"', html)
		# 2. a private Supplier logo is not public: the page's logo is used
		frappe.db.set_value("Supplier", self.t1, "custom_logo", "/private/files/zz-privado.png")
		pagina = self.publicar_pagina()
		frappe.db.set_value("Pagina Transportista", pagina.name, "logo", "/files/zz-logo-pagina.png")
		html = self.html(USUARIO_T1, self.ruta)
		self.assertIn('class="ws-logo" src="/files/zz-logo-pagina.png"', html)
		self.assertNotIn("zz-privado", html)
		# 3. no public logo anywhere: the Supplier name, no image
		frappe.db.set_value("Supplier", self.t1, "custom_logo", "")
		frappe.db.set_value("Pagina Transportista", pagina.name, "logo", "")
		html = self.html(USUARIO_T1, self.ruta)
		self.assertNotIn('class="ws-logo"', html)
		self.assertIn('class="ws-brand-text"', html)
		self.assertIn(nombre, html)
		self.assertEqual(panel.logo_transportista(self.t1), None)

	def test_avatar_y_nombre(self):
		html = self.html(USUARIO_T1, self.ruta)
		self.assertIn("ZZ Op", html)  # User.full_name of the test carrier user
		self.assertIn('class="ws-avatar-text"', html)  # no image: initials
		frappe.db.set_value("User", USUARIO_T1, "user_image", "/files/zz-avatar.png")
		html = self.html(USUARIO_T1, self.ruta)
		self.assertIn('class="ws-avatar" src="/files/zz-avatar.png"', html)
		frappe.db.set_value("User", USUARIO_T1, "user_image", "/private/files/zz-avatar.png")
		html = self.html(USUARIO_T1, self.ruta)
		self.assertNotIn("zz-avatar", html)  # a private avatar never renders as a broken image
		self.assertEqual(panel.iniciales("Zoe Zapata"), "ZZ")
		self.assertEqual(panel.iniciales("zz.op.t1@test.enfa"), "ZO")


class TestPodaMenuPortal(BasePanel):
	def filas_prueba(self):
		return [
			{"title": "Request for Quotations", "route": "/rfq", "role": "Supplier", "enabled": 1},
			{"title": "Purchase Orders", "route": "/purchase-orders", "role": "Supplier", "enabled": 1},
			{"title": "Viajes Abiertos", "route": "/viajes-abiertos", "role": "Supplier", "enabled": 1},
			{"title": "Cotizar Viaje", "route": "/cotizar-viaje", "role": "Supplier", "enabled": 1},
			{"title": "Orders", "route": "/orders", "role": "Customer", "enabled": 1},
			{"title": "Mis Viajes", "route": "/mis-viajes", "role": "Customer", "enabled": 1},
			{"title": "Newsletter", "route": "/newsletters", "role": None, "enabled": 1},
		]

	def test_poda_solo_para_transportistas(self):
		filas = self.filas_prueba()
		podado = panel.podar(filas, USUARIO_T1)
		self.assertEqual([d["route"] for d in podado], ["/viajes-abiertos", "/cotizar-viaje", "/orders", "/mis-viajes", "/newsletters"])
		self.assertEqual(panel.podar(filas, "Administrator"), filas)  # staff unchanged
		self.assertEqual(panel.podar(filas, self.usuario_cliente()), filas)  # a customer keeps everything
		self.assertEqual(panel.podar([], USUARIO_T1), [])

	def test_hook_muta_el_contexto(self):
		frappe.set_user(USUARIO_T1)
		try:
			contexto = frappe._dict(sidebar_items=self.filas_prueba())
			devuelto = panel.podar_menu_portal(contexto)
			self.assertEqual([d["route"] for d in contexto.sidebar_items], [d["route"] for d in devuelto["sidebar_items"]])
			self.assertNotIn("/rfq", [d["route"] for d in contexto.sidebar_items])
			self.assertIsNone(panel.podar_menu_portal(frappe._dict(sidebar_items=[])))
		finally:
			frappe.set_user("Administrator")

	def test_superficies_del_portal_sin_filas_stock(self):
		"""The pages where the stock sidebar renders: a carrier sees none of the stock Supplier rows, keeps ENFA's own
		Supplier rows; the staff still sees the stock rows (nothing pruned for them)."""
		filas = self.filas_menu()
		stock = {d["route"] for d in filas if d["role"] == "Supplier"} - panel.rutas_propias()
		self.assertTrue(stock, "Portal Settings carries no stock Supplier rows on this site")
		for ruta in ("/viajes-abiertos", "/mis-viajes", "/portal", "/rfq", "/supplier-quotations", "/purchase-orders",
		             "/purchase-invoices"):
			r = self.pagina(USUARIO_T1, ruta)
			self.assertEqual(r.status_code, 200, ruta)
			html = r.get_data(as_text=True)
			for s in stock:
				self.assertNotIn(f'href="{s}"', html, (ruta, s))
			self.assertIn('href="/viajes-abiertos"', html, ruta)
			self.assertIn('href="/cotizar-viaje"', html, ruta)
		html = self.html("Administrator", "/viajes-abiertos")
		for s in stock:
			self.assertIn(f'href="{s}"', html, s)

	def test_cliente_conserva_sus_filas(self):
		cliente = self.usuario_cliente()
		filas = self.filas_menu()
		propias_cliente = {d["route"] for d in filas if d["role"] == "Customer"}
		self.assertTrue(propias_cliente)
		html = self.html(cliente, "/mis-viajes")
		for ruta in propias_cliente:
			self.assertIn(f'href="{ruta}"', html, ruta)
		self.assertIn('href="/solicitar-viaje"', html)
