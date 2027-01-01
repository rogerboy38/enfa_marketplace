# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""instructions-26122203/04 (+ channels 26122216): Invitacion WhatsApp (wa.me link + QR + share text; the destination
is the channel ENFA Settings.canal_publico names). Every test rolls back; the QR files are deleted before the rollback."""

import frappe

from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp import invitacion_whatsapp as inv
from enfa_marketplace.tests.canales_pruebas import fijar_canal
from enfa_marketplace.tests.test_whatsapp_api import TEL_CLIENTE, BaseWhatsApp

BASE = "https://wa.me/15559020200?text=Hola%2C%20quiero%20cotizar%20un%20flete"


class TestInvitacionWhatsApp(BaseWhatsApp):
	def setUp(self):
		super().setUp()
		self.configurar(destino="+15559020200", texto="Hola, quiero cotizar un flete", compartir="Comparte este enlace:")

	def tearDown(self):
		for archivo in frappe.get_all("File", filters={"attached_to_doctype": "Invitacion WhatsApp"}, pluck="name"):
			frappe.delete_doc("File", archivo, ignore_permissions=True, force=True)
		super().tearDown()

	def configurar(self, destino, texto=None, compartir=None):
		fijar_canal("canal_publico", destino, entorno="sandbox", activo=1)
		if texto is not None:
			frappe.db.set_single_value("ENFA Settings", "mensaje_invitacion_whatsapp", texto)
		if compartir is not None:
			frappe.db.set_single_value("ENFA Settings", "mensaje_compartir_invitacion", compartir)
		frappe.clear_cache(doctype="ENFA Settings")

	def crear(self, **valores):
		doc = frappe.get_doc({"doctype": "Invitacion WhatsApp", "tipo": "General", "nombre": "General", **valores})
		doc.insert(ignore_permissions=True)
		return doc

	def archivo_qr(self, doc):
		return frappe.get_doc("File", {"attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "attached_to_field": "qr"})

	def test_enlace_general_y_qr(self):
		doc = self.crear()
		self.assertEqual((doc.enlace, doc.codigo_referido, doc.destino, doc.telefono_referidor, doc.estado_enlace), (BASE, None, "15559020200", None, "Vigente"))
		self.assertEqual(doc.mensaje_compartir, f"Comparte este enlace:\n{BASE}")
		self.assertTrue(doc.generado_en and doc.canal)
		doc.reload()
		archivo = self.archivo_qr(doc)
		self.assertEqual((doc.qr, doc.qr_enlace, archivo.is_private), (archivo.file_url, BASE, 0))
		self.assertTrue(archivo.get_content().startswith(b"\x89PNG"))
		# a save without changes keeps the same QR file
		doc.nota = "sin cambios en el enlace"
		doc.save()
		self.assertEqual(self.archivo_qr(doc).name, archivo.name)
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": doc.doctype, "attached_to_name": doc.name}), 1)

	def test_enlace_con_referidor(self):
		# the referrer party gives the number (custom_whatsapp set by BaseWhatsApp)
		doc = self.crear(tipo="Cliente", nombre="  Cliente   Referidor ", referidor_tipo="Customer", referidor=self.cliente)
		self.assertEqual((doc.nombre, doc.codigo_referido, doc.telefono_referidor), ("Cliente Referidor", "REF-5215511110001", TEL_CLIENTE))
		self.assertEqual(doc.enlace, BASE + "%20Ref%3A%20REF-5215511110001")
		# a typed phone in any spelling, the brief's example link exactly
		doc2 = self.crear(tipo="Proveedor", nombre="Taller Norte", telefono_referidor="+52 871 476 5066")
		self.assertEqual((doc2.codigo_referido, doc2.telefono_referidor), ("REF-528714765066", "+528714765066"))
		self.assertEqual(doc2.enlace, "https://wa.me/15559020200?text=Hola%2C%20quiero%20cotizar%20un%20flete%20Ref%3A%20REF-528714765066")
		self.assertEqual(self.archivo_qr(doc2).file_url, frappe.db.get_value(doc2.doctype, doc2.name, "qr"))
		# the type General ignores any referrer: base link
		doc3 = self.crear(tipo="General", nombre="Mostrador", telefono_referidor="+528714765066")
		self.assertEqual((doc3.enlace, doc3.codigo_referido), (BASE, None))

	def test_validaciones(self):
		with self.assertRaises(frappe.ValidationError):
			self.crear(tipo="Cliente", nombre="Sin referidor")
		with self.assertRaises(frappe.ValidationError):
			self.crear(tipo="Cliente", nombre="Teléfono corto", telefono_referidor="12345")
		with self.assertRaises(frappe.ValidationError):
			self.crear(tipo="Cliente", nombre="Tipo raro", referidor_tipo="Lead", referidor="X")
		self.configurar(destino=None)  # a channel without number cannot emit links
		with self.assertRaises(frappe.ValidationError):
			self.crear()
		self.assertEqual(frappe.db.count("Invitacion WhatsApp", {"nombre": ["in", ["Sin referidor", "Teléfono corto", "Tipo raro"]]}), 0)

	def test_textos_sin_cambios_no_regeneran(self):
		doc = self.crear(tipo="Transportista", nombre="Transportes Uno", telefono_referidor="528714765066")
		generado = frappe.db.get_value(doc.doctype, doc.name, "generado_en")
		qr = self.archivo_qr(doc).name
		ajustes = frappe.get_single("ENFA Settings")
		ajustes.ruta_cache_dias = (ajustes.ruta_cache_dias or 30) + 1
		ajustes.save()
		self.assertEqual((frappe.db.get_value(doc.doctype, doc.name, "generado_en"), self.archivo_qr(doc).name), (generado, qr))
		self.assertEqual(inv.enlace_whatsapp("15559020200", "  Hola,  quiero   cotizar un flete "), BASE)
