# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Public carrier page and public quote folio (instructions-26121701). Every test rolls back its records."""

import frappe

from enfa_marketplace.api import public
from enfa_marketplace.tests.test_whatsapp_api import BOT, TEL_T1, BaseWhatsApp

SLUG = "test-enfa-v5-t1"
TEL_PUBLICO = "+5215511110099"
FOLIO = "ZZT-0001"


class BasePublico(BaseWhatsApp):
	def setUp(self):
		super().setUp()
		frappe.db.set_value(
			"Supplier", self.t1, {"custom_slug": SLUG, "custom_public_enabled": 1, "custom_plan": "Gratis"}
		)

	def como(self, usuario, metodo, **kw):
		frappe.set_user(usuario)
		try:
			return getattr(public, metodo)(**kw)
		finally:
			frappe.set_user("Administrator")


class TestTransportistaPublico(BasePublico):
	def test_metodos_para_invitados(self):
		self.assertIn(public.get_transportista_publico, frappe.guest_methods)
		self.assertIn(public.buscar_folio_publico, frappe.guest_methods)
		self.assertNotIn(public.validar_pagina_publica, frappe.whitelisted)

	def test_landing_invitado(self):
		r = self.como("Guest", "get_transportista_publico", slug=SLUG.upper())
		self.assertEqual(r["supplier"]["name"], self.t1)
		self.assertEqual(r["supplier"]["whatsapp"], TEL_T1)
		self.assertNotIn("custom_whatsapp", r["supplier"])
		self.assertFalse(r["features"]["carta_porte"])
		self.assertTrue(r["features"]["cotizar_viaje"])

	def test_whatsapp_publico_oculta_el_privado(self):
		frappe.db.set_value("Supplier", self.t1, "custom_whatsapp_publico", TEL_PUBLICO)
		r = self.como("Guest", "get_transportista_publico", slug=SLUG)
		self.assertEqual(r["supplier"]["whatsapp"], TEL_PUBLICO)
		self.assertNotIn(TEL_T1, frappe.as_json(r))

	def test_vehiculos_sin_placas(self):
		v = frappe.get_doc(
			{"doctype": "Vehicle", "license_plate": "ZZT-PUB-1", "make": "K", "model": "T", "last_odometer": 0,
			 "fuel_type": "Diesel", "uom": "Nos", "custom_transportista": self.t1, "custom_tipo_de_unidad": self.unidad}
		).insert()
		r = self.como("Guest", "get_transportista_publico", slug=SLUG)
		self.assertIn(self.unidad, [x["tipo_de_unidad"] for x in r["vehiculos"]])
		self.assertNotIn(v.name, frappe.as_json(r))

	def test_pagina_apagada_o_slug_desconocido(self):
		frappe.db.set_value("Supplier", self.t1, "custom_public_enabled", 0)
		self.assertRaises(frappe.DoesNotExistError, self.como, "Guest", "get_transportista_publico", slug=SLUG)
		self.assertRaises(frappe.DoesNotExistError, self.como, "Guest", "get_transportista_publico", slug="no-existe-zz")
		self.assertRaises(frappe.ValidationError, self.como, "Guest", "get_transportista_publico", slug="a b/c")

	def test_planes(self):
		self.assertFalse(public.features_por_plan(None)["widget_embebible"])
		pro = public.features_por_plan("Pro")
		self.assertTrue(pro["carta_porte"] and pro["widget_embebible"])
		self.assertFalse(pro["api_acceso"])
		self.assertTrue(public.features_por_plan("Premium")["api_acceso"])
		self.assertEqual(set(pro), set(public.features_por_plan("Gratis")))

	def test_validar_slug_y_whatsapp(self):
		s = frappe.get_doc("Supplier", self.t1)
		s.custom_slug = " Mi-Transporte-ZZ "
		s.custom_whatsapp_publico = "+52 1 55 1111 0099"
		s.save()
		self.assertEqual((s.custom_slug, s.custom_whatsapp_publico), ("mi-transporte-zz", TEL_PUBLICO))
		s.custom_slug = "mal slug!"
		self.assertRaises(frappe.ValidationError, s.save)
		s.custom_slug = None
		self.assertRaises(frappe.ValidationError, s.save)  # page enabled without slug
		s.reload()
		s.custom_whatsapp_publico = "5511110099"
		self.assertRaises(frappe.ValidationError, s.save)


