# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""instructions-26122214/15/16: Canal WhatsApp rows and the ENFA Settings pointers; the Kapso read-only endpoint
canal_whatsapp; the Kapso sender and the widget CTA reading their channels; the hybrid rule on invitations; the
idempotent migration patch. Every test rolls back; QR files are deleted before the rollback."""

from unittest.mock import patch

import frappe

from enfa_marketplace import canales, kapso
from enfa_marketplace.api import public
from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp import invitacion_whatsapp as inv
from enfa_marketplace.patches.v1_2 import canales_whatsapp as patch_canales
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_whatsapp_api import BaseWhatsApp

OPS = "enfa-ops-canales@test.enfa"
BASE = "https://wa.me/15559020200?text=Hola%2C%20quiero%20cotizar%20un%20flete"


class TestCanalesWhatsApp(BaseWhatsApp):
	def setUp(self):
		super().setUp()
		if not frappe.db.exists("User", OPS):
			frappe.get_doc(
				{"doctype": "User", "email": OPS, "first_name": "Ops Canales ZZ", "user_type": "System User",
				 "send_welcome_email": 0, "roles": [{"role": "Operaciones"}]}
			).insert(ignore_permissions=True)
		frappe.db.set_single_value("ENFA Settings", "rol_aviso_alta_manual", "Operaciones")
		frappe.db.set_single_value("ENFA Settings", "mensaje_invitacion_whatsapp", "Hola, quiero cotizar un flete")
		frappe.db.set_single_value("ENFA Settings", "mensaje_compartir_invitacion", "Comparte:")
		self.publico = fijar_canal("canal_publico", "+15559020200", entorno="sandbox", activo=1, aprobado=0, phone_number_id="", waba_id="")
		frappe.clear_cache(doctype="ENFA Settings")

	def tearDown(self):
		for archivo in frappe.get_all("File", filters={"attached_to_doctype": "Invitacion WhatsApp"}, pluck="name"):
			frappe.delete_doc("File", archivo, ignore_permissions=True, force=True)
		super().tearDown()

	def invitacion(self, **valores):
		doc = frappe.get_doc({"doctype": "Invitacion WhatsApp", "tipo": "General", "nombre": "General", **valores})
		doc.insert(ignore_permissions=True)
		return doc

	def canal_api(self, telefono=None, **cuerpo):
		return self.llamar("canal_whatsapp", telefono, **cuerpo)

	def test_validaciones_del_canal(self):
		doc = frappe.get_doc({"doctype": "Canal WhatsApp", "canal": " Prod_MX ", "numero": "52 1 871 205 4358",
		                      "entorno": "produccion", "phone_number_id": " 111 ", "aprobado": 1})
		doc.insert(ignore_permissions=True)
		self.assertEqual((doc.name, doc.numero, doc.digitos, doc.phone_number_id), ("prod_mx", "+5218712054358", "5218712054358", "111"))
		self.assertTrue(doc.fecha_aprobacion)
		doc.canal = "otro"
		doc.save()  # autoname field: Frappe syncs the identifier back to the record name, so it cannot change
		self.assertEqual((doc.canal, doc.name, frappe.db.get_value("Canal WhatsApp", "prod_mx", "canal")), ("prod_mx", "prod_mx", "prod_mx"))
		for valores in ({"canal": "Con Espacios"}, {"canal": "ok_canal", "numero": "12345"}, {"canal": "ok_canal2", "aprobado": 1}):
			with self.assertRaises(frappe.ValidationError, msg=valores):
				frappe.get_doc({"doctype": "Canal WhatsApp", "entorno": "sandbox", **valores}).insert(ignore_permissions=True)
		# the same number elsewhere must carry the same Meta id
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Canal WhatsApp", "canal": "otro_mx", "numero": "+5218712054358", "phone_number_id": "222"}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Canal WhatsApp", "canal": "otro_mx", "numero": "+5218712054358", "phone_number_id": "111"}).insert(ignore_permissions=True)
		self.assertEqual(canales.bloqueo(doc), (False, None))
		doc.aprobado = 0
		doc.save()
		self.assertEqual((canales.bloqueo(doc), doc.fecha_aprobacion), ((True, "no_aprobado"), None))
		doc.activo = 0
		doc.save()
		self.assertEqual(canales.bloqueo(doc), (True, "inactivo"))
		self.assertEqual(canales.bloqueo(None), (True, "canal_no_configurado"))

	def test_endpoint_canal_whatsapp(self):
		status, r = self.canal_api()
		self.assertEqual(status, 200, r)
		self.assertEqual((r["canal"], r["numero"], r["digitos"], r["entorno"], r["activo"], r["aprobado"], r["bloqueado"], r["motivo_bloqueo"], r["enlace_base"]),
		                 (self.publico, "+15559020200", "15559020200", "sandbox", True, False, False, None, BASE))
		self.assertEqual(set(r), {"canal", "descripcion", "numero", "digitos", "phone_number_id", "waba_id", "entorno", "activo",
		                          "aprobado", "fecha_aprobacion", "bloqueado", "motivo_bloqueo", "enlace_base"})
		# by pointer and by identifier, with or without a caller phone
		self.assertEqual(self.canal_api(canal="canal_publico")[1]["canal"], self.publico)
		self.assertEqual(self.canal_api("+5215511110001", input={"canal": self.publico})[1]["digitos"], "15559020200")
		cotizador = fijar_canal("canal_cotizador", "+5215511110096")
		self.assertEqual(self.canal_api(canal="canal_cotizador")[1]["numero"], "+5215511110096")
		self.assertEqual(self.canal_api(canal=cotizador)[1]["numero"], "+5215511110096")
		# a productive channel without approval is reported blocked, with the reason and no base link
		fijar_canal("canal_publico", entorno="produccion", aprobado=0)
		r = self.canal_api()[1]
		self.assertEqual((r["bloqueado"], r["motivo_bloqueo"], r["enlace_base"], r["numero"]), (True, "no_aprobado", None, "+15559020200"))
		self.assertEqual(self.canal_api(canal="no-existe")[1], {"error": "canal_no_encontrado", "canal": "no-existe"})
		frappe.db.set_single_value("ENFA Settings", "canal_sandbox", "")
		frappe.clear_cache(doctype="ENFA Settings")
		self.assertEqual(self.canal_api(canal="canal_sandbox")[1], {"error": "canal_no_configurado", "canal": "canal_sandbox"})
		self.assertEqual(self.llamar("canal_whatsapp", usuario="Guest")[0], 403)

	def test_sender_y_widget_leen_sus_canales(self):
		# Kapso sender: the id comes from canal_envios, the legacy field is ignored once the channel exists
		frappe.db.set_single_value("ENFA Settings", "kapso_phone_number_id", "legacy-id")
		envios = fijar_canal("canal_envios", "+15559020200", phone_number_id="987654321098765")
		frappe.clear_cache(doctype="ENFA Settings")
		self.assertEqual((kapso.ajustes().phone_number_id, kapso.ajustes().canal), ("987654321098765", envios))
		self.assertFalse(kapso.configurado())  # no API key in tests
		fijar_canal("canal_envios", activo=0)
		self.assertTrue(kapso.ajustes().bloqueado)
		# widget / public form CTA: canal_cotizador, never whatsapp_plataforma
		frappe.db.set_single_value("ENFA Settings", "whatsapp_plataforma", "+5215511110096")
		fijar_canal("canal_cotizador", "+5215511110097")
		frappe.clear_cache(doctype="ENFA Settings")
		self.assertEqual(public.whatsapp_destino(), "+5215511110097")
		frappe.db.set_value("Supplier", self.t1, {"custom_slug": "zz-canal-slug", "custom_public_enabled": 1})
		self.assertEqual(public.whatsapp_destino("zz-canal-slug"), "+5215511110002")  # the carrier's own number first
		fijar_canal("canal_cotizador", activo=0)
		self.assertIsNone(public.whatsapp_destino())  # blocked channel: no button
		fijar_canal("canal_cotizador", None, activo=1)
		self.assertIsNone(public.whatsapp_destino())

	def test_invitacion_usa_el_canal_y_bloqueo(self):
		doc = self.invitacion()
		self.assertEqual((doc.canal, doc.destino, doc.canal_entorno, doc.estado_enlace, doc.enlace), (self.publico, "15559020200", "sandbox", "Vigente", BASE))
		sandbox = fijar_canal("canal_sandbox", "+5215511110098")
		doc2 = self.invitacion(nombre="General", canal=sandbox)
		self.assertEqual((doc2.canal, doc2.destino), (sandbox, "5215511110098"))
		# productive without approval: blocked with the reason; approved: allowed
		fijar_canal("canal_publico", entorno="produccion", aprobado=0)
		with self.assertRaises(frappe.ValidationError) as ctx:
			self.invitacion()
		self.assertIn("no aprobado", str(ctx.exception))
		fijar_canal("canal_publico", aprobado=1)
		self.assertEqual(self.invitacion().canal_entorno, "produccion")
		fijar_canal("canal_publico", activo=0)
		with self.assertRaises(frappe.ValidationError):
			self.invitacion()
		frappe.db.set_single_value("ENFA Settings", "canal_publico", "")
		frappe.clear_cache(doctype="ENFA Settings")
		with self.assertRaises(frappe.ValidationError):
			self.invitacion()

	def test_regla_hibrida(self):
		borrador = self.invitacion(nombre="General")
		publicada = self.invitacion(tipo="Cliente", nombre="Publicada ZZ", telefono_referidor="+528714765066", publicado=1)
		inactiva = self.invitacion(nombre="General", activo=0)
		qr_publicada = frappe.db.get_value("File", {"attached_to_name": publicada.name, "attached_to_field": "qr"}, "name")
		alertas = lambda: frappe.db.count("Notification Log", {"document_type": "Invitacion WhatsApp", "for_user": OPS, "type": "Alert"})
		# the channel changes number
		fijar_canal("canal_publico", "+5218712054358")
		borrador.reload(); publicada.reload(); inactiva.reload()
		self.assertEqual((borrador.estado_enlace, borrador.destino, borrador.enlace),
		                 ("Vigente", "5218712054358", "https://wa.me/5218712054358?text=Hola%2C%20quiero%20cotizar%20un%20flete"))
		self.assertTrue(borrador.qr)
		self.assertEqual((publicada.estado_enlace, publicada.destino, publicada.qr, publicada.qr_enlace), ("Desactualizado", "15559020200", None, None))
		self.assertFalse(frappe.db.exists("File", qr_publicada))
		self.assertEqual((inactiva.estado_enlace, inactiva.destino, inactiva.qr), ("Desactualizado", "15559020200", None))
		self.assertEqual(alertas(), 1)
		# a confirmed regeneration brings the published one back
		r = inv.regenerar(publicada.name)
		publicada.reload()
		self.assertEqual((r["estado_enlace"], publicada.estado_enlace, publicada.destino), ("Vigente", "Vigente", "5218712054358"))
		self.assertTrue(publicada.qr and publicada.enlace.endswith("%20Ref%3A%20REF-528714765066"))
		# the channel gets blocked: every invitation is marked and loses its QR; regenerating fails with the reason
		fijar_canal("canal_publico", entorno="produccion", aprobado=0)
		for d in (borrador, publicada, inactiva):
			d.reload()
			self.assertEqual((d.estado_enlace, d.motivo_bloqueo, d.qr), ("Bloqueado", "no_aprobado", None))
		with self.assertRaises(frappe.ValidationError):
			inv.regenerar(publicada.name)
		# approved again: drafts regenerate, published waits for a confirmation
		fijar_canal("canal_publico", aprobado=1)
		borrador.reload(); publicada.reload()
		self.assertEqual((borrador.estado_enlace, publicada.estado_enlace, alertas()), ("Vigente", "Desactualizado", 2))
		# a text change follows the same rule
		inv.regenerar(publicada.name)
		ajustes = frappe.get_single("ENFA Settings")
		ajustes.mensaje_invitacion_whatsapp = "Hola, quiero cotizar"
		ajustes.save()
		borrador.reload(); publicada.reload()
		self.assertEqual((borrador.estado_enlace, borrador.enlace, publicada.estado_enlace),
		                 ("Vigente", "https://wa.me/5218712054358?text=Hola%2C%20quiero%20cotizar", "Desactualizado"))
		self.assertEqual(frappe.db.count("Invitacion WhatsApp"), 3)

	def test_patch_idempotente(self):
		frappe.db.set_single_value("ENFA Settings", "whatsapp_invitaciones", "+15559020200")
		frappe.db.set_single_value("ENFA Settings", "whatsapp_plataforma", "+5215511110096")
		frappe.db.set_single_value("ENFA Settings", "kapso_phone_number_id", "555000111222333")
		for puntero in canales.PUNTEROS:
			frappe.db.set_single_value("ENFA Settings", puntero, "")
		frappe.clear_cache(doctype="ENFA Settings")
		for canal in ("publico", "envios", "cotizador", "sandbox"):
			if frappe.db.exists("Canal WhatsApp", canal):
				frappe.db.set_value("Invitacion WhatsApp", {"canal": canal}, "canal", None, update_modified=False)
				frappe.delete_doc("Canal WhatsApp", canal, ignore_permissions=True, force=True)
		patch_canales.execute()
		patch_canales.execute()
		filas = {d.name: d for d in frappe.get_all("Canal WhatsApp", filters={"name": ["in", ["publico", "envios", "cotizador", "sandbox"]]},
		                                           fields=["name", "numero", "phone_number_id", "entorno", "activo", "aprobado"])}
		self.assertEqual(len(filas), 4)
		self.assertEqual((filas["publico"].numero, filas["envios"].numero, filas["envios"].phone_number_id, filas["cotizador"].numero, filas["sandbox"].numero),
		                 ("+15559020200", "+15559020200", "555000111222333", "+5215511110096", "+15559020200"))
		self.assertTrue(all(f.entorno == "sandbox" and f.activo and not f.aprobado for f in filas.values()))
		self.assertEqual([frappe.db.get_single_value("ENFA Settings", p) for p in canales.PUNTEROS], ["publico", "envios", "cotizador", "sandbox"])
		# legacy values untouched
		self.assertEqual(frappe.db.get_single_value("ENFA Settings", "whatsapp_plataforma"), "+5215511110096")
