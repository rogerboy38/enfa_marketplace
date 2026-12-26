# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Embeddable quote widget (instructions-26121713/14): /widget/cotizar, cotizar_widget (lead-first, folio, no Viaje),
the loader script and the embed section of the operation page. Every test rolls back."""

import json
import secrets
from unittest.mock import patch
from urllib.parse import unquote

import frappe
from frappe.utils import add_days, getdate, today

from enfa_marketplace.api import public
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_cotizador_publico import FOLIO_RE
from enfa_marketplace.tests.test_public_api import SLUG, BasePublico
from enfa_marketplace.tests.test_whatsapp_api import TEL_T1

EMAIL = "zz.widget@example.com"
PROHIBIDO = ("costo", "comision", "precio_cliente", "tarifa_base", "margen")


class TestWidget(BasePublico):
	def setUp(self):
		super().setUp()
		fijar_canal("canal_cotizador", None)  # the platform's CTA channel: no number unless a test sets one
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Pro")  # the embeddable widget is a paid feature

	def estimado(self, km=300, precio=10000):
		return frappe._dict(distancia_km=km, duracion_horas=km / 60, casetas=0, casetas_api=0, incluye_casetas=False,
		                    fuente="OpenStreetMap (sin casetas)", costo_total=8000, precio_estimado=precio, moneda="MXN")

	def cotizar(self, estimado="default", **kw):
		args = {"nombre": "Ana Widget ZZ", "email": EMAIL, "origen": "Querétaro, Qro.", "destino": "León, Gto.",
		        "tipo_de_unidad": self.unidad_con_costos(), "transportista": SLUG, "fecha": add_days(today(), 3)}
		args.update(kw)
		with patch("enfa_marketplace.estimacion.calcular_estimado",
		           return_value=self.estimado() if estimado == "default" else estimado), patch(
			"enfa_marketplace.api.public.dominio_recibe_correo", return_value=True
		):
			frappe.set_user("Guest")
			try:
				return public.cotizar_widget(**args)
			finally:
				frappe.set_user("Administrator")

	def test_es_para_invitados(self):
		self.assertIn(public.cotizar_widget, frappe.guest_methods)
		self.assertIn(public.cotizador_js, frappe.guest_methods)

	def test_lead_primero_folio_sin_viaje(self):
		viajes = frappe.db.count("Viaje")
		r = self.cotizar(notas="Cajas", peso_kg="1500")
		self.assertTrue(r["ok"] and r["priced"], r)
		self.assertRegex(r["folio"], FOLIO_RE)
		self.assertIsNone(r["viaje"])
		self.assertEqual(frappe.db.count("Viaje"), viajes)  # no open trips from anonymous visitors
		cf = frappe.get_doc("Cotizacion Flete", r["cotizacion"])
		self.assertEqual((cf.custom_folio_publico, cf.custom_origen_publico, cf.custom_transportista_slug, cf.docstatus,
		                  cf.estado, cf.cliente, cf.viaje), (r["folio"], "Widget", SLUG, 1, "Enviada", None, None))
		self.assertEqual(r["precio_sugerido"], round(cf.precio_sugerido, 2))
		self.assertIn("1,500 kg", cf.carga)
		self.assertEqual((r["moneda"], r["distancia_km"], r["tipo_de_unidad"], r["fecha"]),
		                 ("MXN", 300, self.unidad_con_costos(), str(getdate(add_days(today(), 3)))))
		lead = frappe.get_doc("Lead", {"email_id": EMAIL})
		self.assertEqual((lead.lead_name, lead.custom_folio_cotizacion, lead.custom_origen_widget, lead.custom_transportista_slug),
		                 ("Ana Widget ZZ", r["folio"], "Widget", SLUG))
		# Victoria's exact WhatsApp text, to the carrier's public number (no platform number configured)
		texto = unquote(r["whatsapp_url"])
		self.assertTrue(r["whatsapp_url"].startswith("https://api.whatsapp.com/send/?phone=" + TEL_T1.lstrip("+") + "&text="))
		self.assertTrue(r["whatsapp_url"].endswith("&type=phone_number&app_absent=0"))
		self.assertIn(
			f"Hola, soy Ana Widget ZZ. Coticé la Ruta: Querétaro, Qro. → León, Gto. • Unidad: {self.unidad_con_costos()} • "
			f"Fecha de carga: {public.fecha_larga(add_days(today(), 3))} • Folio: {r['folio']} "
			"¿Me pueden confirmar la tarifa final y disponibilidad por favor?",
			texto,
		)
		self.assertNotIn("10000", texto)  # no price in the message
		# instructions-26121715: the carrier's own number wins over the platform's; the platform only as fallback
		fijar_canal("canal_cotizador", "+5215511110096")
		self.assertIn("phone=" + TEL_T1.lstrip("+"), self.cotizar()["whatsapp_url"])
		frappe.db.set_value("Supplier", self.t1, "custom_whatsapp_publico", "+528712054399")
		self.assertIn("phone=528712054399&", self.cotizar()["whatsapp_url"])
		frappe.db.set_value("Supplier", self.t1, {"custom_whatsapp_publico": None, "custom_whatsapp": None})
		self.assertIn("phone=5215511110096&", self.cotizar()["whatsapp_url"])
		for palabra in PROHIBIDO:
			self.assertFalse([k for k in r if palabra in k], palabra)
		self.assertNotIn(str(round(cf.costo_total)), json.dumps(r))

	def test_sin_tarifa_guarda_lead_y_folio(self):
		for estimado in (self.estimado(precio=0), None):
			r = self.cotizar(estimado=estimado, email=f"zz.sintarifa{secrets.token_hex(3)}@example.com")
			self.assertEqual((r["ok"], r["priced"], r["cotizacion"], r["precio_sugerido"]), (True, False, None, None))
			self.assertRegex(r["folio"], FOLIO_RE)
			self.assertIn("Folio: " + r["folio"], unquote(r["whatsapp_url"]))
			lead = frappe.db.get_value("Lead", {"custom_folio_cotizacion": r["folio"]}, "name")
			self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Lead", "reference_name": lead,
			                                             "content": ["like", "%Solicitud sin tarifa " + r["folio"] + "%"]}))
			frappe.set_user("Guest")
			try:
				b = public.buscar_folio_publico(r["folio"])
			finally:
				frappe.set_user("Administrator")
			self.assertEqual((b["cotizacion"], b["lead"]), (None, {"name": lead}))
		self.assertEqual(self.cotizar(estimado=self.estimado(precio=0))["distancia_km"], 300)

	def test_mismo_correo_un_lead(self):
		r1, r2 = self.cotizar(), self.cotizar(destino="CDMX", email=EMAIL.upper())
		self.assertNotEqual(r1["folio"], r2["folio"])
		self.assertEqual(frappe.db.count("Lead", {"email_id": EMAIL}), 1)
		self.assertEqual(frappe.db.get_value("Lead", {"email_id": EMAIL}, "custom_folio_cotizacion"), r2["folio"])
		frappe.set_user("Guest")
		try:
			b = public.buscar_folio_publico(r2["folio"])
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(b["cotizacion"]["name"], r2["cotizacion"])
		self.assertEqual(set(b["lead"]), {"name"})

	def test_validaciones_nada_se_guarda(self):
		leads, cfs = frappe.db.count("Lead"), frappe.db.count("Cotizacion Flete")
		for kw in ({"nombre": " "}, {"email": ""}, {"email": "no-es-correo"}, {"destino": "querétaro, qro."},
		           {"origen": " "}, {"fecha": add_days(today(), -1)}, {"fecha": "no-fecha"}, {"peso_kg": "abc"},
		           {"peso_kg": -5}, {"peso_kg": 90000}, {"tipo_de_unidad": "No Existe"}, {"sitio_web": "http://spam"}):
			self.assertRaises(frappe.ValidationError, self.cotizar, **kw)
		self.assertEqual((frappe.db.count("Lead"), frappe.db.count("Cotizacion Flete")), (leads, cfs))
		r = self.cotizar(transportista="no-existe-zz")
		self.assertEqual(frappe.db.get_value("Cotizacion Flete", r["cotizacion"], "custom_origen_publico"), "Portal")

	def test_limite_por_ip_429(self):
		from frappe.utils import set_request

		ip = "10.%d.%d.%d" % tuple(secrets.randbelow(250) + 1 for _ in range(3))
		set_request(method="POST", path="/api/method/enfa_marketplace.api.public.cotizar_widget")
		frappe.local.request_ip = ip
		frappe.local.form_dict = frappe._dict(cmd="enfa_marketplace.api.public.cotizar_widget")
		try:
			for _i in range(10):
				self.cotizar(email=f"zz.rl{_i}@example.com")
			with self.assertRaises(frappe.RateLimitExceededError) as e:
				self.cotizar(email="zz.rl10@example.com")
			self.assertEqual(e.exception.http_status_code, 429)
		finally:
			frappe.cache.delete_value(f"rl:enfa_marketplace.api.public.cotizar_widget:{ip}:600")
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()

	def test_iconos(self):
		for nombre, icono in (("Tortón · 3 ejes", "torton"), ("Rabón · 2 ejes", "rabon"), ("Tráiler caja seca 53'", "trailer"),
		                      ("Tráiler caja seca 48'", "trailer48"), ("Plataforma 48'", "plataforma"), ("Thermo 53'", "refrigerado"),
		                      ("Portacontenedor", "portacontenedor"), ("Lowboy cama baja", "lowboy"),
		                      ("Full doble remolque", "full"), ("Camioneta · 3.5 ton", "rabon")):
			self.assertEqual(public.icono_unidad(nombre), icono, nombre)
		self.assertEqual(public.fecha_larga("2026-12-18"), "viernes, 18 de diciembre de 2026")
		self.assertEqual(public.fecha_larga(None), "fecha por confirmar")

	def pagina(self, ruta, usuario="Guest"):
		from urllib.parse import parse_qsl, urlsplit

		from frappe.utils import set_request
		from frappe.website.serve import get_response

		frappe.set_user(usuario)
		set_request(method="GET", path=ruta)
		frappe.local.form_dict = frappe._dict(parse_qsl(urlsplit(ruta).query))
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def test_pagina_widget(self):
		frappe.db.set_value("Vehicle", self.v1, "custom_tipo_de_unidad", self.unidad)
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Premium")
		ruta = frappe.db.get_value("Web Page", {"route": "privacidad"}, "name")
		if ruta:
			frappe.db.set_value("Web Page", ruta, "published", 0)  # start without a published notice (rolled back)
		r = self.pagina(f"/widget/cotizar?transportista={SLUG}&embed=1")
		html = r.get_data(as_text=True)
		self.assertEqual(r.status_code, 200)
		nombre = frappe.db.get_value("Supplier", self.t1, "supplier_name")
		self.assertIn(json.dumps(nombre), html)
		self.assertNotIn("Cotizador desarrollado por", html)  # paid plans hide the Kordinia credit
		self.assertIn('class="embed modo-hero"', html)
		for chrome in ("navbar", "web-footer", "page-header"):
			self.assertNotIn(chrome, html)  # standalone: no site header or footer
		for palabra in PROHIBIDO:
			self.assertNotIn(palabra, html.lower().replace("comisión", ""))
		datos = json.loads(html.split("var D = ", 1)[1].split(";\n", 1)[0])
		self.assertEqual(datos["slug"], SLUG)
		self.assertEqual(datos["unidades"][0]["name"], self.unidad)  # the carrier's own unit first
		self.assertNotIn("Aviso de privacidad", html)  # no published /privacidad page
		html = self.pagina(f"/widget/cotizar?transportista={SLUG}&embed=1&modo=popup").get_data(as_text=True)
		self.assertIn('class="embed modo-popup"', html)
		# Gratis: no embeddable widget, only its /cotizar-flete link
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")
		r = self.pagina(f"/widget/cotizar?transportista={SLUG}&embed=1")
		self.assertEqual((r.status_code, r.headers["Location"].split("/", 3)[-1]), (302, f"cotizar-flete?transportista={SLUG}"))
		r = self.pagina("/widget/cotizar?transportista=no-existe-zz")
		self.assertEqual((r.status_code, r.headers["Location"].rsplit("/", 1)[-1]), (302, "transportista-no-encontrado"))
		# the platform's own widget (no carrier) shows the Kordinia credit; the privacy link once /privacidad is published
		if ruta:
			frappe.db.set_value("Web Page", ruta, "published", 1)
		else:
			frappe.get_doc({"doctype": "Web Page", "title": "Aviso de privacidad ZZ", "route": "privacidad", "published": 1,
			                "content_type": "Rich Text", "main_section": "<p>ZZ</p>"}).insert()
		r = self.pagina("/widget/cotizar")
		html = r.get_data(as_text=True)
		self.assertEqual(r.status_code, 200)
		self.assertIn("Cotizador desarrollado por", html)
		self.assertIn('href="/privacidad" target="_blank" rel="noopener">Aviso de privacidad</a>', html)
		# the existing pages are unaffected
		self.assertEqual(self.pagina(f"/cotizar-flete?transportista={SLUG}").status_code, 200)
		self.publicar_pagina()  # Landing P2: the public page needs a published snapshot
		self.assertEqual(self.pagina(f"/transportista/{SLUG}").status_code, 200)

	def test_encabezados_marco(self):
		from werkzeug.wrappers import Request, Response

		from enfa_marketplace.encabezados import encabezados_marco

		def respuesta(ruta, xfo=None):
			resp = Response("x")
			if xfo:
				resp.headers["X-Frame-Options"] = xfo
			encabezados_marco(resp, Request.from_values(path=ruta))
			return resp.headers

		for ruta in ("/widget/cotizar", "/widget/cotizar/", "/transportista-no-encontrado"):
			h = respuesta(ruta, xfo="SAMEORIGIN")
			self.assertEqual((h.get("X-Frame-Options"), h.get("Content-Security-Policy")), (None, "frame-ancestors *"), ruta)
		for ruta in ("/app/supplier", "/cotizar-flete", f"/transportista/{SLUG}/operacion", "/api/method/ping"):
			h = respuesta(ruta)
			self.assertEqual((h.get("X-Frame-Options"), h.get("Content-Security-Policy")), ("SAMEORIGIN", None), ruta)
		self.assertIn("enfa_marketplace.encabezados.encabezados_marco", frappe.get_hooks("after_request"))

	def test_correo_desechable_y_mx(self):
		import dns.exception
		import dns.resolver

		leads = frappe.db.count("Lead")
		frappe.db.set_single_value("ENFA Settings", "dominios_correo_desechable", "# comentario\nmailinator.com\nyopmail.com")
		for correo in ("zz@mailinator.com", "zz@sub.yopmail.com"):
			self.assertRaises(frappe.ValidationError, public.validar_dominio_correo, correo)
		with patch("enfa_marketplace.api.public.dominio_recibe_correo", return_value=False):
			self.assertRaises(frappe.ValidationError, public.validar_dominio_correo, "zz@no-recibe.example")
		with patch("enfa_marketplace.api.public.dominio_recibe_correo", return_value=True):
			public.validar_dominio_correo("zz@empresa.com.mx")
		self.assertEqual(frappe.db.count("Lead"), leads)
		# the widget refuses before saving anything
		args = {"nombre": "Ana ZZ", "email": "zz@mailinator.com", "origen": "A", "destino": "B", "tipo_de_unidad": self.unidad_con_costos()}
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.ValidationError, public.cotizar_widget, **args)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Lead"), leads)

		# DNS answers: NXDOMAIN / null MX / no MX and no address → no mail; timeouts fail open; results cached
		def dominio(nombre, efecto):
			frappe.cache.delete_value(f"enfa_marketplace:dominio_mx:{nombre}")
			with patch("dns.resolver.resolve", side_effect=efecto):
				return public.dominio_recibe_correo(nombre)

		mx = lambda destino: [frappe._dict(exchange=destino)]
		self.assertTrue(dominio("zz-mx.test", lambda d, t, lifetime: mx("mx1.zz-mx.test.")))
		self.assertFalse(dominio("zz-nullmx.test", lambda d, t, lifetime: mx(".")))
		self.assertFalse(dominio("zz-nx.test", dns.resolver.NXDOMAIN()))

		def sin_mx_con_a(d, tipo, lifetime):
			if tipo == "MX":
				raise dns.resolver.NoAnswer()
			return ["1.2.3.4"]

		self.assertTrue(dominio("zz-a.test", sin_mx_con_a))
		self.assertFalse(dominio("zz-nada.test", dns.resolver.NoAnswer()))
		self.assertTrue(dominio("zz-timeout.test", dns.exception.Timeout()))
		self.assertFalse(frappe.cache.get_value("enfa_marketplace:dominio_mx:zz-timeout.test"))  # failures not cached
		with patch("dns.resolver.resolve", side_effect=AssertionError("cached")):
			self.assertFalse(public.dominio_recibe_correo("zz-nx.test"))

	def test_loader(self):
		resp = public.cotizador_js(SLUG.upper())
		js = resp.get_data(as_text=True)
		self.assertEqual(resp.mimetype, "application/javascript")
		config = json.loads(js.rsplit("})(", 1)[1].rsplit(");", 1)[0])
		self.assertEqual((config["slug"], config["base"]), (SLUG, public.url_publica()))
		if frappe.local.conf.host_name:  # get_url would append the bench port in developer mode
			self.assertEqual(config["base"], frappe.local.conf.host_name.rstrip("/"))
		self.assertTrue(config["origen"].startswith("http"))
		self.assertIn("/widget/cotizar?transportista=", js)
		self.assertTrue(public.cotizador_js("no-existe-zz").get_data(as_text=True).rstrip().endswith("})(null);"))
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")  # no widget_embebible: the loader does nothing
		self.assertTrue(public.cotizador_js(SLUG).get_data(as_text=True).rstrip().endswith("})(null);"))

	def test_seccion_embed_en_operacion(self):
		from enfa_marketplace.tests.test_operacion import USUARIO_T1, BaseOperacion

		BaseOperacion.usuario_portal(self, USUARIO_T1, self.t1)
		html = self.pagina(f"/transportista/{SLUG}/operacion", usuario=USUARIO_T1).get_data(as_text=True)
		self.assertIn("Comparte tu cotizador", html)
		self.assertIn("WhatsApp para cotizaciones", html)
		self.assertIn(f"/widget/cotizar?transportista={SLUG}&amp;embed=1", html)
		self.assertIn(f"/api/method/enfa_marketplace.api.public.cotizador_js?transportista={SLUG}", html)
		self.assertIn(f"/cotizar-flete?transportista={SLUG}", html)
		if frappe.local.conf.host_name:
			self.assertIn(f'src="{frappe.local.conf.host_name.rstrip("/")}/widget/cotizar', html)
		# Gratis: the direct link only, no snippet
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")
		html = self.pagina(f"/transportista/{SLUG}/operacion", usuario=USUARIO_T1).get_data(as_text=True)
		self.assertIn(f"/cotizar-flete?transportista={SLUG}", html)
		self.assertIn("planes Pro y Premium", html)
		self.assertNotIn("/widget/cotizar?", html)
		self.assertNotIn("cotizador_js", html)

	def test_periodo_de_gracia(self):
		"""Option 1B (instructions-26121802): a grace date opens the widget on Gratis; once over, the portal banner."""
		from enfa_marketplace.tests.test_operacion import USUARIO_T1, BaseOperacion

		BaseOperacion.usuario_portal(self, USUARIO_T1, self.t1)
		banner = "Tu periodo de prueba del widget terminó. Actualiza a Pro para mantenerlo."

		def caso(plan, gracia):
			frappe.db.set_value("Supplier", self.t1, {"custom_plan": plan, "custom_widget_grace_until": gracia})
			r = self.pagina(f"/widget/cotizar?transportista={SLUG}&embed=1")
			loader = public.cotizador_js(SLUG).get_data(as_text=True).rstrip()
			html = self.pagina(f"/transportista/{SLUG}/operacion", usuario=USUARIO_T1).get_data(as_text=True)
			return public.estado_widget(self.t1), r, not loader.endswith("})(null);"), html

		# Gratis + grace in the future (and today, inclusive): the widget renders, no banner
		for gracia in (add_days(today(), 30), today()):
			estado, r, con_loader, html = caso("Gratis", gracia)
			self.assertEqual((estado.habilitado, estado.gracia_expirada), (True, False), gracia)
			self.assertEqual(r.status_code, 200)
			self.assertTrue(con_loader)
			self.assertIn("/widget/cotizar?", html)
			self.assertNotIn(banner, html)
		self.assertIn("Cotizador desarrollado por", r.get_data(as_text=True))  # grace does not hide the credit

		# Gratis + grace in the past: back to the direct link, banner on the portal
		estado, r, con_loader, html = caso("Gratis", add_days(today(), -1))
		self.assertEqual((estado.habilitado, estado.gracia_expirada), (False, True))
		self.assertEqual((r.status_code, r.headers["Location"].split("/", 3)[-1]), (302, f"cotizar-flete?transportista={SLUG}"))
		self.assertFalse(con_loader)
		self.assertIn(banner, html)
		self.assertNotIn("/widget/cotizar?", html)

		# Gratis without grace: normal gating, no banner
		estado, r, con_loader, html = caso("Gratis", None)
		self.assertEqual((estado.habilitado, estado.gracia_expirada), (False, False))
		self.assertEqual(r.status_code, 302)
		self.assertNotIn(banner, html)

		# Pro (even with a past grace date): the plan includes the widget, no banner
		for gracia in (None, add_days(today(), -1)):
			estado, r, con_loader, html = caso("Pro", gracia)
			self.assertEqual((estado.habilitado, estado.gracia_expirada), (True, False), gracia)
			self.assertEqual(r.status_code, 200)
			self.assertTrue(con_loader)
			self.assertNotIn(banner, html)


class TestWhatsAppPublico(BasePublico):
	"""instructions-26121715: the carrier edits the WhatsApp number where quote requests arrive."""

	def setUp(self):
		super().setUp()
		from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2, BaseOperacion

		BaseOperacion.usuario_portal(self, USUARIO_T1, self.t1)
		BaseOperacion.usuario_portal(self, USUARIO_T2, self.t2)
		self.u1, self.u2 = USUARIO_T1, USUARIO_T2

	def guardar(self, usuario, **kw):
		from enfa_marketplace.api import portal

		frappe.set_user(usuario)
		try:
			return portal.guardar_whatsapp_publico(**kw)
		finally:
			frappe.set_user("Administrator")

	def test_normaliza_mexico(self):
		from enfa_marketplace.api.portal import whatsapp_mexico

		for entrada in ("871 205 4358", "8712054358", "+52 871 205 4358", "52 (871) 205-4358", "+521 871 205 4358", "5218712054358"):
			self.assertEqual(whatsapp_mexico(entrada), "+528712054358", entrada)
		self.assertIsNone(whatsapp_mexico("  "))
		for mala in ("12345", "+1 415 555 0100", "0712054358", "871205435x", "+52 871 205 43581"):
			self.assertRaises(frappe.ValidationError, whatsapp_mexico, mala)

	def test_guardar_auditado_y_en_vivo(self):
		r = self.guardar(self.u1, slug=SLUG, whatsapp="871 205 4399")
		self.assertEqual((r["ok"], r["whatsapp_publico"], r["changed"], r["en_uso"]), (True, "+528712054399", True, "+528712054399"))
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, "custom_whatsapp_publico"), "+528712054399")
		comentario = frappe.get_all("Comment", filters={"reference_doctype": "Supplier", "reference_name": self.t1,
		                                                "comment_type": "Info"}, pluck="content", order_by="creation desc", limit=1)[0]
		self.assertIn("→ +528712054399", comentario)
		self.assertIn(self.u1, comentario)
		self.assertEqual(public.whatsapp_destino(SLUG), "+528712054399")  # next quote uses it
		self.assertFalse(self.guardar(self.u1, slug=SLUG, whatsapp="+52 871 205 4399")["changed"])
		r = self.guardar(self.u1, slug=SLUG, whatsapp="")
		self.assertEqual((r["whatsapp_publico"], r["en_uso"]), (None, TEL_T1))  # back to the private number

	def test_solo_su_transportista(self):
		self.assertRaises(frappe.PermissionError, self.guardar, self.u2, slug=SLUG, whatsapp="8712054399")
		self.assertRaises(frappe.PermissionError, self.guardar, "Guest", slug=SLUG, whatsapp="8712054399")
		self.assertRaises(frappe.ValidationError, self.guardar, self.u1, slug=SLUG, whatsapp="123")
		self.assertFalse(frappe.db.get_value("Supplier", self.t1, "custom_whatsapp_publico"))
		from enfa_marketplace.api import portal

		self.assertNotIn(portal.guardar_whatsapp_publico, frappe.guest_methods)
