# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""instructions-26122212/13: the manual-onboarding bridge (Solicitud Alta Manual, solicitar_alta_manual, desk alert,
optional WhatsApp alert through a fake Kapso channel, hourly re-alert, resolution). Every test rolls back; the
outbound HTTP is always patched and frappe.log_error too (Error Log rows survive a rollback)."""

from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.utils import add_to_date, now_datetime

from enfa_marketplace import alta_manual
from enfa_marketplace.enfa_marketplace.doctype.solicitud_alta_manual.solicitud_alta_manual import cambiar_estado
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_whatsapp_api import TEL_CLIENTE, BaseWhatsApp

OPS = "enfa-ops-zz@test.enfa"


class TestAltaManual(BaseWhatsApp):
	NUEVO = "+5215511110061"

	def setUp(self):
		super().setUp()
		if not frappe.db.exists("User", OPS):
			frappe.get_doc(
				{"doctype": "User", "email": OPS, "first_name": "Ops ZZ", "user_type": "System User",
				 "send_welcome_email": 0, "roles": [{"role": "Operaciones"}]}
			).insert(ignore_permissions=True)
		self.configurar(por_whatsapp=0, numero="", plantilla="", horas=24)
		frappe.db.set_single_value("ENFA Settings", "rol_aviso_alta_manual", "Operaciones")
		frappe.db.set_single_value("ENFA Settings", "mensaje_alta_manual_usuario", "Gracias, ya avisé al equipo.")
		frappe.clear_cache(doctype="ENFA Settings")

	def configurar(self, por_whatsapp, numero, plantilla, horas):
		frappe.db.set_single_value("ENFA Settings", "aviso_alta_manual_por_whatsapp", por_whatsapp)
		frappe.db.set_single_value("ENFA Settings", "whatsapp_aviso_alta_manual", numero)
		frappe.db.set_single_value("ENFA Settings", "kapso_plantilla_aviso_alta_manual", plantilla)
		frappe.db.set_single_value("ENFA Settings", "horas_reaviso_alta_manual", horas)
		frappe.clear_cache(doctype="ENFA Settings")

	def configurar_kapso(self):
		doc = frappe.get_single("ENFA Settings")
		doc.kapso_api_url = "https://kapso.test/meta/whatsapp/v24.0/"
		doc.kapso_phone_number_id = "123456789012345"
		doc.kapso_api_key = "llave-kapso-de-prueba"
		doc.save()
		fijar_canal("canal_envios", "+15559020200", phone_number_id="123456789012345", entorno="sandbox", activo=1)
		frappe.clear_cache(doctype="ENFA Settings")

	def solicitar(self, telefono=NUEVO, **entrada):
		status, r = self.llamar("solicitar_alta_manual", telefono, input=entrada)
		self.assertEqual(status, 200, r)
		return r

	def todos_abiertos(self, solicitud):
		return frappe.db.count("ToDo", {"reference_type": "Solicitud Alta Manual", "reference_name": solicitud,
		                                "allocated_to": OPS, "status": "Open"})

	def alertas(self, solicitud):
		return frappe.db.count("Notification Log", {"document_type": "Solicitud Alta Manual", "document_name": solicitud,
		                                            "for_user": OPS, "type": "Alert"})

	def test_crea_avisa_y_no_duplica(self):
		r = self.solicitar(motivo="rol_ambiguo", nombre_perfil="Erendyra ZZ", mensaje="Hola, quiero  info")
		self.assertEqual((r["ok"], r["created"], r["estado"], r["intentos"]), (True, True, "Pendiente", 1))
		self.assertEqual((r["aviso_admin"], r["mensaje_usuario"]),
		                 ({"panel": True, "whatsapp": None, "motivo": None}, "Gracias, ya avisé al equipo."))
		self.assertTrue(r["lead"] and r["contact"])
		self.assertEqual((r["cliente"], r["transportista"], r["promocion_aplicada"], r["motivo"]), (None, None, False, "sin_codigo"))
		doc = frappe.get_doc("Solicitud Alta Manual", r["solicitud"])
		self.assertEqual((doc.telefono, doc.nombre_perfil, doc.rol_declarado, doc.motivo, doc.mensaje, doc.lead, doc.contact,
		                  doc.canal_aviso, doc.aviso_whatsapp_error),
		                 (self.NUEVO, "Erendyra ZZ", "Desconocido", "rol_ambiguo", "Hola, quiero info", r["lead"], r["contact"],
		                  "panel", None))
		self.assertTrue(doc.aviso_admin_enviado and doc.fecha_solicitud and doc.ultimo_contacto)
		self.assertEqual(frappe.db.get_value("Lead", r["lead"], "lead_name"), "Erendyra ZZ")
		self.assertEqual(self.todos_abiertos(doc.name), 1)
		self.assertTrue(self.llamar("identify_contact", self.NUEVO)[1]["alta_manual_pendiente"])
		# the person writes again (52 variant): the same request, counted, latest message, no second alert
		r2 = self.solicitar("+525511110061", motivo="datos_incompletos", rol_declarado="transportista", mensaje="Tengo un tortón")
		self.assertEqual((r2["solicitud"], r2["created"], r2["intentos"], r2["lead"], r2["aviso_admin"]),
		                 (doc.name, False, 2, r["lead"], {"panel": False, "whatsapp": None, "motivo": "solicitud_existente"}))
		doc.reload()
		self.assertEqual((doc.mensaje, doc.rol_declarado, doc.motivo, doc.intentos), ("Tengo un tortón", "Transportista", "rol_ambiguo", 2))
		self.assertEqual((self.todos_abiertos(doc.name), self.alertas(doc.name)), (1, 0))
		self.assertEqual(frappe.db.count("Solicitud Alta Manual", {"telefono": self.NUEVO}), 1)
		self.assertEqual(frappe.db.count("Lead", {"mobile_no": self.NUEVO}), 1)

	def test_cliente_existente_y_sin_crear_lead(self):
		leads = frappe.db.count("Lead")
		r = self.solicitar(TEL_CLIENTE, motivo="error_endpoint", mensaje="No me deja cotizar")
		self.assertEqual((r["created"], r["cliente"], r["transportista"], r["lead"]), (True, self.cliente, None, None))
		self.assertEqual(frappe.db.count("Lead"), leads)
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", r["solicitud"], ["cliente", "rol_declarado"]),
		                 (self.cliente, "Desconocido"))
		r = self.solicitar("+5215511110062", motivo="rol_ambiguo", crear_lead=0)
		self.assertEqual((r["created"], r["lead"], r["contact"], frappe.db.count("Lead")), (True, None, None, leads))
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", r["solicitud"], "telefono"), "+5215511110062")
		self.assertFalse(self.llamar("identify_contact", "+5215511110063")[1]["alta_manual_pendiente"])

	def test_referido_y_aviso_por_whatsapp(self):
		self.configurar_kapso()
		self.configurar(por_whatsapp=1, numero="+5215500000099", plantilla="", horas=24)
		respuesta = MagicMock(status_code=200, content=b"{}", json=lambda: {"messages": [{"id": "wamid.1"}]})
		with patch("enfa_marketplace.kapso.requests.post", return_value=respuesta) as post:
			r = self.solicitar(motivo="transportista_sin_contrato", rol_declarado="Transportista", nombre_perfil="Trans ZZ",
			                   codigo_referido="REF-5215511110001", mensaje="Soy transportista")
		self.assertEqual(r["aviso_admin"], {"panel": True, "whatsapp": True, "motivo": None})
		self.assertEqual((r["promocion_aplicada"], r["dias_acreditados"], r["referido_por"], r["codigo_referido"]),
		                 (True, 5, self.cliente, "REF-5215511110001"))
		doc = frappe.get_doc("Solicitud Alta Manual", r["solicitud"])
		self.assertEqual((doc.codigo_referido, doc.referido_promocion, doc.canal_aviso, doc.rol_declarado),
		                 ("REF-5215511110001", r["referido_promocion"], "panel+whatsapp", "Transportista"))
		cuerpo = post.call_args.kwargs["json"]
		self.assertEqual((cuerpo["to"], cuerpo["type"]), ("5215500000099", "text"))
		for parte in ("Trans ZZ", self.NUEVO, "Transportista", "transportista_sin_contrato", doc.name, "Soy transportista"):
			self.assertIn(parte, cuerpo["text"]["body"])
		# a configured template is used instead of free text
		self.configurar(por_whatsapp=1, numero="+5215500000099", plantilla="enfa_aviso_alta_manual", horas=24)
		with patch("enfa_marketplace.kapso.requests.post", return_value=respuesta) as post:
			r = self.solicitar("+5215511110064", motivo="otro", nombre_perfil="Otra ZZ")
		cuerpo = post.call_args.kwargs["json"]
		self.assertEqual((r["aviso_admin"]["whatsapp"], cuerpo["type"], cuerpo["template"]["name"]), (True, "template", "enfa_aviso_alta_manual"))
		parametros = [p["text"] for p in cuerpo["template"]["components"][0]["parameters"]]
		self.assertEqual(parametros, ["Otra ZZ", "+5215511110064", "Desconocido", "otro", r["solicitud"]])
		# a failing send never fails the call; the request is in the panel and records the error
		with patch("enfa_marketplace.kapso.requests.post", side_effect=requests.ConnectionError("caído")), \
		     patch("frappe.log_error") as log_error:
			r = self.solicitar("+5215511110065", motivo="canal_no_habilitado")
		self.assertEqual(r["aviso_admin"], {"panel": True, "whatsapp": False, "motivo": "error_envio"})
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", r["solicitud"], ["estado", "canal_aviso", "aviso_whatsapp_error"]),
		                 ("Pendiente", "panel", "error_envio"))
		self.assertEqual(log_error.call_args.kwargs["title"], f"ENFA alta manual whatsapp {r['solicitud']}")
		# WhatsApp on but no admin number: panel only, reason reported
		self.configurar(por_whatsapp=1, numero="", plantilla="", horas=24)
		with patch("enfa_marketplace.kapso.requests.post") as post:
			r = self.solicitar("+5215511110066", motivo="otro")
		self.assertEqual((r["aviso_admin"], post.called), ({"panel": True, "whatsapp": False, "motivo": "sin_numero_admin"}, False))

	def test_reaviso_y_resolucion(self):
		r = self.solicitar(motivo="rol_ambiguo", nombre_perfil="Re ZZ")
		doc = frappe.get_doc("Solicitud Alta Manual", r["solicitud"])
		self.assertEqual(alta_manual.reavisar_pendientes(), 0)  # alerted a moment ago
		frappe.db.set_value(doc.doctype, doc.name, "aviso_admin_enviado", add_to_date(now_datetime(), hours=-25), update_modified=False)
		self.assertEqual(alta_manual.reavisar_pendientes(), 1)
		self.assertEqual(self.alertas(doc.name), 1)
		doc.reload()
		self.assertGreater(doc.aviso_admin_enviado, add_to_date(now_datetime(), minutes=-1))
		self.assertEqual(alta_manual.reavisar_pendientes(), 0)  # just re-alerted
		self.configurar(por_whatsapp=0, numero="", plantilla="", horas=0)  # 0 = off
		frappe.db.set_value(doc.doctype, doc.name, "aviso_admin_enviado", add_to_date(now_datetime(), hours=-48), update_modified=False)
		self.assertEqual(alta_manual.reavisar_pendientes(), 0)
		self.configurar(por_whatsapp=0, numero="", plantilla="", horas=24)
		# operations works the request: En proceso, then Resuelta (needs the party or a note)
		frappe.set_user(OPS)
		try:
			cambiar_estado(doc.name, "En proceso")
			doc.reload()
			self.assertEqual((doc.estado, doc.atendido_por, doc.fecha_resolucion), ("En proceso", OPS, None))
			self.assertEqual(alta_manual.reavisar_pendientes(), 0)  # only Pendiente is re-alerted
			with self.assertRaises(frappe.ValidationError):
				cambiar_estado(doc.name, "Resuelta")
			cambiar_estado(doc.name, "Resuelta", cliente=self.cliente, nota="Alta hecha en el desk")
		finally:
			frappe.set_user("Administrator")
		doc.reload()
		self.assertEqual((doc.estado, doc.atendido_por, doc.cliente), ("Resuelta", OPS, self.cliente))
		self.assertTrue(doc.fecha_resolucion)
		self.assertIn("Alta hecha en el desk", doc.notas)
		self.assertEqual(self.todos_abiertos(doc.name), 0)
		self.assertFalse(self.llamar("identify_contact", self.NUEVO)[1]["alta_manual_pendiente"])
		# after the resolution the same phone can file a new request
		r2 = self.solicitar(motivo="otro")
		self.assertEqual((r2["created"], r2["solicitud"] != doc.name), (True, True))

	def test_errores_motivo_desconocido_y_sin_usuarios(self):
		self.assertEqual(self.llamar("solicitar_alta_manual", self.NUEVO, input={})[1], {"error": "falta_campo", "campo": "motivo"})
		self.assertEqual(self.llamar("solicitar_alta_manual", None, input={"motivo": "otro"})[1], {"error": "falta_campo", "campo": "phone"})
		r = self.solicitar(motivo="Algo raro", rol_declarado="CLIENTE")
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", r["solicitud"], ["motivo", "rol_declarado"]), ("otro", "Cliente"))
		# a role without users: the request still exists, the response says why nobody was alerted
		frappe.get_doc({"doctype": "Role", "role_name": "_Test ENFA Rol Vacio", "desk_access": 1}).insert(ignore_permissions=True)
		frappe.db.set_single_value("ENFA Settings", "rol_aviso_alta_manual", "_Test ENFA Rol Vacio")
		frappe.clear_cache(doctype="ENFA Settings")
		r2 = self.solicitar("+5215511110067", motivo="otro")
		self.assertEqual((r2["created"], r2["aviso_admin"]), (True, {"panel": False, "whatsapp": None, "motivo": "sin_usuarios_rol"}))
		self.assertEqual(frappe.db.get_value("Solicitud Alta Manual", r2["solicitud"], "canal_aviso"), "ninguno")
		# the controller refuses a second open request for the same phone
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Solicitud Alta Manual", "telefono": "52 1 55 1111 0067", "motivo": "otro"}).insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Solicitud Alta Manual", "telefono": "12345", "motivo": "otro"}).insert(ignore_permissions=True)