class TestFolioPublico(BasePublico):
	def cotizacion(self):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.test_cotizacion_flete import _doc

		cf = _doc(cliente=self.cliente, origen="Saltillo, Coah.", destino="Monterrey, NL",
		          tipo_de_unidad=self.unidad, tarifas_manuales=1)
		cf.custom_folio_publico = FOLIO
		return cf.insert()

	def lead(self):
		return frappe.get_doc(
			{"doctype": "Lead", "first_name": "ZZ Prospecto", "mobile_no": "+5215511110098",
			 "email_id": "zz.prospecto@example.com", "custom_folio_cotizacion": FOLIO}
		).insert(ignore_permissions=True)

	def test_invitado_sin_datos_personales(self):
		cf, lead = self.cotizacion(), self.lead()
		r = self.como("Guest", "buscar_folio_publico", folio=FOLIO.lower())
		self.assertEqual(r["cotizacion"]["name"], cf.name)
		self.assertEqual(r["cotizacion"]["origen"], "Saltillo, Coah.")
		self.assertNotIn("cliente", r["cotizacion"])
		self.assertEqual(r["lead"], {"name": lead.name})
		self.assertNotIn("example.com", frappe.as_json(r))

	def test_bot_con_detalle(self):
		self.cotizacion(), self.lead()
		r = self.como(BOT, "buscar_folio_publico", folio=FOLIO)
		self.assertEqual(r["cotizacion"]["cliente"], self.cliente)
		self.assertEqual(r["lead"]["email_id"], "zz.prospecto@example.com")

	def test_folio_desconocido_o_invalido(self):
		vacio = {"cotizacion": None, "lead": None}
		self.assertEqual(self.como("Guest", "buscar_folio_publico", folio="ZZT-9999"), vacio)
		self.assertEqual(self.como("Guest", "buscar_folio_publico", folio="' OR 1=1 --"), vacio)
		self.assertEqual(self.como("Guest", "buscar_folio_publico", folio=""), vacio)

	def test_folio_unico(self):
		self.cotizacion()
		self.assertRaises(frappe.UniqueValidationError, self.cotizacion)


class TestPaginaTransportista(BasePublico):
	def pagina(self, ruta):
		"""Render a route as a guest. Dynamic route rules only resolve inside a request, so build one."""
		from frappe.utils import set_request
		from frappe.website.serve import get_response

		frappe.set_user("Guest")
		frappe.flags.redirect_location = None
		set_request(method="GET", path=ruta)
		try:
			return get_response()
		finally:
			del frappe.local.request  # the rate limiter and other tests check for a request
			frappe.set_user("Administrator")

	def test_pagina_publica(self):
		for ruta in (f"/transportista/{SLUG}", f"/transportista/{SLUG}/landscape"):
			r = self.pagina(ruta)
			html = r.get_data(as_text=True)
			self.assertEqual(r.status_code, 200, ruta)
			self.assertIn('class="t-name"', html)
			self.assertIn("phone=" + TEL_T1.lstrip("+"), html)
			self.assertIn(f'href="/login?redirect-to=%2Fsolicitar-viaje%2Fnew%3Ftransportista%3D{SLUG}"', html)

	def test_escapa_datos_del_transportista(self):
		frappe.db.set_value("Supplier", self.t1, {
			"custom_descripcion_publica": '<script>alert("x")</script>',
			"custom_color": "red;}</style><script>alert(1)</script>",
		})
		html = self.pagina(f"/transportista/{SLUG}").get_data(as_text=True)
		self.assertNotIn("<script>alert", html)
		self.assertIn("&lt;script&gt;", html)
		self.assertIn("--accent: #f97316", html)

	def test_no_encontrado_redirige_temporal(self):
		frappe.db.set_value("Supplier", self.t1, "custom_public_enabled", 0)
		r = self.pagina(f"/transportista/{SLUG}")
		self.assertEqual(r.status_code, 302)
		self.assertTrue(r.headers["Location"].endswith("/transportista-no-encontrado"))
