# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Public quote form /cotizar-flete (instructions-26121705): folio, Lead, WhatsApp link. Every test rolls back."""

from unittest.mock import patch
from urllib.parse import unquote

import frappe
from frappe.utils import add_days, getdate, today

from enfa_marketplace.api import public
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_public_api import SLUG, BasePublico
from enfa_marketplace.tests.test_whatsapp_api import TEL_T1

TEL_PROSPECTO = "+5215511110097"
TEL_PLATAFORMA = "+5215511110096"
FOLIO_RE = r"^KOR-[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{6}$"


class TestCotizadorPublico(BasePublico):
	def setUp(self):
		super().setUp()
		fijar_canal("canal_cotizador", None)  # the platform's CTA channel: no number unless a test sets one

	def estimado(self, km=300, precio=10000):
		return frappe._dict(distancia_km=km, duracion_horas=km / 60, casetas=0, casetas_api=0, incluye_casetas=False,
		                    fuente="OpenStreetMap (sin casetas)", costo_total=8000, precio_estimado=precio, moneda="MXN")

	def cotizar(self, estimado=None, **kw):
		args = {"origen": "Querétaro, Qro.", "destino": "León, Gto.", "tipo_de_unidad": self.unidad_con_costos()}
		args.update(kw)
		with patch("enfa_marketplace.estimacion.calcular_estimado", return_value=estimado or self.estimado()):
			frappe.set_user("Guest")
			try:
				return public.cotizar_publico(**args)
			finally:
				frappe.set_user("Administrator")

	def cf(self, folio):
		return frappe.get_doc("Cotizacion Flete", {"custom_folio_publico": folio})

	def test_es_para_invitados(self):
		self.assertIn(public.cotizar_publico, frappe.guest_methods)

	def test_desde_pagina_del_transportista(self):
		r = self.cotizar(transportista=SLUG.upper(), nombre="ZZ Prospecto", telefono="+52 1 55 1111 0097",
		                 fecha=add_days(today(), 4), carga="Cajas")
		self.assertTrue(r["ok"], r)
		self.assertRegex(r["folio"], FOLIO_RE)
		cf = self.cf(r["folio"])
		self.assertEqual((cf.custom_origen_publico, cf.custom_transportista_slug, cf.docstatus, cf.estado, cf.cliente),
		                 ("Widget", SLUG, 1, "Enviada", None))
		self.assertEqual(getdate(cf.vigencia_hasta), getdate(add_days(today(), public.VIGENCIA_DIAS_PUBLICA)))
		self.assertEqual(r["precio_estimado"], round(cf.precio_sugerido, 2))
		self.assertTrue(r["precio_estimado"] > 0)
		lead = frappe.get_doc("Lead", {"custom_folio_cotizacion": r["folio"]})
		self.assertEqual((lead.mobile_no, lead.custom_origen_widget, lead.custom_transportista_slug),
		                 (TEL_PROSPECTO, "Widget", SLUG))
		# no platform number configured: the carrier's public WhatsApp, message with the folio
		texto = unquote(r["whatsapp_url"])
		self.assertIn("phone=" + TEL_T1.lstrip("+"), texto)
		self.assertIn(f"Folio: {r['folio']}", texto)
		self.assertIn("coticé la ruta Querétaro, Qro. → León, Gto.", texto)
		self.assertIn("Quiero que me atiendan por WhatsApp", texto)

	def test_numero_de_la_plataforma(self):
		# instructions-26121715: the carrier's own number first; the platform's only when the carrier has none
		fijar_canal("canal_cotizador", TEL_PLATAFORMA)
		self.assertIn("phone=" + TEL_T1.lstrip("+"), self.cotizar(transportista=SLUG)["whatsapp_url"])
		self.assertIn("phone=" + TEL_PLATAFORMA.lstrip("+"), self.cotizar()["whatsapp_url"])  # no carrier
		frappe.db.set_value("Supplier", self.t1, {"custom_whatsapp_publico": None, "custom_whatsapp": None})
		self.assertIn("phone=" + TEL_PLATAFORMA.lstrip("+"), self.cotizar(transportista=SLUG)["whatsapp_url"])

	def test_sin_transportista(self):
		r = self.cotizar()
		cf = self.cf(r["folio"])
		self.assertEqual((cf.custom_origen_publico, cf.custom_transportista_slug), ("Portal", None))
		self.assertIsNone(r["whatsapp_url"])  # no platform number and no carrier
		self.assertFalse(r["lead"])
		r = self.cotizar(transportista="no-existe-zz")
		self.assertEqual(self.cf(r["folio"]).custom_transportista_slug, None)

	def test_busqueda_por_folio_nuevo(self):
		r = self.cotizar(transportista=SLUG, telefono=TEL_PROSPECTO)
		frappe.set_user("Guest")
		try:
			b = public.buscar_folio_publico(r["folio"].lower())
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(b["cotizacion"]["name"], self.cf(r["folio"]).name)
		self.assertEqual(b["cotizacion"]["origen"], "Querétaro, Qro.")
		self.assertEqual(set(b["lead"]), {"name"})  # guests never see contact data

	def test_prospecto_que_regresa(self):
		r1 = self.cotizar(telefono=TEL_PROSPECTO, email="zz.regresa@example.com")
		r2 = self.cotizar(telefono=TEL_PROSPECTO, email="zz.regresa@example.com", destino="CDMX")
		self.assertEqual(frappe.db.count("Lead", {"mobile_no": TEL_PROSPECTO}), 1)
		self.assertEqual(frappe.db.get_value("Lead", {"mobile_no": TEL_PROSPECTO}, "custom_folio_cotizacion"), r2["folio"])
		self.assertNotEqual(r1["folio"], r2["folio"])

	def test_sin_ruta_o_sin_tarifa_no_crea_cotizacion(self):
		antes = frappe.db.count("Cotizacion Flete")
		unidad = self.unidad_con_costos()
		with patch("enfa_marketplace.estimacion.calcular_estimado", return_value=None):
			frappe.set_user("Guest")
			try:
				r = public.cotizar_publico("Nowhere", "Nada", unidad)
			finally:
				frappe.set_user("Administrator")
		self.assertFalse(r["ok"])
		self.assertFalse(self.cotizar(estimado=self.estimado(precio=0))["ok"])
		self.assertEqual(frappe.db.count("Cotizacion Flete"), antes)

	def test_cotizacion_publica_pide_cliente_para_viaje(self):
		# a folio quote is an estimate without a trip (instructions-26121805): Enviada, never Cotizada, and it opens
		# a trip only for a known customer
		cf = self.cf(self.cotizar()["folio"])
		self.assertEqual((cf.docstatus, cf.estado, cf.viaje), (1, "Enviada", None))
		for estado in ("Cotizada", "Aceptada"):
			cf.reload()
			cf.estado = estado
			self.assertRaises(frappe.ValidationError, cf.save)

	def test_validaciones(self):
		self.assertRaises(frappe.ValidationError, self.cotizar, sitio_web="http://spam")
		self.assertRaises(frappe.ValidationError, self.cotizar, telefono="12345")
		self.assertRaises(frappe.ValidationError, self.cotizar, email="no-es-correo")
		self.assertRaises(frappe.ValidationError, self.cotizar, fecha=add_days(today(), -1))
		self.assertRaises(frappe.ValidationError, self.cotizar, tipo_de_unidad="No Existe")
		self.assertRaises(frappe.ValidationError, self.cotizar, origen=" ")

	def pagina(self, ruta):
		from frappe.utils import set_request
		from frappe.website.serve import get_response

		from urllib.parse import parse_qsl, urlsplit

		frappe.set_user("Guest")
		set_request(method="GET", path=ruta)
		frappe.local.form_dict = frappe._dict(parse_qsl(urlsplit(ruta).query))  # app.init_request does this normally
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def test_pagina_publica(self):
		frappe.get_doc({"doctype": "Ruta Transportista", "supplier": self.t1, "origen": "Querétaro, Qro.", "destino": "<b>León</b>",
		                "tipo_de_unidad": self.unidad, "tarifa_base": 97531.86}).insert()
		r = self.pagina(f"/cotizar-flete?transportista={SLUG}")
		html = r.get_data(as_text=True)
		self.assertEqual(r.status_code, 200)
		self.assertIn("Quiero que me atiendan por WhatsApp", html)
		self.assertIn('"slug": "' + SLUG, html)
		self.assertNotIn("97531", html)  # no carrier prices on the public page
		self.assertNotIn("<b>León</b>", html)  # tojson escapes < and > in the embedded data
		self.assertEqual(self.pagina("/cotizar-flete").status_code, 200)
