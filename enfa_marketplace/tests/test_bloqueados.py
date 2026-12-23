# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""instructions-26122217/18: the local block list with an attempt threshold (Numero Bloqueado, Intento Numero
WhatsApp), the four signed endpoints (registrar_intento_whatsapp, esta_bloqueado, bloquear_numero_whatsapp,
desbloquear_numero_whatsapp), the Meta Block Users call through Kapso (patched, gated by a setting) and the wrapper
that refuses every other endpoint to a blocked caller. Every test rolls back; outbound HTTP and frappe.log_error are
patched."""

from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.utils import add_to_date, now_datetime

from enfa_marketplace import bloqueados
from enfa_marketplace.enfa_marketplace.doctype.numero_bloqueado.numero_bloqueado import bloquear_en_meta
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_whatsapp_api import TEL_CLIENTE, BaseWhatsApp

MALO = "+5215511110051"


class TestBloqueados(BaseWhatsApp):
	def setUp(self):
		super().setUp()
		self.configurar(umbral=3, ventana=24, meta=0)

	def configurar(self, umbral, ventana, meta):
		frappe.db.set_single_value("ENFA Settings", "intentos_bloqueo_whatsapp", umbral)
		frappe.db.set_single_value("ENFA Settings", "ventana_intentos_bloqueo_horas", ventana)
		frappe.db.set_single_value("ENFA Settings", "bloqueo_meta_habilitado", meta)
		frappe.clear_cache(doctype="ENFA Settings")

	def configurar_kapso(self):
		doc = frappe.get_single("ENFA Settings")
		doc.kapso_api_url = "https://kapso.test/meta/whatsapp/v24.0/"
		doc.kapso_api_key = "llave-kapso-de-prueba"
		doc.save()
		fijar_canal("canal_envios", "+15559020200", phone_number_id="123456789012345", entorno="sandbox", activo=1)
		frappe.clear_cache(doctype="ENFA Settings")

	def respuesta(self, cuerpo=None):
		cuerpo = cuerpo or {"messaging_product": "whatsapp", "block_users": {"added_users": [{"input": MALO, "wa_id": MALO[1:]}]}}
		return MagicMock(status_code=200, content=b"{}", json=lambda: cuerpo)

	def intento(self, telefono=MALO, **entrada):
		status, r = self.llamar("registrar_intento_whatsapp", telefono, input=entrada)
		self.assertEqual(status, 200, r)
		return r

	def bloquear(self, telefono=MALO, **entrada):
		status, r = self.llamar("bloquear_numero_whatsapp", telefono, input=entrada)
		self.assertEqual(status, 200, r)
		return r

	def consulta(self, telefono=None, **entrada):
		return self.llamar("esta_bloqueado", telefono, input=entrada)[1]

	def intentos(self, telefono, resultado=None):
		filtros = {"numero": telefono}
		if resultado:
			filtros["resultado"] = resultado
		return frappe.db.count("Intento Numero WhatsApp", filtros)

	def test_umbral_de_intentos(self):
		self.assertEqual(self.consulta(MALO), {"bloqueado": False, "numero": None, "motivo": None, "fecha_bloqueo": None, "bloqueado_meta": False})
		r1 = self.intento(message_id="wamid.1", run_id="run-1")
		self.assertEqual(r1, {"bloqueado": False, "accion": "contar", "numero": MALO, "intentos": 1, "umbral": 3, "ventana_horas": 24, "repetido": False})
		r2 = self.intento("+525511110051", message_id="wamid.2")  # 52 variant: the same number
		self.assertEqual((r2["intentos"], r2["bloqueado"]), (2, False))
		r2b = self.intento(message_id="wamid.2")  # a retry of the same message never counts twice
		self.assertEqual((r2b["intentos"], r2b["repetido"], self.intentos(MALO)), (2, True, 2))
		r3 = self.intento(message_id="wamid.3")
		self.assertEqual((r3["bloqueado"], r3["accion"], r3["bloqueado_meta"], r3["motivo_meta"], r3["intentos"], r3["umbral"]),
		                 (True, "bloquear", False, "meta_deshabilitado", 3, 3))
		self.assertEqual(r3["motivo"], "3 intentos en 24 h")
		doc = frappe.get_doc("Numero Bloqueado", MALO)
		self.assertEqual((doc.activo, doc.origen, doc.intentos_previos, doc.bloqueado_por, doc.bloqueado_meta, doc.digitos),
		                 (1, "WhatsApp bot", 3, "enfa-whatsapp-bot@test.enfa", 0, MALO[1:]))
		self.assertTrue(doc.fecha_bloqueo)
		self.assertEqual((self.intentos(MALO, "contado"), self.intentos(MALO, "bloqueado")), (2, 1))
		intento = frappe.get_doc("Intento Numero WhatsApp", {"numero": MALO, "resultado": "bloqueado"})
		self.assertEqual((intento.message_id, intento.run_id, intento.origen), ("wamid.3", None, "WhatsApp bot"))
		# blocked: the next inbound is ignored, the lookup says so, and every other endpoint refuses the number
		r4 = self.intento(message_id="wamid.4")
		self.assertEqual((r4["bloqueado"], r4["accion"], r4["motivo"], r4["bloqueado_meta"]), (True, "ignorar", "3 intentos en 24 h", False))
		self.assertEqual(self.intentos(MALO, "ignorado"), 1)
		c = self.consulta("+525511110051")
		self.assertEqual((c["bloqueado"], c["numero"], c["motivo"], c["bloqueado_meta"], bool(c["fecha_bloqueo"])), (True, MALO, "3 intentos en 24 h", False, True))
		self.assertEqual(self.llamar("identify_contact", MALO)[1], {"error": "numero_bloqueado"})
		# attempts outside the window do not count
		otro = "+5215511110052"
		for m in ("a1", "a2"):
			self.intento(otro, message_id=m)
		frappe.db.sql("update `tabIntento Numero WhatsApp` set fecha_intento = %s where numero = %s", (add_to_date(now_datetime(), hours=-25), otro))
		self.assertEqual((self.intento(otro, message_id="a3")["intentos"], self.consulta(otro)["bloqueado"]), (1, False))
		# a lower threshold blocks sooner
		self.configurar(umbral=2, ventana=24, meta=0)
		tercero = "+5215511110053"
		self.intento(tercero)
		self.assertEqual(self.intento(tercero)["accion"], "bloquear")

	def test_meta_con_interruptor_y_bloqueo_manual(self):
		# switch off: local only
		with patch("enfa_marketplace.kapso.requests.post") as post:
			r = self.bloquear(MALO, motivo="Spam insistente", notas="Reportado por un cliente")
		self.assertEqual((r["ok"], r["numero"], r["bloqueado"], r["bloqueado_meta"], r["motivo"], r["motivo_meta"], r["creado"], r["registro"], post.called),
		                 (True, MALO, True, False, "Spam insistente", "meta_deshabilitado", True, MALO, False))
		self.assertEqual(frappe.db.get_value("Numero Bloqueado", MALO, ["notas", "bloqueado_por", "origen"]), ("Reportado por un cliente", "enfa-whatsapp-bot@test.enfa", "WhatsApp bot"))
		# switch on, channel configured: the caller is the sender being handled → within 24 h → Meta is called
		self.configurar(umbral=3, ventana=24, meta=1)
		self.configurar_kapso()
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta()) as post:
			r = self.bloquear(MALO, motivo="Otra vez")
		self.assertEqual((r["creado"], r["bloqueado_meta"], r["motivo_meta"], r["motivo"]), (False, True, None, "Spam insistente\nOtra vez"))
		self.assertEqual(post.call_args.args[0], "https://kapso.test/meta/whatsapp/v24.0/123456789012345/block_users")
		self.assertEqual(post.call_args.kwargs["json"], {"messaging_product": "whatsapp", "block_users": [{"user": MALO}]})
		self.assertEqual(post.call_args.kwargs["headers"]["X-API-Key"], "llave-kapso-de-prueba")
		doc = frappe.get_doc("Numero Bloqueado", MALO)
		self.assertEqual((doc.bloqueado_meta, bool(doc.fecha_bloqueo_meta), doc.respuesta_meta), (1, True, None))
		with patch("enfa_marketplace.kapso.requests.post") as post:  # already blocked in Meta: no second call
			self.assertEqual((self.bloquear(MALO)["motivo_meta"], post.called), ("ya_bloqueado_meta", False))
		# an admin targets another number (`numero`): no 24 h claim → local only
		with patch("enfa_marketplace.kapso.requests.post") as post:
			r = self.bloquear(TEL_CLIENTE, numero="+5215511110054", motivo="Lista negra")
		self.assertEqual((r["numero"], r["bloqueado_meta"], r["motivo_meta"], post.called), ("+5215511110054", False, "fuera_de_24h", False))
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta()) as post:
			r = self.bloquear(TEL_CLIENTE, numero="+5215511110054", escribio_24h=1)
		self.assertEqual((r["bloqueado_meta"], post.called), (True, True))
		# Meta fails: the local block stands and the error is recorded; the desk button retries
		with patch("enfa_marketplace.kapso.requests.post", side_effect=requests.ConnectionError("caído")), patch("frappe.log_error") as log_error:
			r = self.bloquear("+5215511110055", motivo="Fraude")
		self.assertEqual((r["bloqueado"], r["bloqueado_meta"], r["motivo_meta"]), (True, False, "error_meta"))
		self.assertEqual(log_error.call_args.kwargs["title"], "ENFA bloqueo Meta +5215511110055")
		self.assertIn("caído", frappe.db.get_value("Numero Bloqueado", "+5215511110055", "respuesta_meta"))
		fallo = {"messaging_product": "whatsapp", "block_users": {"failed_users": [{"input": "+5215511110056", "errors": [{"code": 131056}]}]}}
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta(fallo)), patch("frappe.log_error"):
			self.assertEqual(self.bloquear("+5215511110056")["motivo_meta"], "error_meta")
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta()):
			self.assertEqual(bloquear_en_meta("+5215511110055")["bloqueado_meta"], True)
		self.assertEqual(frappe.db.get_value("Numero Bloqueado", "+5215511110055", ["bloqueado_meta", "respuesta_meta"]), (1, None))
		# the threshold path also calls Meta when enabled (the attempt itself is within 24 h)
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta()) as post:
			for m in ("t1", "t2", "t3"):
				r = self.intento("+5215511110057", message_id=m)
		self.assertEqual((r["accion"], r["bloqueado_meta"], post.call_count), ("bloquear", True, 1))
		self.assertEqual(frappe.db.get_value("Intento Numero WhatsApp", {"numero": "+5215511110057", "resultado": "bloqueado"}, "bloqueado_meta"), 1)
		# without the channel the switch alone is not enough
		fijar_canal("canal_envios", activo=0)
		with patch("enfa_marketplace.kapso.requests.post") as post:
			self.assertEqual((self.bloquear("+5215511110058")["motivo_meta"], post.called), ("kapso_no_configurado", False))

	def test_desbloquear_y_rebloquear(self):
		leads = frappe.db.count("Lead")
		for m in ("d1", "d2", "d3"):
			self.intento(message_id=m)
		self.assertTrue(self.consulta(MALO)["bloqueado"])
		for metodo, cuerpo in (("registrar_lead_whatsapp", {"input": {"nombre": "Spam ZZ"}}), ("solicitar_alta_manual", {"input": {"motivo": "otro"}}),
		                       ("cotizar_y_crear_viaje", {"input": {"origen": "A", "destino": "B"}})):
			self.assertEqual(self.llamar(metodo, "+525511110051", **cuerpo)[1], {"error": "numero_bloqueado"}, metodo)
		self.assertEqual((frappe.db.count("Lead"), frappe.db.count("Solicitud Alta Manual", {"telefono": MALO})), (leads, 0))
		status, r = self.llamar("desbloquear_numero_whatsapp", MALO, input={"motivo": "Era un cliente"})
		self.assertEqual((status, r), (200, {"ok": True, "numero": MALO, "bloqueado": False, "desbloqueado": True, "registro": MALO}))
		doc = frappe.get_doc("Numero Bloqueado", MALO)
		self.assertEqual((doc.activo, bool(doc.fecha_desbloqueo)), (0, True))
		self.assertIn("Era un cliente", doc.notas)
		self.assertFalse(self.consulta(MALO)["bloqueado"])
		self.assertEqual(self.llamar("identify_contact", MALO)[1]["role"], "unknown")
		self.assertEqual(self.llamar("desbloquear_numero_whatsapp", MALO)[1]["desbloqueado"], False)  # already unblocked
		# the old attempts no longer count: a new one starts from 1
		r = self.intento(message_id="d4")
		self.assertEqual((r["bloqueado"], r["intentos"]), (False, 1))
		# re-blocking reactivates the same row
		r = self.bloquear(MALO, motivo="Volvió")
		self.assertEqual((r["creado"], frappe.db.get_value("Numero Bloqueado", MALO, ["activo", "fecha_desbloqueo"])), (False, (1, None)))
		self.assertEqual(frappe.db.count("Numero Bloqueado", {"numero": ["like", "%5511110051"]}), 1)
		# unblocking from the desk (uncheck Activo) works the same way
		doc = frappe.get_doc("Numero Bloqueado", MALO)
		doc.activo = 0
		doc.save()
		self.assertEqual((self.consulta(MALO)["bloqueado"], bool(doc.fecha_desbloqueo)), (False, True))

	def test_validaciones(self):
		self.assertEqual(self.llamar("bloquear_numero_whatsapp", None, input={})[1], {"error": "falta_campo", "campo": "numero"})
		self.assertEqual(self.llamar("registrar_intento_whatsapp", None, input={})[1], {"error": "falta_campo", "campo": "numero"})
		self.assertEqual(self.llamar("esta_bloqueado", None, input={})[1], {"error": "falta_campo", "campo": "numero"})
		self.assertEqual(self.llamar("desbloquear_numero_whatsapp", None, input={})[1], {"error": "falta_campo", "campo": "numero"})
		self.assertEqual(self.llamar("bloquear_numero_whatsapp", TEL_CLIENTE, input={"numero": "123"})[1], {"error": "falta_campo", "campo": "numero"})
		fijar_canal("canal_publico", "+15559020200")
		self.assertEqual(self.llamar("bloquear_numero_whatsapp", TEL_CLIENTE, input={"numero": "15559020200"})[1],
		                 {"error": "numero_protegido", "numero": "+15559020200"})
		self.assertEqual(self.llamar("registrar_intento_whatsapp", "+15559020200")[1], {"error": "numero_protegido", "numero": "+15559020200"})
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Numero Bloqueado", "numero": "12345"}).insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Numero Bloqueado", "numero": "+15559020200"}).insert(ignore_permissions=True)
		doc = frappe.get_doc({"doctype": "Numero Bloqueado", "numero": "52 1 55 1111 0059", "motivo": "Desde el desk"}).insert(ignore_permissions=True)
		self.assertEqual((doc.name, doc.numero, doc.origen, doc.bloqueado_por, doc.activo), ("+5215511110059", "+5215511110059", "Desk", "Administrator", 1))
		with self.assertRaises(frappe.ValidationError):  # the 52 variant is the same number
			frappe.get_doc({"doctype": "Numero Bloqueado", "numero": "+525511110059"}).insert(ignore_permissions=True)
		self.assertTrue(self.consulta("+525511110059")["bloqueado"])
		self.assertEqual(self.consulta(TEL_CLIENTE, numero="+5215511110059")["bloqueado"], True)
		# a blocked caller can still be looked up, counted, blocked or unblocked, nothing else
		self.assertEqual(self.intento("+5215511110059")["accion"], "ignorar")
		self.assertEqual(self.llamar("mis_vehiculos", "+5215511110059")[1], {"error": "numero_bloqueado"})
