# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P3 (landing spec v1.2 section 12.1, lead endpoint; instructions-26122502): the short lead form of the
landing pages, enfa_marketplace.api.landing.registrar_contacto, the snapshot cache (15.4) and the Supplier.on_update
hook line.

Review round (instructions-26122503): phone length and validity per country, first-touch utm_source, the Comment for
a known e-mail with another WhatsApp and the visible 400 for a missing render time (the F1 fresh-install seed is
tested in test_install_seed). Final review (instructions-26122509): a render time with a timezone is a 400, not a
500, and the first-touch rule covers the four UTM fields and the raw JSON key by key.

Every test rolls back to the BaseV5 savepoint. Outbound HTTP (Kapso) and the MX lookup are patched; the staff alert
callback is captured from frappe.db.after_commit and run by hand (a test transaction never commits). Runs on a site
with allow_tests (enfa-fresh), never on enfa-test."""

import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qsl, urlsplit

import frappe
from frappe.utils import get_datetime, now_datetime, set_request
from frappe.utils.response import build_response
from frappe.website.serve import get_response

from enfa_marketplace import bloqueados
from enfa_marketplace.api import landing as api_landing
from enfa_marketplace.api import public
from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import InvitacionWhatsApp
from enfa_marketplace.landing import consultas
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_landing import BaseLanding, snapshot
from enfa_marketplace.tests.test_public_api import SLUG

ENDPOINT = "enfa_marketplace.api.landing.registrar_contacto"
RUTA_API = "/api/method/" + ENDPOINT
TEL_FORM = "+525512345678"  # what the form's default country (+52) and "55 1234 5678" become
OPS = "enfa-ops-landing-zz@test.enfa"
CANAL_NUMERO = "+15559020200"
CLIENTE, TRANSPORTISTA = api_landing.PERFIL_CLIENTE, api_landing.PERFIL_TRANSPORTISTA


class BaseFormulario(BaseLanding):
	def setUp(self):
		super().setUp()
		api_landing.limpiar_cache_todo()
		self.ip = "10.%d.%d.%d" % tuple(secrets.randbelow(250) + 1 for _ in range(3))
		self.addCleanup(frappe.cache.delete_value, f"rl:{ENDPOINT}:{self.ip}:60")
		if not frappe.db.exists("User", OPS):
			frappe.get_doc(
				{"doctype": "User", "email": OPS, "first_name": "Ops Landing ZZ", "user_type": "System User",
				 "send_welcome_email": 0, "roles": [{"role": "Operaciones"}]}
			).insert(ignore_permissions=True)
		for campo, valor in (("aviso_alta_manual_por_whatsapp", 0), ("whatsapp_aviso_alta_manual", ""),
		                     ("kapso_plantilla_aviso_alta_manual", ""), ("rol_aviso_alta_manual", "Operaciones")):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
		frappe.clear_cache(doctype="ENFA Settings")
		self.aviso = api_landing._aviso_publicado() or self.publicar_aviso()
		mx = patch("enfa_marketplace.api.public.dominio_recibe_correo", return_value=True)  # no DNS in tests
		mx.start()
		self.addCleanup(mx.stop)

	def tearDown(self):
		frappe.db.after_commit.reset()  # a captured-but-unrun staff alert must not fire on a later commit
		super().tearDown()

	def publicar_aviso(self):
		return frappe.get_doc(
			{"doctype": "Aviso Privacidad", "titulo": "Aviso ZZ", "contenido": "<p>ZZ</p>", "version": "zz-1",
			 "vigente_desde": "2026-01-01", "publicado": 1}
		).insert(ignore_permissions=True).name

	def datos(self, **cambios):
		base = {
			"perfil": CLIENTE, "pais": "52", "whatsapp": "55 1234 5678", "nombre": "Cliente ZZ", "correo": "",
			"cargas": "2-10", "acepto_aviso": "1", "slug": SLUG, "utm_source": "", "utm_medium": "",
			"utm_campaign": "", "utm_content": "", "ref": "", "sitio_web": "",
			"t0": str(now_datetime() - timedelta(seconds=30)),
		}
		base.update(cambios)
		return base

	def enviar(self, usuario="Guest", json_=True, contar=False, **cambios):
		"""Call the endpoint the way frappe.handler does for a POST from `usuario`. Returns (HTTP status, body): the
		dict on the fetch() path, the rendered page text on the plain-POST path. The per-IP counter of the rate
		limiter is reset after the call unless `contar` (the 429 test counts)."""
		datos = self.datos(**cambios)
		cabeceras = (
			{"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
			if json_
			else {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
		)
		frappe.set_user(usuario)
		set_request(method="POST", path=RUTA_API, headers=cabeceras)
		frappe.local.request_ip = self.ip
		frappe.local.form_dict = frappe._dict(cmd=ENDPOINT, **datos)
		frappe.local.response = frappe._dict({"docs": []})
		frappe.db.after_commit.reset()  # so avisos_en_cola() sees only what this call queues
		try:
			resultado = api_landing.registrar_contacto(**datos)
			if json_:
				return frappe.local.response.get("http_status_code") or 200, resultado
			self.assertIsNone(resultado)
			self.assertEqual(frappe.local.response.get("type"), "page")
			r = build_response("json")  # what frappe.handler.handle does: the page type set by respond_as_web_page wins
			return r.status_code, frappe.safe_decode(r.get_data())
		finally:
			if not contar:
				frappe.cache.delete_value(f"rl:{ENDPOINT}:{self.ip}:60")
			frappe.clear_messages()
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.local.response = frappe._dict({"docs": []})
			for atributo in ("message", "message_title"):
				if hasattr(frappe.local, atributo):
					delattr(frappe.local, atributo)
			frappe.set_user("Administrator")

	def pagina_con_token(self, ruta, usuario, token):
		"""Render a route for a signed-in session that carries a CSRF token (BaseLanding.pagina resets the session)."""
		frappe.set_user(usuario)
		frappe.local.session.data.csrf_token = token
		set_request(method="GET", path=ruta)
		frappe.local.form_dict = frappe._dict(parse_qsl(urlsplit(ruta).query))
		try:
			r = get_response()
			self.assertEqual(r.status_code, 200)
			return frappe.safe_decode(r.get_data())
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def invitacion_transportista(self):
		"""Landing Plataforma.invitacion_transportista: an Invitacion WhatsApp of tipo Transportista on a sandbox
		channel (the QR file is not generated in tests)."""
		fijar_canal("canal_publico", CANAL_NUMERO, entorno="sandbox", activo=1)
		with patch.object(InvitacionWhatsApp, "generar_qr"):
			inv = frappe.get_doc(
				{"doctype": "Invitacion WhatsApp", "tipo": "Transportista", "nombre": "Transportistas ZZ",
				 "telefono_referidor": "+5215511110002", "activo": 1}
			).insert(ignore_permissions=True)
		frappe.db.set_single_value("Landing Plataforma", "invitacion_transportista", inv.name)
		frappe.clear_document_cache("Landing Plataforma", "Landing Plataforma")
		return inv

	def solicitudes(self, telefono=TEL_FORM):
		return frappe.db.count("Solicitud Alta Manual", {"telefono": telefono})

	def js(self):
		"""The landing script: public/js/landing.bundle.js once P2-fix (the esbuild entry, PR #8) is in the tree,
		public/js/landing.js before it."""
		for nombre in ("landing.bundle.js", "landing.js"):
			ruta = frappe.get_app_path("enfa_marketplace", "public", "js", nombre)
			if os.path.exists(ruta):
				return open(ruta, encoding="utf-8").read()
		self.fail("landing js not found (landing.bundle.js / landing.js)")

	def comentarios(self, lead):
		return frappe.get_all(
			"Comment", filters={"reference_doctype": "Lead", "reference_name": lead, "comment_type": "Comment"},
			pluck="content", order_by="creation asc",
		)

	def avisos_en_cola(self):
		"""Staff alerts queued for after the commit by the last call: partials of avisar_alta in frappe.db.after_commit
		(the queue is emptied before every enviar())."""
		return [f for f in frappe.db.after_commit._functions if getattr(f, "func", None) is api_landing.avisar_alta]


class TestRegistrarContacto(BaseFormulario):
	def test_metodo_publico_solo_post(self):
		self.assertIn(api_landing.registrar_contacto, frappe.guest_methods)
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[api_landing.registrar_contacto], ["POST"])

	def test_crea_lead_con_campos_y_utm(self):
		frappe.get_doc({"doctype": "UTM Medium", "name": "zz-medio"}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "UTM Campaign", "name": "zz-campana"}).insert(ignore_permissions=True)
		leads = frappe.db.count("Lead")
		status, r = self.enviar(correo="Cliente.ZZ@Example.com", utm_source="zz-no-existe", utm_medium="zz-medio",
		                        utm_campaign="zz-campana", utm_content="banner-1", ref="REF-5215511110001")
		self.assertEqual((status, r), (200, {"ok": True, "mensaje": r["mensaje"], "whatsapp_url": None}))
		self.assertIn("Recibimos tu solicitud", r["mensaje"])
		self.assertEqual(frappe.db.count("Lead"), leads + 1)
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertNotIn(lead.name, frappe.as_json(r))  # never a record id
		self.assertEqual((lead.first_name, lead.whatsapp_no, lead.email_id), ("Cliente ZZ", TEL_FORM, "cliente.zz@example.com"))
		self.assertEqual(
			(lead.custom_origen_widget, lead.custom_transportista_slug, lead.custom_perfil_landing, lead.custom_cargas_4_semanas),
			("Landing", SLUG, CLIENTE, "2-10"),
		)
		# UTM rules (3.3): unknown source → "Landing ENFA"; existing medium / campaign linked; content is plain data
		self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_content),
		                 ("Landing ENFA", "zz-medio", "zz-campana", "banner-1"))
		self.assertEqual(
			json.loads(lead.custom_utm_original),
			{"utm_source": "zz-no-existe", "utm_medium": "zz-medio", "utm_campaign": "zz-campana",
			 "utm_content": "banner-1", "ref": "REF-5215511110001"},
		)
		self.assertEqual(lead.custom_aviso_aceptado, self.aviso)
		self.assertTrue(lead.custom_aviso_aceptado_en)
		self.assertFalse(frappe.db.exists("UTM Source", "zz-no-existe"))
		self.assertEqual(self.solicitudes(), 0)  # a shipper never opens a manual-onboarding request
		self.assertEqual(self.avisos_en_cola(), [])

	def test_utm_desconocida_no_crea_maestros(self):
		utm = (frappe.db.count("UTM Source"), frappe.db.count("UTM Medium"), frappe.db.count("UTM Campaign"))
		status, r = self.enviar(utm_source="zz-fuente-x", utm_medium="zz-medio-x", utm_campaign="zz-campana-x")
		self.assertEqual((status, r["ok"]), (200, True))
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign), ("Landing ENFA", None, None))
		self.assertEqual(json.loads(lead.custom_utm_original),
		                 {"utm_source": "zz-fuente-x", "utm_medium": "zz-medio-x", "utm_campaign": "zz-campana-x"})
		self.assertEqual((frappe.db.count("UTM Source"), frappe.db.count("UTM Medium"), frappe.db.count("UTM Campaign")), utm)
		# nothing in the query string: the default source only, no raw record
		status, r = self.enviar(whatsapp="55 1234 0099")
		lead = frappe.get_doc("Lead", {"mobile_no": "+525512340099"})
		self.assertEqual((lead.utm_source, lead.custom_utm_original), ("Landing ENFA", None))

	def test_telefono_repetido_actualiza_sin_borrar_folio(self):
		# the quote forms keep their rule: Portal without slug, Widget with it, newest folio (fix 1)
		previo = public.registrar_lead("KOR-ZZ11", None, "Antes ZZ", TEL_FORM, None)
		self.assertEqual(frappe.db.get_value("Lead", previo, ["custom_origen_widget", "custom_folio_cotizacion"]),
		                 ("Portal", "KOR-ZZ11"))
		con_slug = public.registrar_lead("KOR-ZZ12", SLUG, "Widget ZZ", "+525512340000", None)
		self.assertEqual(frappe.db.get_value("Lead", con_slug, ["custom_origen_widget", "custom_folio_cotizacion"]),
		                 ("Widget", "KOR-ZZ12"))
		leads = frappe.db.count("Lead")
		status, r = self.enviar(cargas="11-30")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		lead = frappe.get_doc("Lead", previo)
		self.assertEqual(
			(lead.custom_folio_cotizacion, lead.custom_origen_widget, lead.custom_perfil_landing, lead.custom_cargas_4_semanas, lead.utm_source),
			("KOR-ZZ11", "Portal", CLIENTE, "11-30", "Landing ENFA"),  # the folio stays (fix 2); the origin is first-touch (decision 1 = (b))
		)
		public.registrar_lead("KOR-ZZ13", None, None, TEL_FORM, None)
		self.assertEqual(frappe.db.get_value("Lead", previo, "custom_folio_cotizacion"), "KOR-ZZ13")
		# dedup by e-mail when the phone is new
		frappe.db.set_value("Lead", previo, "email_id", "repetido.zz@example.com")
		status, r = self.enviar(whatsapp="55 9999 0000", correo="repetido.zz@example.com")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		self.assertEqual(frappe.db.get_value("Lead", previo, ["custom_folio_cotizacion", "mobile_no"]), ("KOR-ZZ13", TEL_FORM))

	def test_trampas_y_bloqueados_misma_respuesta_sin_registro(self):
		status, esperado = self.enviar(whatsapp="55 0000 0001")  # a real submission gives the shape of the answer
		self.assertEqual((status, esperado["ok"]), (200, True))
		bloqueados.bloquear("+525500000002", motivo="prueba ZZ", origen="Desk")
		leads, solicitudes = frappe.db.count("Lead"), frappe.db.count("Solicitud Alta Manual")
		casos = (
			{"sitio_web": "http://spam.zz"},
			{"sitio_web": "http://spam.zz", "t0": ""},  # the honeypot answers before the render time is looked at
			{"t0": str(now_datetime())},  # faster than a person reads the form
			{"whatsapp": "55 0000 0002"},  # blocked number
			{"whatsapp": "+52 55 0000 0002", "pais": "1"},  # blocked, typed with its own country code
		)
		for caso in casos:
			status, r = self.enviar(**caso)
			self.assertEqual((status, r), (200, esperado), caso)
			self.assertEqual(self.avisos_en_cola(), [], caso)
		# a trap with the carrier profile gets the carrier answer, still without a record or an alert
		status, r = self.enviar(perfil=TRANSPORTISTA, sitio_web="x")
		self.assertEqual((status, r, self.avisos_en_cola()), (200, api_landing._exito(TRANSPORTISTA), []))
		status, r = self.enviar(perfil=TRANSPORTISTA, whatsapp="55 0000 0002")
		self.assertEqual((status, r, self.avisos_en_cola()), (200, api_landing._exito(TRANSPORTISTA), []))
		self.assertEqual((frappe.db.count("Lead"), frappe.db.count("Solicitud Alta Manual")), (leads, solicitudes))
		self.assertNotIn("bloque", frappe.as_json(r).lower())

	def test_validaciones_400(self):
		leads = frappe.db.count("Lead")
		casos = (
			({"acepto_aviso": ""}, "Aviso de Privacidad"),
			({"acepto_aviso": "0"}, "Aviso de Privacidad"),
			({"perfil": ""}, "perfil"),
			({"perfil": "Otro"}, "perfil"),
			({"whatsapp": ""}, "WhatsApp"),
			({"whatsapp": "abc"}, "WhatsApp no válido"),
			({"whatsapp": "12"}, "WhatsApp no válido"),
			({"whatsapp": "55 1234 5678 9012 3456"}, "WhatsApp no válido"),
			({"pais": "99"}, "país"),
			({"correo": "no-es-correo"}, "correo válido"),
			({"t0": ""}, "Recarga la página"),
			({"t0": "no-es-fecha"}, "Recarga la página"),
			({"t0": None}, "Recarga la página"),
			({"t0": "0001-01-01"}, "Recarga la página"),
			# a render time carrying a timezone (Z or an offset) answered 500: naive now_datetime() minus an aware
			# value, outside _t0's try (Comet's final review, instructions-26122509); it is refused like a missing one
			({"t0": "2026-01-01T00:00:00Z"}, "Recarga la página"),
			({"t0": "2026-01-01 00:00:00+00:00"}, "Recarga la página"),
			({"t0": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, "Recarga la página"),
			({"t0": (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()}, "Recarga la página"),
		)
		for cambios, texto in casos:
			status, r = self.enviar(**cambios)
			self.assertEqual((status, r["ok"]), (400, False), cambios)
			self.assertIn(texto, r["mensaje"], cambios)
		with patch("enfa_marketplace.api.public.dominio_recibe_correo", return_value=False):
			status, r = self.enviar(correo="alguien@zz-sin-mx.test")
		self.assertEqual((status, r["ok"]), (400, False))
		self.assertIn("no puede recibir", r["mensaje"])
		frappe.db.set_single_value("ENFA Settings", "dominios_correo_desechable", "zz-temporal.test")
		frappe.clear_cache(doctype="ENFA Settings")
		status, r = self.enviar(correo="alguien@mail.zz-temporal.test")
		self.assertEqual((status, r["ok"]), (400, False))
		self.assertIn("temporales", r["mensaje"])
		self.assertEqual(frappe.db.count("Lead"), leads)

	def test_sin_aviso_publicado_503(self):
		leads = frappe.db.count("Lead")
		for nombre in frappe.get_all("Aviso Privacidad", filters={"publicado": 1}, pluck="name"):
			frappe.db.set_value("Aviso Privacidad", nombre, "publicado", 0)
		status, r = self.enviar()
		self.assertEqual((status, r), (503, {"ok": False, "mensaje": "Formulario no disponible."}))
		status, html = self.enviar(json_=False)
		self.assertEqual(status, 503)
		self.assertIn("Formulario no disponible", html)
		self.assertEqual(frappe.db.count("Lead"), leads)

	def test_transportista_crea_solicitud_y_enlace_whatsapp(self):
		inv = self.invitacion_transportista()
		self.assertTrue(inv.enlace.startswith("https://wa.me/15559020200?text="), inv.enlace)
		self.assertIn("REF-5215511110002", inv.enlace)
		leads = frappe.db.count("Lead")
		status, r = self.enviar(perfil=TRANSPORTISTA, nombre="Trans ZZ", cargas="2-10", ref="ref-5215511110001")
		self.assertEqual((status, r["ok"], r["whatsapp_url"]), (200, True, inv.enlace))
		self.assertIn("solicitud de alta", r["mensaje"])
		self.assertEqual(frappe.db.count("Lead"), leads + 1)
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertEqual((lead.custom_perfil_landing, lead.custom_cargas_4_semanas or None, lead.custom_origen_widget),
		                 (TRANSPORTISTA, None, "Landing"))  # the cargas question is not asked of carriers
		solicitud = frappe.get_doc("Solicitud Alta Manual", {"telefono": TEL_FORM})
		self.assertEqual(
			(solicitud.rol_declarado, solicitud.motivo, solicitud.mensaje, solicitud.codigo_referido, solicitud.lead,
			 solicitud.nombre_perfil, solicitud.estado, solicitud.intentos),
			("Transportista", "alta_landing", "Alta desde landing", "REF-5215511110001", lead.name, "Trans ZZ", "Pendiente", 1),
		)
		for secreto in (lead.name, solicitud.name):
			self.assertNotIn(secreto, frappe.as_json(r))
		# the staff alert is queued for after the commit, once
		cola = self.avisos_en_cola()
		self.assertEqual(len(cola), 1)
		callback = cola[0]
		self.assertEqual((callback.func, callback.args), (api_landing.avisar_alta, (solicitud.name,)))
		frappe.db.after_commit.reset()
		with patch("enfa_marketplace.kapso.requests.post") as post:
			resultado = callback()  # what frappe.db.after_commit runs when the request commits
		self.assertEqual(resultado, {"panel": True, "whatsapp": None, "motivo": None})
		self.assertFalse(post.called)  # WhatsApp alert off on the site
		self.assertEqual(frappe.db.count("ToDo", {"reference_type": "Solicitud Alta Manual", "reference_name": solicitud.name,
		                                           "allocated_to": OPS, "status": "Open"}), 1)
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", solicitud.name, "canal_aviso"), "panel")
		# a repeat from the same number updates the open request and alerts nobody
		status, r = self.enviar(perfil=TRANSPORTISTA, nombre="Trans ZZ")
		self.assertEqual((status, r["ok"], self.solicitudes(), frappe.db.count("Lead")), (200, True, 1, leads + 1))
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", solicitud.name, "intentos"), 2)
		self.assertEqual(self.avisos_en_cola(), [])
		# a signed-in visitor (a portal user) signs up the same way
		status, r = self.enviar(usuario=self.dueno(), perfil=TRANSPORTISTA, whatsapp="55 7777 0001", nombre="Trans dos ZZ")
		self.assertEqual((status, r["ok"], r["whatsapp_url"]), (200, True, inv.enlace))
		self.assertEqual(len(self.avisos_en_cola()), 1)
		frappe.db.after_commit.reset()
		self.assertEqual(self.solicitudes("+525577770001"), 1)
		# no invitation configured: no link, same message
		frappe.db.set_single_value("Landing Plataforma", "invitacion_transportista", None)
		frappe.clear_document_cache("Landing Plataforma", "Landing Plataforma")
		self.assertIsNone(api_landing.whatsapp_invitacion())
		# an inactive invitation is not offered either
		frappe.db.set_single_value("Landing Plataforma", "invitacion_transportista", inv.name)
		frappe.clear_document_cache("Landing Plataforma", "Landing Plataforma")
		frappe.db.set_value("Invitacion WhatsApp", inv.name, "activo", 0)
		self.assertIsNone(api_landing.whatsapp_invitacion())

	def test_aviso_whatsapp_al_admin_con_kapso_simulado(self):
		doc = frappe.get_single("ENFA Settings")
		doc.kapso_api_url = "https://kapso.test/meta/whatsapp/v24.0/"
		doc.kapso_phone_number_id = "123456789012345"
		doc.kapso_api_key = "llave-kapso-de-prueba"
		doc.save()
		fijar_canal("canal_envios", CANAL_NUMERO, phone_number_id="123456789012345", entorno="sandbox", activo=1)
		frappe.db.set_single_value("ENFA Settings", "aviso_alta_manual_por_whatsapp", 1)
		frappe.db.set_single_value("ENFA Settings", "whatsapp_aviso_alta_manual", "+5215500000099")
		frappe.clear_cache(doctype="ENFA Settings")
		status, r = self.enviar(perfil=TRANSPORTISTA, nombre="Trans WA ZZ")
		self.assertEqual((status, r["ok"]), (200, True))
		callback = self.avisos_en_cola()[0]
		frappe.db.after_commit.reset()
		respuesta = MagicMock(status_code=200, content=b"{}", json=lambda: {"messages": [{"id": "wamid.zz"}]})
		with patch("enfa_marketplace.kapso.requests.post", return_value=respuesta) as post:
			resultado = callback()
		self.assertEqual(resultado, {"panel": True, "whatsapp": True, "motivo": None})
		cuerpo = post.call_args.kwargs["json"]
		self.assertEqual((cuerpo["to"], cuerpo["type"]), ("5215500000099", "text"))
		for parte in ("Trans WA ZZ", TEL_FORM, "Transportista", "alta_landing", "Alta desde landing"):
			self.assertIn(parte, cuerpo["text"]["body"])
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", {"telefono": TEL_FORM}, ["canal_aviso", "aviso_whatsapp_error"]),
		                 ("panel+whatsapp", None))

	def test_csrf_ambos_casos(self):
		"""frappe.auth.HTTPRequest.validate_csrf_token on v16.17.5: skipped when the session has no saved token (a
		guest), required when it has one (a signed-in visitor): form field csrf_token or X-Frappe-CSRF-Token header."""
		from frappe.auth import HTTPRequest

		validador = HTTPRequest.__new__(HTTPRequest)
		try:
			frappe.set_user("Guest")
			set_request(method="POST", path=RUTA_API)
			frappe.local.form_dict = frappe._dict(self.datos())
			self.assertFalse(frappe.local.session.data.get("csrf_token"))
			self.assertIsNone(validador.validate_csrf_token())  # guest without token: passes
			frappe.set_user("Administrator")
			frappe.local.session.data.csrf_token = "token-zz"
			frappe.local.form_dict = frappe._dict(self.datos())
			with self.assertRaises(frappe.CSRFTokenError) as e:
				validador.validate_csrf_token()  # signed in without token: refused
			self.assertEqual(e.exception.http_status_code, 400)
			frappe.clear_messages()
			frappe.local.form_dict = frappe._dict(self.datos(), csrf_token="token-zz")
			self.assertIsNone(validador.validate_csrf_token())  # the hidden form field
			self.assertNotIn("csrf_token", frappe.local.form_dict)  # consumed before the method sees it
			frappe.local.form_dict = frappe._dict(self.datos(), csrf_token="otro")
			self.assertRaises(frappe.CSRFTokenError, validador.validate_csrf_token)
			frappe.clear_messages()
			set_request(method="POST", path=RUTA_API, headers={"X-Frappe-CSRF-Token": "token-zz"})
			frappe.local.form_dict = frappe._dict(self.datos())
			self.assertIsNone(validador.validate_csrf_token())  # the header landing.js sends
			set_request(method="GET", path=RUTA_API)
			frappe.local.session.data.csrf_token = "token-zz"
			self.assertIsNone(validador.validate_csrf_token())  # safe methods are never checked
		finally:
			frappe.flags.disable_traceback = False
			frappe.clear_messages()
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def test_post_sin_js_devuelve_html(self):
		inv = self.invitacion_transportista()
		status, html = self.enviar(json_=False)
		self.assertEqual(status, 200)
		self.assertIn("¡Listo!", html)
		self.assertIn("Recibimos tu solicitud", html)
		self.assertIn(f"/transportista/{SLUG}/landing", html)  # the primary action goes back to the landing
		self.assertNotIn(frappe.db.get_value("Lead", {"mobile_no": TEL_FORM}, "name"), html)
		status, html = self.enviar(json_=False, perfil=TRANSPORTISTA, whatsapp="55 1234 0002")
		self.assertEqual(status, 200)
		self.assertIn(frappe.utils.escape_html(inv.enlace), html)
		status, html = self.enviar(json_=False, acepto_aviso="")
		self.assertEqual(status, 400)
		self.assertIn("No se pudo enviar", html)
		self.assertIn("Aviso de Privacidad", html)
		status, html = self.enviar(json_=False, whatsapp="abc")
		self.assertEqual(status, 400)
		self.assertIn("WhatsApp no válido", html)
		status, html = self.enviar(json_=False, t0="")
		self.assertEqual(status, 400)
		self.assertIn("Recarga la página", html)

	def test_longitud_y_validez_del_numero_por_pais(self):
		"""Comet (instructions-26122503): national length per country from phonenumbers' metadata (MX 10, US 10, GT 8,
		CO 10) and number validity. 12- and 8-digit Mexican numbers, the legacy 1 after 52, short US / GT / CO numbers,
		a right-length number that is not real and a number of a country the form does not serve are refused with a
		Spanish 400; valid numbers of the four countries pass."""
		self.assertEqual([api_landing.longitudes_nacionales(c) for c in api_landing.PAISES], [(10,), (10,), (8,), (10,)])
		self.assertEqual(api_landing.ejemplo_nacional("502"), "5123 4567")
		leads = frappe.db.count("Lead")
		rechazados = (
			({"whatsapp": "52 55 1234 0005"}, "para México escribe 10 dígitos (recibimos 12)"),
			({"whatsapp": "55 1234 56"}, "para México escribe 10 dígitos (recibimos 8)"),
			({"whatsapp": "1 55 1234 5678"}, "para México escribe 10 dígitos (recibimos 11)"),
			({"whatsapp": "+52 1 55 1234 5678"}, "recibimos 11"),  # typed with its own +, legacy 1
			({"whatsapp": "12 3456 7890"}, "revisa la lada"),  # 10 digits, but no Mexican area code starts with 1
			({"pais": "1", "whatsapp": "415 555 26"}, "para Estados Unidos escribe 10 dígitos (recibimos 8)"),
			({"pais": "1", "whatsapp": "555 123 4567"}, "revisa la lada"),  # right length, not a real number
			({"pais": "502", "whatsapp": "512 3456"}, "para Guatemala escribe 8 dígitos (recibimos 7)"),
			({"pais": "57", "whatsapp": "3001 2345"}, "para Colombia escribe 10 dígitos (recibimos 8)"),
			({"whatsapp": "+34 600 000 000"}, "aceptamos números de México, Estados Unidos, Guatemala y Colombia"),
			({"whatsapp": "+999 1234 5678"}, "aceptamos números"),  # no such country code
		)
		for cambios, texto in rechazados:
			status, r = self.enviar(**cambios)
			self.assertEqual((status, r["ok"]), (400, False), cambios)
			self.assertIn(texto, r["mensaje"], cambios)
		self.assertEqual(frappe.db.count("Lead"), leads)
		aceptados = (
			({"pais": "52", "whatsapp": "81 1234 5678"}, "+528112345678"),
			({"pais": "1", "whatsapp": "(415) 555-2671"}, "+14155552671"),
			({"pais": "502", "whatsapp": "5123 4567"}, "+50251234567"),
			({"pais": "57", "whatsapp": "300 123 4567"}, "+573001234567"),
			({"pais": "52", "whatsapp": "+1 212 555 1234"}, "+12125551234"),  # its own + wins over the selector
		)
		for cambios, esperado in aceptados:
			status, r = self.enviar(**cambios)
			self.assertEqual((status, r["ok"]), (200, True), cambios)
			self.assertTrue(frappe.db.exists("Lead", {"mobile_no": esperado}), cambios)
		self.assertEqual(frappe.db.count("Lead"), leads + len(aceptados))

	def test_visita_repetida_conserva_utm_source(self):
		"""Comet (instructions-26122503): first-touch attribution. utm_source is written only while the Lead has none;
		a later visit without UTMs, or with another known source, never replaces it; custom_utm_original keeps the raw
		value of the first visit that carried each key (instructions-26122509; the four-field rule is the next test)."""
		for nombre in ("zz-google", "zz-otra"):
			frappe.get_doc({"doctype": "UTM Source", "name": nombre}).insert(ignore_permissions=True)
		status, r = self.enviar(utm_source="zz-google", utm_medium="cpc-zz")
		self.assertEqual((status, r["ok"]), (200, True))
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertEqual((lead.utm_source, json.loads(lead.custom_utm_original)),
		                 ("zz-google", {"utm_source": "zz-google", "utm_medium": "cpc-zz"}))
		status, r = self.enviar(cargas="11-30")  # a later visit without UTMs
		lead.reload()
		self.assertEqual((lead.utm_source, lead.custom_cargas_4_semanas, json.loads(lead.custom_utm_original)),
		                 ("zz-google", "11-30", {"utm_source": "zz-google", "utm_medium": "cpc-zz"}))
		status, r = self.enviar(utm_source="zz-otra", utm_content="b2")  # another known source later
		lead.reload()
		self.assertEqual((lead.utm_source, lead.utm_content), ("zz-google", "b2"))  # content was empty: first touch
		# the raw JSON follows the same rule key by key: the first source stays, the new content key is added
		self.assertEqual(json.loads(lead.custom_utm_original),
		                 {"utm_source": "zz-google", "utm_medium": "cpc-zz", "utm_content": "b2"})
		# a Lead that still has no source takes the default on its next visit
		previo = public.registrar_lead("KOR-ZZ21", None, "Sin fuente ZZ", "+525512340021", None)
		self.assertFalse(frappe.db.get_value("Lead", previo, "utm_source"))
		self.enviar(whatsapp="55 1234 0021")
		self.assertEqual(frappe.db.get_value("Lead", previo, "utm_source"), "Landing ENFA")
		# a source set elsewhere (CRM) is kept on a landing visit without UTMs
		frappe.db.set_value("Lead", previo, "utm_source", "zz-otra")
		self.enviar(whatsapp="55 1234 0021")
		self.assertEqual(frappe.db.get_value("Lead", previo, ["utm_source", "custom_folio_cotizacion"]), ("zz-otra", "KOR-ZZ21"))

	def test_visita_repetida_conserva_las_cuatro_utm(self):
		"""Comet's final review (instructions-26122509): first touch for all four UTM fields, not only the source. A
		Lead that already has utm_medium / utm_campaign / utm_content keeps them on a later visit with other values;
		a field still empty is filled by the first visit that brings it; custom_utm_original keeps, key by key, the raw
		value of the first visit that carried the key; the other extras (cargas) keep taking the latest value."""
		for doctype, nombres in (("UTM Source", ("zz-google", "zz-otra")), ("UTM Medium", ("zz-cpc", "zz-display")),
		                         ("UTM Campaign", ("zz-verano", "zz-invierno"))):
			for nombre in nombres:
				frappe.get_doc({"doctype": doctype, "name": nombre}).insert(ignore_permissions=True)
		status, r = self.enviar(utm_source="zz-google", utm_medium="zz-cpc", utm_content="banner-a", cargas="1")
		self.assertEqual((status, r["ok"]), (200, True))
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_content, lead.custom_cargas_4_semanas),
		                 ("zz-google", "zz-cpc", None, "banner-a", "1"))
		# second visit: other values for the fields already set, a campaign and a referral code for the empty ones
		status, r = self.enviar(utm_source="zz-otra", utm_medium="zz-display", utm_campaign="zz-invierno",
		                        utm_content="banner-b", ref="REF-5215511110001", cargas="11-30")
		self.assertEqual((status, r["ok"]), (200, True))
		lead.reload()
		self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_content, lead.custom_cargas_4_semanas),
		                 ("zz-google", "zz-cpc", "zz-invierno", "banner-a", "11-30"))
		self.assertEqual(json.loads(lead.custom_utm_original),
		                 {"utm_source": "zz-google", "utm_medium": "zz-cpc", "utm_content": "banner-a",
		                  "utm_campaign": "zz-invierno", "ref": "REF-5215511110001"})
		# a third visit without UTMs changes nothing in the attribution, and there is still one Lead
		self.enviar(cargas="2-10")
		lead.reload()
		self.assertEqual((lead.utm_source, lead.utm_medium, lead.utm_campaign, lead.utm_content, lead.custom_cargas_4_semanas),
		                 ("zz-google", "zz-cpc", "zz-invierno", "banner-a", "2-10"))
		self.assertEqual(json.loads(lead.custom_utm_original),
		                 {"utm_source": "zz-google", "utm_medium": "zz-cpc", "utm_content": "banner-a",
		                  "utm_campaign": "zz-invierno", "ref": "REF-5215511110001"})
		self.assertEqual(frappe.db.count("Lead", {"mobile_no": TEL_FORM}), 1)
		# the merge helper itself: stored keys win, new keys are added, nothing to change answers None
		self.assertIsNone(public.fusionar_json_guardado('{"a": "1"}', '{"a": "2"}'))
		self.assertEqual(json.loads(public.fusionar_json_guardado('{"a": "1"}', '{"a": "2", "b": "3"}')), {"a": "1", "b": "3"})
		self.assertEqual(public.fusionar_json_guardado(None, '{"a": "1"}'), '{"a": "1"}')
		self.assertIsNone(public.fusionar_json_guardado("no-json", '{"a": "1"}'))

	def test_correo_conocido_con_otro_whatsapp_deja_nota(self):
		"""Owner (instructions-26122503): dedup by e-mail with another WhatsApp keeps the stored numbers and appends
		the new one once, with the time and the origin, as a Comment on the Lead; the legacy +521 form of the same
		Mexican number is not another number; a Lead without any number takes the one received."""
		status, r = self.enviar(correo="nota.zz@example.com")
		self.assertEqual((status, r["ok"]), (200, True))
		lead = frappe.get_doc("Lead", {"mobile_no": TEL_FORM})
		self.assertEqual(self.comentarios(lead.name), [])
		leads = frappe.db.count("Lead")
		status, r = self.enviar(whatsapp="55 9999 0001", correo="Nota.ZZ@example.com", nombre="Otro nombre ZZ")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		lead.reload()
		self.assertEqual((lead.mobile_no, lead.whatsapp_no), (TEL_FORM, TEL_FORM))  # never overwritten
		notas = self.comentarios(lead.name)
		self.assertEqual(len(notas), 1)
		for parte in ("+525599990001", TEL_FORM, "Landing", "Se conserva el registrado"):
			self.assertIn(parte, notas[0])
		self.assertRegex(notas[0], r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
		self.assertIn("+525599990001", frappe.db.get_value("Lead", lead.name, "_comments") or "")  # timeline cache
		self.enviar(whatsapp="55 9999 0001", correo="nota.zz@example.com")  # the same new number again: one note
		self.assertEqual(len(self.comentarios(lead.name)), 1)
		# the quote forms share the seam (Portal origin), the folio still moves on
		public.registrar_lead("KOR-ZZ31", None, "Cotiza ZZ", "+525599990002", "nota.zz@example.com")
		notas = self.comentarios(lead.name)
		self.assertEqual(len(notas), 2)
		self.assertIn("+525599990002", notas[1])
		self.assertIn("Portal", notas[1])
		self.assertEqual(frappe.db.get_value("Lead", lead.name, ["mobile_no", "custom_folio_cotizacion"]), (TEL_FORM, "KOR-ZZ31"))
		# the +521 variant of the stored number is the same subscriber: found by e-mail, no note, numbers untouched
		frappe.db.set_value("Lead", lead.name, {"mobile_no": "+5215512345678", "whatsapp_no": "+5215512345678"})
		self.enviar(correo="nota.zz@example.com")  # TEL_FORM again, now matched by e-mail
		self.assertEqual(len(self.comentarios(lead.name)), 2)
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "mobile_no"), "+5215512345678")
		# a Lead without any number takes the one received, without a note
		sin_numero = frappe.get_doc(
			{"doctype": "Lead", "first_name": "Sin numero ZZ", "email_id": "sin.numero.zz@example.com"}
		).insert(ignore_permissions=True)
		self.enviar(whatsapp="55 9999 0003", correo="sin.numero.zz@example.com")
		self.assertEqual(frappe.db.get_value("Lead", sin_numero.name, ["mobile_no", "whatsapp_no"]),
		                 ("+525599990003", "+525599990003"))
		self.assertEqual(self.comentarios(sin_numero.name), [])

	def test_limite_por_ip_429(self):
		for i in range(10):
			status, r = self.enviar(whatsapp=f"55 1000 {i:04d}", contar=True)
			self.assertEqual((status, r["ok"]), (200, True))
		with self.assertRaises(frappe.RateLimitExceededError) as e:
			self.enviar(whatsapp="55 1000 0010", contar=True)
		self.assertEqual(e.exception.http_status_code, 429)


class TestFormularioEnLaPagina(BaseFormulario):
	def test_formulario_con_campos_ocultos_escapados(self):
		self.publicar()
		ruta = (f"/transportista/{SLUG}/landing?utm_source=x-zz&utm_campaign=%3Cscript%3Ealert(1)%3C/script%3E"
		        "&ref=REF-1&utm_content=a%22b&utm_medium=m-zz")
		html = self.html(ruta)
		self.assertIn('<form class="lp-form" id="lp-form" method="post" '
		              'action="/api/method/enfa_marketplace.api.landing.registrar_contacto">', html)
		self.assertIn(f'<input type="hidden" name="slug" value="{SLUG}">', html)
		self.assertIn('<input type="hidden" name="utm_source" value="x-zz">', html)
		self.assertIn('<input type="hidden" name="utm_medium" value="m-zz">', html)
		self.assertIn('name="utm_campaign" value="&lt;script&gt;alert(1)&lt;/script&gt;"', html)
		self.assertIn('name="utm_content" value="a&#34;b"', html)
		self.assertNotIn("<script>alert(1)", html)
		self.assertIn('name="ref" value="REF-1"', html)
		self.assertRegex(html, r'<input type="hidden" name="t0" value="\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}')
		self.assertIn('<input type="hidden" name="csrf_token" value="">', html)  # a guest session has no token
		self.assertIn('class="lp-form__hp" aria-hidden="true"', html)
		self.assertIn('name="sitio_web" id="lp-sitio-web" tabindex="-1" autocomplete="off"', html)
		for texto in ("Necesito transporte", "Soy transportista", 'value="52" selected', 'value="1">US +1', 'value="502"',
		              'value="57"', 'value="Más de 30"', "Usa el número con WhatsApp que más utilices", "Aviso de Privacidad",
		              "Encontrar transportistas", "Quiero registrarme", 'name="acepto_aviso" value="1" id="lp-acepto" required',
		              'type="radio" name="perfil" value="Necesito transporte" id="lp-perfil-cliente" required',
		              'class="lp-contacto__form" aria-live="polite"', 'id="lp-form-resultado"'):
			self.assertIn(texto, html, texto)
		self.assertIn('href="/privacidad"', html)
		# a signed-in session that carries a CSRF token puts it in the hidden field (the no-JS path)
		html = self.pagina_con_token(f"/transportista/{SLUG}/landing", "Administrator", "token-zz")
		self.assertIn('<input type="hidden" name="csrf_token" value="token-zz">', html)
		# the form's CSS and JS ship with the landing assets
		css = self.css()
		for regla in (".lp-form {", ".lp-form__hp {", ".lp-form:has(#lp-perfil-transportista:checked) .lp-form__cargas { display: none; }",
		              ".lp-form__resultado--error {"):
			self.assertIn(regla, css, regla)
		js = self.js()  # landing.bundle.js after PR #8 (esbuild entry), landing.js before it
		for parte in ('document.getElementById("lp-form")', '"X-Requested-With": "XMLHttpRequest"', "X-Frappe-CSRF-Token",
		              "ev.preventDefault()", "textContent"):
			self.assertIn(parte, js, parte)
		self.assertNotIn("innerHTML", js)


class TestCacheSnapshot(BaseFormulario):
	def test_cache_snapshot_y_hook_supplier(self):
		self.assertIsNone(api_landing.snapshot_publico(self.t1))
		self.assertIsNone(api_landing.snapshot_publico(None))
		self.publicar()
		self.assertEqual(api_landing.snapshot_publico(self.t1)["titulo_hero"], "PUBLICADO ZZ")
		guardado = frappe.cache.hget(api_landing.CACHE, self.t1)
		self.assertEqual(guardado["snapshot"]["titulo_hero"], "PUBLICADO ZZ")
		self.assertTrue(guardado["sello"])
		# a current entry is served without re-reading and parsing the JSON
		with patch("enfa_marketplace.landing.consultas.snapshot_publico", wraps=consultas.snapshot_publico) as lector:
			self.assertEqual(api_landing.snapshot_publico(self.t1)["titulo_hero"], "PUBLICADO ZZ")
			lector.assert_not_called()
		# a direct edit of the published JSON (new modified stamp) refreshes the entry instead of serving stale content
		frappe.db.set_value("Pagina Transportista", self.t1, "contenido_publicado", frappe.as_json(snapshot(titulo_hero="NUEVO ZZ")))
		self.assertEqual(api_landing.snapshot_publico(self.t1)["titulo_hero"], "NUEVO ZZ")
		self.assertEqual(frappe.cache.hget(api_landing.CACHE, self.t1)["snapshot"]["titulo_hero"], "NUEVO ZZ")
		# limpiar_cache drops the carrier's entry (the Supplier.on_update hook line, P4's aprobar)
		api_landing.limpiar_cache(frappe.get_doc("Supplier", self.t1))
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		api_landing.snapshot_publico(self.t1)
		self.assertIsNotNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		api_landing.limpiar_cache(self.t1)
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		# the hook line is in hooks.py and a Supplier save runs it
		hooks = frappe.get_hooks("doc_events") or {}
		self.assertIn("enfa_marketplace.api.landing.limpiar_cache", hooks.get("Supplier", {}).get("on_update", []))
		api_landing.snapshot_publico(self.t1)
		sup = frappe.get_doc("Supplier", self.t1)
		sup.custom_descripcion_publica = "Cambio ZZ"
		sup.save(ignore_permissions=True)
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		# the page reads through the cache and still renders the published content
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("NUEVO ZZ", html)
		self.assertIsNotNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		api_landing.limpiar_cache_todo()
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		# the read seam keeps its contract
		self.assertEqual(consultas.snapshot_publico(self.t1)["titulo_hero"], "NUEVO ZZ")


SLUG2 = "test-enfa-v5-t2"


class TestPrimerToqueReenvios(BaseFormulario):
	"""Owner decision 1 = (b) (instructions-26122618): on a repeat submission the attribution fields (origin, carrier
	slug, profile) are first-touch like the UTMs; the consent evidence and the cargas answer update to the latest; a
	submission from the platform home never erases the carrier; a newly provided e-mail is taken unless another Lead
	holds it; the P4 phone rule stays (a comment; a Lead without any number takes the one received)."""

	def setUp(self):
		super().setUp()
		frappe.db.set_value("Supplier", self.t2, {"custom_slug": SLUG2, "custom_public_enabled": 1, "custom_plan": "Gratis"})

	def lead(self):
		return frappe.get_doc("Lead", {"mobile_no": TEL_FORM})

	def test_primer_envio_igual_y_reenvio_conserva_origen_perfil_y_slug(self):
		# first submission: every field written, as before
		status, r = self.enviar(cargas="1")
		self.assertEqual((status, r["ok"]), (200, True))
		lead = self.lead()
		self.assertEqual(
			(lead.custom_origen_widget, lead.custom_transportista_slug, lead.custom_perfil_landing,
			 lead.custom_cargas_4_semanas, lead.custom_aviso_aceptado, lead.utm_source),
			("Landing", SLUG, CLIENTE, "1", self.aviso, "Landing ENFA"),
		)
		self.assertTrue(lead.custom_aviso_aceptado_en)
		frappe.db.set_value("Lead", lead.name, "custom_aviso_aceptado_en", "2026-01-01 00:00:00", update_modified=False)
		leads = frappe.db.count("Lead")
		# a repeat from another carrier's page with another cargas answer: the carrier stays, the need updates, the
		# consent evidence is refreshed, and there is still one Lead
		status, r = self.enviar(slug=SLUG2, cargas="11-30")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		lead.reload()
		self.assertEqual(
			(lead.custom_origen_widget, lead.custom_transportista_slug, lead.custom_perfil_landing, lead.custom_cargas_4_semanas),
			("Landing", SLUG, CLIENTE, "11-30"),
		)
		self.assertGreater(get_datetime(lead.custom_aviso_aceptado_en), get_datetime("2026-01-01 00:00:00"))
		self.assertEqual(lead.custom_aviso_aceptado, self.aviso)
		# a later "Soy transportista" from the platform home keeps the first profile and the carrier slug
		status, r = self.enviar(perfil=TRANSPORTISTA, slug="")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		lead.reload()
		self.assertEqual(
			(lead.custom_perfil_landing, lead.custom_transportista_slug, lead.custom_origen_widget, lead.custom_cargas_4_semanas),
			(CLIENTE, SLUG, "Landing", "11-30"),
		)

	def test_envio_desde_el_inicio_no_borra_el_slug(self):
		self.enviar()  # from the carrier's page
		self.enviar(slug="")  # from the platform home
		lead = self.lead()
		self.assertEqual((lead.custom_transportista_slug, lead.custom_origen_widget, frappe.db.count("Lead", {"mobile_no": TEL_FORM})), (SLUG, "Landing", 1))

	def test_lead_del_widget_conserva_origen_y_slug_y_toma_el_perfil_vacio(self):
		previo = public.registrar_lead("KOR-ZZ51", SLUG, "Widget ZZ", TEL_FORM, None)
		origen, slug, perfil = frappe.db.get_value("Lead", previo, ["custom_origen_widget", "custom_transportista_slug", "custom_perfil_landing"])
		self.assertEqual((origen, slug, perfil or None), ("Widget", SLUG, None))  # an empty Select reads back as ""
		self.enviar(slug="")  # the home form: the profile was empty and is taken; origin and carrier stay the widget's
		self.assertEqual(
			frappe.db.get_value("Lead", previo, ["custom_origen_widget", "custom_transportista_slug", "custom_perfil_landing", "custom_folio_cotizacion"]),
			("Widget", SLUG, CLIENTE, "KOR-ZZ51"),
		)
		self.enviar(perfil=TRANSPORTISTA, slug=SLUG2)  # another profile and carrier later: first touch wins
		self.assertEqual(frappe.db.get_value("Lead", previo, ["custom_origen_widget", "custom_transportista_slug", "custom_perfil_landing"]), ("Widget", SLUG, CLIENTE))
		# the quote forms share the rule: the folio moves on, the attribution does not
		public.registrar_lead("KOR-ZZ52", None, None, TEL_FORM, None)
		self.assertEqual(frappe.db.get_value("Lead", previo, ["custom_origen_widget", "custom_transportista_slug", "custom_folio_cotizacion"]), ("Widget", SLUG, "KOR-ZZ52"))

	def test_correo_nuevo_se_toma_salvo_que_sea_de_otro_lead(self):
		self.enviar()
		lead = self.lead()
		self.assertFalse(lead.email_id)
		self.enviar(correo="nuevo.zz@example.com")
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "email_id"), "nuevo.zz@example.com")
		self.enviar(correo="otro.zz@example.com")  # the latest address wins
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "email_id"), "otro.zz@example.com")
		ajeno = frappe.get_doc({"doctype": "Lead", "first_name": "Ajeno ZZ", "email_id": "ajeno.zz@example.com"}).insert(ignore_permissions=True)
		leads = frappe.db.count("Lead")
		status, r = self.enviar(correo="ajeno.zz@example.com")  # held by another Lead: kept as it was
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "email_id"), "otro.zz@example.com")
		self.assertFalse(frappe.db.get_value("Lead", ajeno.name, "mobile_no"))
		# a known e-mail arriving with another WhatsApp: the stored number stays, the new one is a Comment (P4)
		status, r = self.enviar(whatsapp="55 9999 0101", correo="otro.zz@example.com")
		self.assertEqual((status, r["ok"], frappe.db.count("Lead")), (200, True, leads))
		self.assertEqual(frappe.db.get_value("Lead", lead.name, ["mobile_no", "whatsapp_no", "email_id"]), (TEL_FORM, TEL_FORM, "otro.zz@example.com"))
		notas = self.comentarios(lead.name)
		self.assertEqual(len(notas), 2)  # the replaced e-mail (owner option (a), instructions-26122619), then the new WhatsApp
		self.assertIn("nuevo.zz@example.com", notas[0])
		self.assertIn("+525599990101", notas[1])
		# a Lead without any number takes the one received
		sin_numero = frappe.get_doc({"doctype": "Lead", "first_name": "Sin numero ZZ", "email_id": "sin.zz@example.com"}).insert(ignore_permissions=True)
		self.enviar(whatsapp="55 9999 0102", correo="sin.zz@example.com")
		self.assertEqual(frappe.db.get_value("Lead", sin_numero.name, ["mobile_no", "whatsapp_no"]), ("+525599990102", "+525599990102"))

	def test_correo_reemplazado_queda_en_comentario_con_fecha(self):
		# owner option (a) (instructions-26122619): when a repeat submission replaces the Lead's e-mail, the previous
		# address stays on the timeline as a timestamped Comment; the first address on a Lead without one leaves none
		self.enviar(correo="primero.zz@example.com")
		lead = self.lead()
		self.assertEqual((lead.email_id, self.comentarios(lead.name)), ("primero.zz@example.com", []))
		antes = now_datetime()
		status, r = self.enviar(correo="segundo.zz@example.com", slug="")
		self.assertEqual((status, r["ok"]), (200, True))
		lead.reload()
		self.assertEqual((lead.email_id, lead.custom_transportista_slug, lead.mobile_no), ("segundo.zz@example.com", SLUG, TEL_FORM))
		notas = frappe.get_all(
			"Comment", filters={"reference_doctype": "Lead", "reference_name": lead.name, "comment_type": "Comment"},
			fields=["content", "creation"],
		)
		self.assertEqual(len(notas), 1)
		self.assertIn("primero.zz@example.com", notas[0].content)  # the previous address
		self.assertIn("segundo.zz@example.com", notas[0].content)  # and the new one
		self.assertIn("desde Landing", notas[0].content)
		self.assertRegex(notas[0].content, r"\b\d{4}-\d{2}-\d{2} \d{2}:\d{2}\b")  # timestamped in the text
		self.assertGreaterEqual(get_datetime(notas[0].creation), antes - timedelta(seconds=5))  # and by its creation
		# the same address again, or one held by another Lead, changes nothing and adds no Comment
		self.enviar(correo="segundo.zz@example.com")
		ajeno = frappe.get_doc({"doctype": "Lead", "first_name": "Ajeno ZZ2", "email_id": "ajeno2.zz@example.com"}).insert(ignore_permissions=True)
		self.enviar(correo="ajeno2.zz@example.com")
		self.assertEqual((frappe.db.get_value("Lead", lead.name, "email_id"), len(self.comentarios(lead.name))), ("segundo.zz@example.com", 1))
		self.assertFalse(frappe.db.get_value("Lead", ajeno.name, "mobile_no"))
		# a third address: one more Comment, recording the second
		self.enviar(correo="tercero.zz@example.com")
		notas = self.comentarios(lead.name)
		self.assertEqual((frappe.db.get_value("Lead", lead.name, "email_id"), len(notas)), ("tercero.zz@example.com", 2))
		self.assertIn("segundo.zz@example.com", notas[1])

	def test_utm_primer_toque_sigue_igual(self):
		for nombre in ("zz-primero", "zz-segundo"):
			frappe.get_doc({"doctype": "UTM Source", "name": nombre}).insert(ignore_permissions=True)
		self.enviar(utm_source="zz-primero", utm_content="a")
		self.enviar(utm_source="zz-segundo", utm_content="b", cargas="11-30", slug="")
		lead = self.lead()
		self.assertEqual(
			(lead.utm_source, lead.utm_content, lead.custom_cargas_4_semanas, lead.custom_transportista_slug, json.loads(lead.custom_utm_original)),
			("zz-primero", "a", "11-30", SLUG, {"utm_source": "zz-primero", "utm_content": "a"}),
		)
