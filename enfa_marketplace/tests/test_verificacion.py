# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P4b (spec 3.8, 3.5 with D6 / D9 / D10, 11, 12.1; instructions-26122522, re-reviews instructions-26122601
and -26122602): carrier verification. The badge reads only Supplier.custom_verificacion_estado, on any plan; the
carrier uploads two PRIVATE documents and sends RFC and SICT permit number; Operaciones verifies, rejects or revokes;
the documents are never public and their File rows (or any copy of their bytes) are staff-only beyond reading;
reviewed-data changes reset the state; verification and page approval are independent.

Every test rolls back to the BaseV5 savepoint. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

import io
import json
import os
import re

import frappe
from frappe.utils import set_request
from PIL import Image
from pypdf import PdfWriter
from werkzeug.exceptions import Forbidden

from enfa_marketplace import verificacion
from enfa_marketplace.api import landing as api_landing
from enfa_marketplace.api import public
from enfa_marketplace.landing import consultas
from enfa_marketplace.tests.test_landing import DUENO, BaseLanding
from enfa_marketplace.tests.test_public_api import SLUG
from enfa_marketplace.www.transportista import operacion as www_operacion

INTRUSO = "zz-verificacion-otro@example.com"  # portal user of carrier 2
OPS = "zz-verificacion-ops@example.com"  # Operaciones
DESK = "zz-verificacion-desk@example.com"  # a Desk user outside Operaciones / System Manager (Sales User)
RFC_EMPRESA = "ABC010101AB1"  # 12 characters
RFC_PERSONA = "ABCD010101AB1"  # 13 characters
PALABRAS_PROHIBIDAS = re.compile(r"garantiz|certificad|asegurad", re.I)


def pdf_bytes(color=(10, 20, 30)):
	"""A real small PDF (Pillow writes a valid one); its own bytes per colour."""
	buf = io.BytesIO()
	Image.new("RGB", (8, 8), color).save(buf, format="PDF")
	return buf.getvalue()


def png_bytes(color=(1, 2, 3)):
	buf = io.BytesIO()
	Image.new("RGB", (4, 4), color).save(buf, format="PNG")
	return buf.getvalue()


class TestVerificacion(BaseLanding):
	def setUp(self):
		super().setUp()
		api_landing.limpiar_cache_todo()
		self.dueno()
		for email, nombre, rol in ((OPS, "ZZ Ops", "Operaciones"), (DESK, "ZZ Desk", "Sales User")):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": nombre, "send_welcome_email": 0, "roles": [{"role": rol}]}
				).insert(ignore_permissions=True)
		frappe.db.set_value(
			"Supplier",
			self.t1,
			{
				"tax_id": None,
				"custom_permiso_sict_numero": None,
				"custom_constancia_fiscal": None,
				"custom_permiso_sict_documento": None,
				"custom_verificacion_estado": "Sin verificar",
				"custom_verificacion_motivo": None,
				"custom_verificado_por": None,
				"custom_verificado_en": None,
			},
		)

	# --- helpers -------------------------------------------------------------------------------------------------

	def como(self, usuario, funcion, *args, **kwargs):
		frappe.set_user(usuario)
		try:
			return getattr(api_landing, funcion)(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []

	def subir(self, contenido, campo="custom_constancia_fiscal", nombre="documento.pdf", usuario=DUENO):
		set_request(method="POST", path="/api/method/enfa_marketplace.api.landing.subir_documento_verificacion", data={"file": (io.BytesIO(contenido), nombre)})
		try:
			return self.como(usuario, "subir_documento_verificacion", SLUG, campo)
		finally:
			del frappe.local.request

	def documentos(self):
		self.subir(pdf_bytes(), "custom_constancia_fiscal")
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")

	def enviar(self, rfc=RFC_EMPRESA, permiso="SICT-123456", tipo="SICT", usuario=DUENO):
		return self.como(usuario, "enviar_verificacion", SLUG, rfc, permiso, tipo)

	def verificar(self, usuario=OPS, supplier=None, modificado=None):
		return self.como(usuario, "verificar", supplier or self.t1, modificado)

	def rechazar(self, motivo, usuario=OPS, modificado=None):
		return self.como(usuario, "rechazar_verificacion", self.t1, motivo, modificado)

	def modificado(self):
		"""What the reviewer's Desk form shows as `modified`."""
		return str(frappe.db.get_value("Supplier", self.t1, "modified"))

	def sup(self, *campos):
		return frappe.db.get_value("Supplier", self.t1, list(campos), as_dict=True)

	def descargar(self, url, usuario):
		"""What /private/files/<name> does for `usuario`: the werkzeug Response, or the exception class."""
		set_request(method="GET", path=url)
		frappe.local.form_dict = frappe._dict()
		frappe.set_user(usuario)
		try:
			return frappe.utils.response.download_private_file(url)
		except Exception as e:  # noqa: BLE001 - the class is the assertion
			return type(e)
		finally:
			frappe.set_user("Administrator")
			frappe.local.form_dict = frappe._dict()
			del frappe.local.request

	def assert400(self, callable_, *args, texto=None, **kwargs):
		with self.assertRaises(frappe.ValidationError) as cm:
			callable_(*args, **kwargs)
		self.assertEqual(getattr(cm.exception, "http_status_code", None), 400, str(cm.exception))
		if texto:
			self.assertIn(texto, str(cm.exception))
		return cm.exception

	def archivo(self, campo):
		"""The File row of one of t1's verification documents."""
		return frappe.get_doc("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": campo})

	def intentar(self, accion, usuario=DUENO):
		"""Run `accion` as `usuario` (the carrier by default): its result, or the exception class."""
		frappe.set_user(usuario)
		try:
			return accion()
		except Exception as e:  # noqa: BLE001 - the class is the assertion
			return type(e)
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []

	def publico_en_disco(self, url):
		return os.path.exists(frappe.get_site_path("public", "files", url.rsplit("/", 1)[1]))

	def archivo_de(self, usuario, nombre, contenido, is_private=1, **campos):
		"""An ordinary File owned by `usuario` (its own earlier upload), created past the permission check."""
		frappe.set_user(usuario)
		try:
			return frappe.get_doc({"doctype": "File", "file_name": nombre, "is_private": is_private, "content": contenido, **campos}).insert(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")

	def verificado_con(self, contenido):
		"""t1 verified with these bytes as its tax certificate (and a PNG permit): the certificate's File row."""
		self.subir(contenido, "custom_constancia_fiscal", nombre="constancia.pdf")
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
		self.enviar(permiso="SICT-1")
		self.verificar()
		return self.archivo("custom_constancia_fiscal")

	def estados(self):
		return tuple(frappe.db.get_value("Supplier", s, "custom_verificacion_estado") for s in (self.t1, self.t2))

	# --- tests ---------------------------------------------------------------------------------------------------

	def test_insignia_por_estado_nunca_por_plan(self):
		"""D6 / D9: a Pro carrier Sin verificar shows no badge, a verified Gratis carrier does; the tooltip names what
		was reviewed and promises nothing; insignia_verificada is gone from the plan features and the plan list."""
		self.plan("Pro")
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn("lp-badge--ok", html)
		self.assertNotIn("Verificado", html)
		self.plan("Gratis")
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "Verificado")
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("lp-badge--ok", html)
		self.assertIn("Verificado", html)
		self.assertIn('title="RFC y permiso SICT revisados por ENFA"', html)
		self.assertIsNone(PALABRAS_PROHIBIDAS.search(html), PALABRAS_PROHIBIDAS.search(html))
		for estado in ("En revisión", "Rechazado", "Sin verificar", None):
			frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", estado)
			self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"), estado)
		for plan in ("Gratis", "Pro", "Premium", None):
			self.assertNotIn("insignia_verificada", public.features_por_plan(plan), plan)
		self.assertNotIn("insignia_verificada", [clave for clave, _etiqueta in www_operacion.ETIQUETAS_FUNCIONES])
		self.assertNotIn("Insignia de verificado", self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO))

	def test_documentos_privados_nunca_publicos(self):
		"""Spec 11 / 3.8: the uploads are private Files attached to the Supplier; guest and another carrier get 403,
		staff reads them; no URL reaches the landing, the snapshot, the public API or the portal page."""
		self.publicar()
		self.usuario_portal(INTRUSO, self.t2)
		# refusals: wrong field, wrong type, empty, too big, another carrier
		self.assert400(self.subir, pdf_bytes(), campo="custom_logo", texto="Documento no válido")
		self.assert400(self.subir, b"GIF89a" + b"\x00" * 30, nombre="x.pdf", texto="Solo se aceptan documentos PDF, JPG o PNG")
		self.assert400(self.subir, b"<html>no</html>", nombre="x.pdf", texto="Solo se aceptan")
		self.assert400(self.subir, b"", texto="Adjunta el documento")
		from unittest.mock import patch

		with patch.object(verificacion, "MAX_DOCUMENTO_BYTES", 64):
			self.assert400(self.subir, pdf_bytes(), texto="supera")
		self.assertRaises(frappe.PermissionError, self.subir, pdf_bytes(), usuario=INTRUSO)
		self.assertRaises(frappe.PermissionError, self.subir, pdf_bytes(), usuario="Guest")
		# the uploads
		r = self.subir(pdf_bytes(), "custom_constancia_fiscal")
		r2 = self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		self.assertTrue(r["ok"] and r2["ok"])
		self.assertNotIn("/private/files/", json.dumps(r) + json.dumps(r2))  # the answers carry names and dates, never URLs
		sup = self.sup("custom_constancia_fiscal", "custom_permiso_sict_documento", "custom_verificacion_estado")
		for url, campo in ((sup.custom_constancia_fiscal, "custom_constancia_fiscal"), (sup.custom_permiso_sict_documento, "custom_permiso_sict_documento")):
			self.assertTrue(url.startswith("/private/files/"), url)
			archivo = frappe.get_doc("File", {"file_url": url})
			self.assertEqual((archivo.is_private, archivo.attached_to_doctype, archivo.attached_to_name, archivo.attached_to_field, archivo.owner), (1, "Supplier", self.t1, campo, DUENO))
			self.assertTrue(archivo.exists_on_disk())
			# only the badge is public: guest and another carrier are refused, staff and the uploading carrier read it
			self.assertIs(self.descargar(url, "Guest"), Forbidden)
			self.assertIs(self.descargar(url, INTRUSO), Forbidden)
			self.assertEqual(self.descargar(url, "Administrator").status_code, 200)
			self.assertEqual(self.descargar(url, OPS).status_code, 200)
			self.assertEqual(self.descargar(url, DUENO).status_code, 200)
			self.assertTrue(verificacion.documento_privado(url))
			# never in anything public
			self.assertNotIn(url, self.html(f"/transportista/{SLUG}/landing"))
			self.assertNotIn(url, json.dumps(consultas.snapshot_publico(self.t1), default=str))
			self.assertNotIn(url, json.dumps(public.transportista_publico(SLUG), default=str))
			self.assertNotIn(url, self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO))
			self.assertNotIn(url, json.dumps(verificacion.resumen(self.t1), default=str))
		self.assertEqual(sup.custom_verificacion_estado, "Sin verificar")
		self.assertFalse(verificacion.documento_privado("/files/publico.pdf"))
		self.assertFalse(verificacion.documento_privado("/private/files/../x.pdf"))
		# replacing a document drops the previous upload and sends a request in progress back to Sin verificar
		self.enviar()
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "En revisión")
		anterior = sup.custom_constancia_fiscal
		r3 = self.subir(pdf_bytes((99, 98, 97)), "custom_constancia_fiscal", nombre="nueva.pdf")
		nuevo = self.sup("custom_constancia_fiscal", "custom_verificacion_estado")
		self.assertNotEqual(nuevo.custom_constancia_fiscal, anterior)
		self.assertEqual((nuevo.custom_verificacion_estado, r3["estado"]), ("Sin verificar", "Sin verificar"))
		self.assertFalse(frappe.db.exists("File", {"file_url": anterior}))
		self.assertTrue(frappe.db.exists("File", {"file_url": nuevo.custom_constancia_fiscal, "is_private": 1}))

	def test_enviar_verificacion_reglas(self):
		"""Spec 3.8: the four items, RFC format (12 / 13), only SICT permits, tax_id stored once and never overwritten."""
		self.publicar()
		self.assert400(self.enviar, texto="Sube el documento: Constancia")
		self.subir(pdf_bytes(), "custom_constancia_fiscal")
		self.assert400(self.enviar, texto="Sube el documento: Documento del permiso SICT")
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		for malo in ("ABC", "ABC010101AB", "ABCDE010101AB1", "ABC01010AB12", "123456789012", ""):
			self.assert400(self.enviar, rfc=malo, texto="12 o 13 caracteres")
		self.assert400(self.enviar, permiso="  ", texto="Indica el número de permiso SICT")
		self.assert400(self.enviar, permiso="P" * 61, texto="supera el máximo")
		# a state or local permit does not qualify: refused, nothing stored, the page stays published without the badge
		for tipo in ("Estatal", "Local", "municipal"):
			self.assert400(self.enviar, tipo=tipo, texto="Se requiere permiso SICT")
		sup = self.sup("custom_verificacion_estado", "tax_id", "custom_permiso_sict_numero")
		self.assertEqual((sup.custom_verificacion_estado, sup.tax_id, sup.custom_permiso_sict_numero), ("Sin verificar", None, None))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn("lp-badge--ok", html)
		# the request: normalised RFC, upper-case permit, state En revisión, reason / stamps cleared
		r = self.enviar(rfc="abc 010101 ab1", permiso="sict 123456")
		self.assertEqual((r["ok"], r["estado"], r["rfc"], r["permiso"], r["rfc_bloqueado"]), (True, "En revisión", RFC_EMPRESA, "SICT 123456", True))
		sup = self.sup("custom_verificacion_estado", "tax_id", "custom_permiso_sict_numero", "custom_verificacion_motivo", "custom_verificado_por")
		self.assertEqual((sup.custom_verificacion_estado, sup.tax_id, sup.custom_permiso_sict_numero, sup.custom_verificacion_motivo, sup.custom_verificado_por), ("En revisión", RFC_EMPRESA, "SICT 123456", None, None))
		self.assertEqual(self.pagina_estado(), "Publicada")  # the page review is untouched
		# a differing RFC stores nothing and points to the staff (tax_id may be in fiscal use)
		self.assert400(self.enviar, rfc=RFC_PERSONA, permiso="OTRO-1", texto="Contacta al personal")
		sup2 = self.sup("custom_verificacion_estado", "tax_id", "custom_permiso_sict_numero")
		self.assertEqual((sup2.custom_verificacion_estado, sup2.tax_id, sup2.custom_permiso_sict_numero), ("En revisión", RFC_EMPRESA, "SICT 123456"))
		# the same RFC written with separators is accepted again
		self.assertEqual(self.enviar(rfc="ABC-010101-AB1", permiso="SICT-999")["estado"], "En revisión")
		self.assertEqual(self.sup("custom_permiso_sict_numero").custom_permiso_sict_numero, "SICT-999")
		# a tax_id set by staff before the carrier's request is never overwritten
		frappe.db.set_value("Supplier", self.t1, "tax_id", RFC_PERSONA)
		self.assert400(self.enviar, rfc=RFC_EMPRESA, texto="Contacta al personal")
		self.assertEqual(self.sup("tax_id").tax_id, RFC_PERSONA)
		self.assertEqual(self.enviar(rfc=RFC_PERSONA)["estado"], "En revisión")
		self.assertTrue(verificacion.rfc_valido(RFC_PERSONA) and verificacion.rfc_valido("XAXX010101000"))
		self.assertFalse(verificacion.rfc_valido("ABC") or verificacion.rfc_valido(None))

	def pagina_estado(self):
		return frappe.db.get_value("Pagina Transportista", self.t1, "estado")

	def test_verificar_y_rechazar_solo_staff(self):
		"""Spec 3.8 / 12.1: carriers cannot verify; staff needs the four items; Verificado stamps who / when and shows
		the badge on a Gratis plan; verification never publishes the page; rejection needs a reason the carrier sees."""
		self.plan("Gratis")
		frappe.get_doc({"doctype": "Pagina Transportista", "supplier": self.t1, "estado": "Borrador", "titulo_hero": "Borrador ZZ"}).insert(ignore_permissions=True)
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/landing").status_code, 302)  # nothing published yet
		self.assertRaises(frappe.PermissionError, self.verificar, usuario=DUENO)
		self.assertRaises(frappe.PermissionError, self.verificar, usuario="Guest")
		self.assertRaises(frappe.PermissionError, self.rechazar, "x", usuario=DUENO)
		for funcion in ("subir_documento_verificacion", "enviar_verificacion", "verificar", "rechazar_verificacion"):
			self.assertIn(getattr(api_landing, funcion), frappe.whitelisted)
			self.assertNotIn(getattr(api_landing, funcion), frappe.guest_methods)
		# a request never sent cannot be verified nor rejected (F1)
		self.assert400(self.verificar, texto="Solo se puede verificar una solicitud En revisión")
		self.assert400(self.rechazar, "x", texto="Solo se puede rechazar una solicitud En revisión")
		self.documentos()
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
		self.enviar(permiso="SICT-1")
		# missing items on a sent request: no verification, in Spanish, listing what is missing
		frappe.db.set_value("Supplier", self.t1, {"tax_id": None, "custom_permiso_sict_numero": None, "custom_constancia_fiscal": None, "custom_permiso_sict_documento": None})
		e = self.assert400(self.verificar, texto="No se puede verificar; falta")
		for falta in ("RFC", "Constancia", "Número de permiso", "Documento del permiso"):
			self.assertIn(falta, str(e))
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
		self.subir(pdf_bytes(), "custom_constancia_fiscal")
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		self.enviar(permiso="SICT-1")
		frappe.db.set_value("Supplier", self.t1, "custom_permiso_sict_numero", None)
		self.assert400(self.verificar, texto="Número de permiso")
		frappe.db.set_value("Supplier", self.t1, "custom_permiso_sict_numero", "SICT-1")
		r = self.verificar()
		sup = self.sup("custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en", "custom_verificacion_motivo")
		self.assertEqual((r["ok"], r["estado"], sup.custom_verificacion_estado, sup.custom_verificado_por, bool(sup.custom_verificado_en), sup.custom_verificacion_motivo), (True, "Verificado", "Verificado", OPS, True, None))
		self.assertTrue(r["verificado_en"])
		# verification is not publication: the page stays a draft and the public page does not exist
		self.assertEqual(self.pagina_estado(), "Borrador")
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/landing").status_code, 302)
		# once the page is published (its own review) the badge shows on the Gratis plan
		frappe.delete_doc("Pagina Transportista", self.t1, force=1, ignore_permissions=True)
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("lp-badge--ok", html)
		self.assertIn("Plan Gratis", html)
		# approving a page never verifies: a fresh carrier approved through aprobar stays Sin verificar
		frappe.db.set_value("Supplier", self.t1, {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None, "custom_verificado_en": None})
		self.como(DUENO, "guardar_borrador", SLUG, json.dumps({"titulo_hero": "Nuevo ZZ"}))
		self.como(DUENO, "enviar_revision", SLUG)
		self.como("Administrator", "aprobar", self.t1)
		self.assertEqual((self.pagina_estado(), self.sup("custom_verificacion_estado").custom_verificacion_estado), ("Publicada", "Sin verificar"))
		# rejection: on a request En revisión, reason required, state Rechazado, the carrier reads it in the portal
		self.assert400(self.rechazar, "Motivo ZZ", texto="Solo se puede rechazar una solicitud En revisión")
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "En revisión")
		self.assert400(self.rechazar, "   ", texto="Indica el motivo")
		r = self.rechazar("El permiso adjunto es estatal ZZ")
		sup = self.sup("custom_verificacion_estado", "custom_verificacion_motivo", "custom_verificado_por")
		self.assertEqual((r["estado"], r["motivo"], sup.custom_verificacion_estado, sup.custom_verificacion_motivo, sup.custom_verificado_por), ("Rechazado", "El permiso adjunto es estatal ZZ", "Rechazado", "El permiso adjunto es estatal ZZ", None))
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		self.assertIn("El permiso adjunto es estatal ZZ", html)
		self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# the carrier fixes and re-sends: the reason goes, En revisión again, staff verifies from there
		r = self.enviar(permiso="SICT-2")
		self.assertEqual((r["estado"], r["motivo"]), ("En revisión", ""))
		self.assertEqual(self.verificar()["estado"], "Verificado")

	def test_cambios_reinician_la_verificacion_y_guardas(self):
		"""Spec 3.8: changing tax_id, supplier_name, the permit number or a document resets the state to Sin verificar,
		whoever does it; a non-staff save cannot move the state fields; unrelated saves keep Verificado."""
		self.publicar()
		self.documentos()
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
		self.enviar(permiso="SICT-1")
		self.verificar()
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")

		def guardar(**cambios):
			doc = frappe.get_doc("Supplier", self.t1)
			doc.update(cambios)
			doc.save()
			frappe.local.message_log = []
			return self.sup("custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en")

		# an unrelated change keeps the verification
		sup = guardar(custom_color="#123456")
		self.assertEqual((sup.custom_verificacion_estado, sup.custom_verificado_por), ("Verificado", OPS))
		# reviewed data: each change resets, with who / when cleared
		for cambios in ({"tax_id": RFC_PERSONA}, {"custom_permiso_sict_numero": "SICT-2"}, {"supplier_name": frappe.db.get_value("Supplier", self.t1, "supplier_name") + " SA"}):
			frappe.db.set_value("Supplier", self.t1, {"custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS, "custom_verificado_en": frappe.utils.now_datetime()})
			sup = guardar(**cambios)
			self.assertEqual((sup.custom_verificacion_estado, sup.custom_verificado_por, sup.custom_verificado_en), ("Sin verificar", None, None), cambios)
		# a re-uploaded document resets too (portal path)
		frappe.db.set_value("Supplier", self.t1, {"custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS})
		self.subir(pdf_bytes((5, 5, 5)), "custom_permiso_sict_documento", nombre="permiso2.pdf")
		self.assertEqual(self.sup("custom_verificacion_estado", "custom_verificado_por"), {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None})
		# a Desk-side document change by staff resets as well
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "En revisión")
		sup = guardar(custom_constancia_fiscal=None)
		self.assertEqual(sup.custom_verificacion_estado, "Sin verificar")
		# server guard: a non-staff user cannot move the state fields even past the permission check
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "Sin verificar")

		def como_dueno(cambios):
			frappe.set_user(DUENO)
			try:
				doc = frappe.get_doc("Supplier", self.t1)
				doc.update(cambios)
				doc.save(ignore_permissions=True)
			finally:
				frappe.set_user("Administrator")
				frappe.local.message_log = []

		for cambios in ({"custom_verificacion_estado": "Verificado"}, {"custom_verificado_por": DUENO}, {"custom_verificado_en": frappe.utils.now_datetime()}):
			self.assertRaises(frappe.PermissionError, como_dueno, cambios)
			self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		como_dueno({"custom_descripcion_publica": "Texto ZZ"})  # a non-state change by the owner saves fine
		# staff moves the state in the Desk
		frappe.set_user(OPS)
		try:
			doc = frappe.get_doc("Supplier", self.t1)
			doc.custom_verificacion_estado = "Rechazado"
			doc.custom_verificacion_motivo = "Desde el Desk ZZ"
			doc.save(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Rechazado")

	def test_portal_y_desk(self):
		"""The portal section (spec 3.8 UI), the Desk script behind the reviewer role and the hooks."""
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		for esperado in ('id="verificacion"', "10. Verificación", 'id="vf-estado"', "Sin verificar", 'id="vf-rfc"', 'id="vf-permiso"', 'id="vf-tipo"',
		                 'data-vf-doc="custom_constancia_fiscal"', 'data-vf-doc="custom_permiso_sict_documento"', "Enviar a verificación",
		                 "privados", "Constancia de situación fiscal", "Documento del permiso SICT", "SICT (federal)", "subir_documento_verificacion", "enviar_verificacion"):
			self.assertIn(esperado, html, esperado)
		self.assertNotIn("/private/files/", html)
		self.assertIsNone(PALABRAS_PROHIBIDAS.search(html), PALABRAS_PROHIBIDAS.search(html))
		# the owner's RFC is pre-filled and locked once registered; the reason shows on Rechazado with the uploads' names
		self.documentos()
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-7"})
		self.enviar(permiso="SICT-7")
		self.rechazar("Falta la hoja 2 ZZ")
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		self.assertIn("Falta la hoja 2 ZZ", html)
		self.assertIn(f'value="{RFC_EMPRESA}" readonly', html)
		self.assertIn("Rechazado", html)
		self.assertIn("Cargado: ", html)
		self.assertNotIn("/private/files/", html)
		# another carrier never reaches the section
		self.usuario_portal(INTRUSO, self.t2)
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/operacion", INTRUSO).status_code, 403)
		# Desk: the script is wired for Supplier and acts only for the reviewer roles, through the three endpoints:
		# verify / reject on a request En revisión, revoke on a Supplier Verificado
		self.assertIn("public/js/supplier.js", frappe.get_hooks("doctype_js").get("Supplier", []))
		fuente = open(frappe.get_app_path("enfa_marketplace", "public", "js", "supplier.js"), encoding="utf-8").read()
		guarda = fuente.index('frappe.user.has_role(["Operaciones", "System Manager"])')
		revision = fuente.index('if (estado === "En revisión") {')
		verificado = fuente.index('} else if (estado === "Verificado") {')
		self.assertGreater(revision, guarda)
		self.assertGreater(verificado, revision)
		self.assertTrue(revision < fuente.index("enfa_marketplace.api.landing.verificar") < verificado)
		self.assertTrue(revision < fuente.index("enfa_marketplace.api.landing.rechazar_verificacion") < verificado)
		self.assertGreater(fuente.index("enfa_marketplace.api.landing.revocar_verificacion"), verificado)
		self.assertEqual(fuente.count("modificado: frm.doc.modified"), 3)  # F1: the opened version travels with every call
		self.assertIn("custom_verificacion_estado", fuente)
		self.assertIn("enfa_marketplace.verificacion.validar_supplier", frappe.get_hooks("doc_events").get("Supplier", {}).get("validate", []))
		self.assertIn("enfa_marketplace.verificacion.supplier_renombrado", frappe.get_hooks("doc_events").get("Supplier", {}).get("after_rename", []))
		for evento in ("on_update", "on_trash"):
			self.assertIn("enfa_marketplace.verificacion.archivo_verificacion_cambiado", frappe.get_hooks("doc_events").get("File", {}).get(evento, []))
		self.assertIn("enfa_marketplace.verificacion.validar_archivo", frappe.get_hooks("doc_events").get("File", {}).get("validate", []))
		self.assertIn("enfa_marketplace.verificacion.permiso_archivo", frappe.get_hooks("has_permission").get("File", []))

	def solicitud_lista(self, permiso="SICT-1"):
		"""Both documents, RFC and permit stored, request sent: a request En revisión."""
		self.documentos()
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": permiso})
		return self.enviar(permiso=permiso)

	def test_f1_solo_en_revision_y_version_abierta(self):
		"""Re-review F1 (instructions-26122601): the reviewers act only on a request En revisión and only on the
		version they opened (the Desk sends the Supplier's `modified`); a request changed or re-sent since is refused."""
		self.publicar()
		self.solicitud_lista()
		abierto = self.modificado()  # the reviewer opens the form here
		# the carrier swaps the permit document: the request resets, the stale click is refused
		self.subir(pdf_bytes((3, 3, 3)), "custom_permiso_sict_documento", nombre="otro.pdf")
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		self.assert400(self.verificar, modificado=abierto, texto="Solo se puede verificar una solicitud En revisión")
		self.assert400(self.rechazar, "x", modificado=abierto, texto="Solo se puede rechazar una solicitud En revisión")
		# re-sent with another permit number: the stale value fails, the current one approves
		self.enviar(permiso="SICT-2")
		self.assert400(self.verificar, modificado=abierto, texto="cambió después de abrirla")
		actual = self.modificado()
		self.assertNotEqual(actual, abierto)
		r = self.verificar(modificado=actual)
		self.assertEqual((r["estado"], self.sup("custom_permiso_sict_numero").custom_permiso_sict_numero), ("Verificado", "SICT-2"))
		# a verified or rejected request is not acted on again until the carrier re-sends it
		self.assert400(self.verificar, texto="Solo se puede verificar una solicitud En revisión")
		self.assert400(self.rechazar, "x", texto="Solo se puede rechazar una solicitud En revisión")
		# rechazar likewise: the stale value fails, the current one rejects
		self.enviar(permiso="SICT-3")
		abierto = self.modificado()
		self.enviar(permiso="SICT-4")
		self.assert400(self.rechazar, "Motivo ZZ", modificado=abierto, texto="cambió después de abrirla")
		self.assertEqual(self.rechazar("Motivo ZZ", modificado=self.modificado())["estado"], "Rechazado")
		# a second-level Desk value (no microseconds) still matches
		self.enviar(permiso="SICT-5")
		self.assertEqual(self.verificar(modificado=self.modificado()[:19])["estado"], "Verificado")

	def test_f2_mismo_pdf_para_los_dos_documentos(self):
		"""Re-review F2: the same PDF uploaded for both documents shares one URL and one disk file (Frappe's content
		hash); replacing one document deletes only that field's File row, the other keeps its document and the
		request can be sent."""
		self.publicar()
		mismo = pdf_bytes((44, 44, 44))
		r1 = self.subir(mismo, "custom_constancia_fiscal", nombre="uno.pdf")
		r2 = self.subir(mismo, "custom_permiso_sict_documento", nombre="dos.pdf")
		sup = self.sup("custom_constancia_fiscal", "custom_permiso_sict_documento")
		self.assertEqual(sup.custom_constancia_fiscal, sup.custom_permiso_sict_documento)  # one URL for both
		self.assertEqual(frappe.db.count("File", {"file_url": sup.custom_constancia_fiscal}), 2)
		self.assertTrue(r1["documentos"]["custom_constancia_fiscal"]["cargado"] and r2["documentos"]["custom_permiso_sict_documento"]["cargado"])
		# replacing the permit keeps the tax certificate: its row, its file on disk, its download
		self.subir(pdf_bytes((45, 45, 45)), "custom_permiso_sict_documento", nombre="permiso-nuevo.pdf")
		despues = self.sup("custom_constancia_fiscal", "custom_permiso_sict_documento")
		self.assertEqual(despues.custom_constancia_fiscal, sup.custom_constancia_fiscal)
		self.assertNotEqual(despues.custom_permiso_sict_documento, sup.custom_permiso_sict_documento)
		self.assertTrue(verificacion.documento_privado(despues.custom_constancia_fiscal))
		self.assertTrue(verificacion.documento_privado(despues.custom_permiso_sict_documento))
		constancia = frappe.get_doc("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_constancia_fiscal"})
		self.assertEqual(constancia.file_url, despues.custom_constancia_fiscal)
		self.assertTrue(constancia.exists_on_disk())
		self.assertEqual(self.descargar(constancia.file_url, "Administrator").status_code, 200)
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_permiso_sict_documento"}), 1)
		self.assertEqual(frappe.db.count("File", {"file_url": sup.custom_constancia_fiscal}), 1)  # only the permit's old row went
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA})
		self.assertEqual(self.enviar(permiso="SICT-9")["estado"], "En revisión")
		self.assertEqual(verificacion.faltantes(self.sup("tax_id", "custom_constancia_fiscal", "custom_permiso_sict_numero", "custom_permiso_sict_documento")), [])

	def test_f3_archivos_de_verificacion_protegidos(self):
		"""Re-review F3: once uploaded, the owner carrier cannot make a verification File public, repoint it or delete
		it (the badge would survive the change); the staff can, and any such change resets the state."""
		self.publicar()
		self.solicitud_lista()
		self.verificar()
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		constancia = frappe.get_doc("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_constancia_fiscal"})
		permiso = frappe.get_doc("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_permiso_sict_documento"})
		self.assertEqual(constancia.owner, DUENO)
		self.assertFalse(frappe.has_permission("File", "write", doc=constancia.name, user=DUENO))
		self.assertFalse(frappe.has_permission("File", "delete", doc=constancia.name, user=DUENO))
		self.assertTrue(frappe.has_permission("File", "read", doc=constancia.name, user=DUENO))
		# the hook itself: no objection for the reviewer roles or for reads, denial for the owner carrier's changes
		self.assertTrue(verificacion.permiso_archivo(constancia, "write", OPS) and verificacion.permiso_archivo(constancia, "delete", "Administrator"))
		self.assertTrue(verificacion.permiso_archivo(constancia, "read", DUENO))
		self.assertFalse(verificacion.permiso_archivo(constancia, "write", DUENO) or verificacion.permiso_archivo(constancia, "delete", DUENO) or verificacion.permiso_archivo(constancia, "create", DUENO))

		def como_dueno(accion):
			frappe.set_user(DUENO)
			try:
				return accion()
			except Exception as e:  # noqa: BLE001 - the class is the assertion
				return type(e)
			finally:
				frappe.set_user("Administrator")
				frappe.local.message_log = []

		def publicar_archivo():
			d = frappe.get_doc("File", constancia.name)
			d.is_private = 0
			d.save()

		def repuntar():
			d = frappe.get_doc("File", permiso.name)
			d.file_url = constancia.file_url
			d.save()

		def crear():
			return frappe.get_doc({"doctype": "File", "attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_constancia_fiscal", "file_name": "colado.pdf", "is_private": 1, "content": pdf_bytes((9, 9, 9))}).insert().name

		self.assertIs(como_dueno(publicar_archivo), frappe.PermissionError)
		self.assertIs(como_dueno(repuntar), frappe.PermissionError)
		self.assertIs(como_dueno(lambda: frappe.delete_doc("File", constancia.name)), frappe.PermissionError)
		self.assertIs(como_dueno(crear), frappe.PermissionError)
		sup = self.sup("custom_verificacion_estado", "custom_constancia_fiscal", "custom_permiso_sict_documento")
		self.assertEqual(sup.custom_verificacion_estado, "Verificado")
		for d in (constancia, permiso):
			d.reload()
			self.assertEqual((d.is_private, d.attached_to_name), (1, self.t1))
		self.assertEqual((constancia.file_url, permiso.file_url), (sup.custom_constancia_fiscal, sup.custom_permiso_sict_documento))
		# reading is untouched: guest 403, staff 200, the uploading carrier 200; the badge shows
		self.assertIs(self.descargar(constancia.file_url, "Guest"), Forbidden)
		self.assertEqual(self.descargar(constancia.file_url, OPS).status_code, 200)
		self.assertEqual(self.descargar(constancia.file_url, DUENO).status_code, 200)
		self.assertIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# the staff may change the row, and any change sends the verification back to Sin verificar
		d = frappe.get_doc("File", permiso.name)
		d.attached_to_field = "custom_logo"
		d.save()
		self.assertEqual(self.sup("custom_verificacion_estado", "custom_verificado_por"), {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None})
		self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		d.attached_to_field = "custom_permiso_sict_documento"
		d.save()
		frappe.db.set_value("Supplier", self.t1, {"custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS})
		frappe.delete_doc("File", constancia.name)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		self.assertFalse(verificacion.documento_privado(sup.custom_constancia_fiscal))

	def test_f4_renombrar_reinicia_la_verificacion(self):
		"""Re-review F4: renaming the Supplier changes the reviewed name without validate (ERPNext writes supplier_name
		with db_set); the after_rename hook sends the verification back to Sin verificar; the documents follow."""
		self.publicar()
		self.solicitud_lista()
		self.verificar()
		nuevo = self.t1 + " Renombrado ZZ"
		frappe.rename_doc("Supplier", self.t1, nuevo, force=True)
		sup = frappe.db.get_value("Supplier", nuevo, ["custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en", "custom_constancia_fiscal"], as_dict=True)
		self.assertEqual((sup.custom_verificacion_estado, sup.custom_verificado_por, sup.custom_verificado_en), ("Sin verificar", None, None))
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Supplier", "attached_to_name": nuevo, "attached_to_field": ["in", list(verificacion.CAMPOS_DOCUMENTO)]}), 2)
		self.assertTrue(verificacion.documento_privado(sup.custom_constancia_fiscal))
		# observation, not P4b's: a Supplier rename leaves its Pagina Transportista under the old name (P1 names the
		# page after the Supplier), so the public page is not found afterwards (302); reported for a follow-up
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/landing").status_code, 302)
		self.assertTrue(frappe.db.exists("Pagina Transportista", self.t1) and not frappe.db.exists("Pagina Transportista", nuevo))

	def test_notas_documentos_danados_y_verificado_desde_el_desk(self):
		"""Re-review notes: a damaged or password-protected PDF and a truncated image are a clear 400 (never a 500);
		a staff save that sets Verificado needs the four items and records who / when."""
		self.publicar()
		completo = pdf_bytes((60, 60, 60))
		self.assert400(self.subir, completo[: len(completo) // 2], nombre="roto.pdf", texto="dañado o incompleto")
		self.assert400(self.subir, b"%PDF-1.4\n%basura zz\n", nombre="falso.pdf", texto="dañado o incompleto")
		cifrado = PdfWriter()
		cifrado.add_blank_page(width=72, height=72)
		cifrado.encrypt("clave-zz")
		buf = io.BytesIO()
		cifrado.write(buf)
		self.assert400(self.subir, buf.getvalue(), nombre="cifrado.pdf", texto="protegido con contraseña")
		jpg = io.BytesIO()
		Image.new("RGB", (96, 96), (1, 2, 3)).save(jpg, format="JPEG", quality=90)
		self.assert400(self.subir, jpg.getvalue()[: len(jpg.getvalue()) * 6 // 10], nombre="roto.jpg", texto="dañado o incompleto")
		self.assertEqual(verificacion.documento_legible(completo, "pdf"), "ok")
		self.assertEqual(verificacion.documento_legible(buf.getvalue(), "pdf"), "cifrado")
		self.assertEqual(verificacion.documento_legible(png_bytes(), "png"), "ok")
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1}), 0)  # nothing stored
		# a staff save that sets Verificado: refused without the four items, stamps who / when with them
		def guardar_verificado():
			doc = frappe.get_doc("Supplier", self.t1)
			doc.custom_verificacion_estado = "Verificado"
			doc.save()
			frappe.local.message_log = []

		self.assert400(guardar_verificado, texto="No se puede verificar; falta")
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		self.solicitud_lista()
		guardar_verificado()
		sup = self.sup("custom_verificacion_estado", "custom_verificado_por", "custom_verificado_en", "custom_verificacion_motivo")
		self.assertEqual((sup.custom_verificacion_estado, sup.custom_verificado_por, bool(sup.custom_verificado_en), sup.custom_verificacion_motivo), ("Verificado", "Administrator", True, None))

	def test_f3_copia_del_mismo_archivo(self):
		"""Re-review 2, F3 bypass 1: a second File with the bytes of a verification document shares its URL and disk
		file (Frappe's content hash) and, when any row with that content changes is_private, Frappe moves the file and
		rewrites every such row directly in the database. The carrier can create no such copy (by bytes or by URL,
		private or public, attached or not) and cannot change, repoint or delete one that exists; a staff change of a
		copy's is_private resets every Supplier sharing the content; deleting a copy leaves the document alone."""
		self.publicar()
		mismo = pdf_bytes((44, 44, 44))  # the certificate's bytes, generated once (Pillow stamps the creation time into a PDF)
		self.subir(mismo, "custom_constancia_fiscal", nombre="constancia.pdf")
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
		self.enviar(permiso="SICT-1")
		self.verificar()
		constancia = self.archivo("custom_constancia_fiscal")
		self.assertEqual(constancia.content_hash, verificacion.get_content_hash(mismo))

		def copia(**campos):
			return lambda: frappe.get_doc({"doctype": "File", "file_name": "copia.pdf", "is_private": 1, **campos}).insert().name

		# the carrier's standard upload of the same bytes (private, public, attached to its page) or a row pointing at the URL: refused
		for intento in (
			copia(content=mismo),
			copia(content=mismo, is_private=0),
			copia(content=mismo, attached_to_doctype="Pagina Transportista", attached_to_name=self.t1),
			copia(file_url=constancia.file_url),
		):
			self.assertIs(self.intentar(intento), frappe.PermissionError)
		self.assertEqual(frappe.db.count("File", {"content_hash": constancia.content_hash}), 1)
		# a copy owned by the carrier that already exists (made before the protection): same URL and disk file by Frappe
		frappe.set_user(DUENO)
		try:
			copiado = frappe.get_doc({"doctype": "File", "file_name": "copia.pdf", "is_private": 1, "content": mismo}).insert(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual((copiado.file_url, copiado.owner, copiado.attached_to_doctype), (constancia.file_url, DUENO, None))
		self.assertFalse(verificacion.permiso_archivo(copiado, "write", DUENO) or verificacion.permiso_archivo(copiado, "delete", DUENO))
		self.assertTrue(verificacion.permiso_archivo(copiado, "read", DUENO) and verificacion.permiso_archivo(copiado, "write", OPS))
		publico = frappe.as_json(dict(frappe.get_doc("File", copiado.name).as_dict(), is_private=0))
		for intento in (
			lambda: frappe.client.set_value("File", copiado.name, "is_private", 0),
			lambda: frappe.client.save(publico),
			lambda: frappe.client.set_value("File", copiado.name, "file_url", "/private/files/otro-zz.pdf"),
			lambda: frappe.client.delete("File", copiado.name),
		):
			self.assertIs(self.intentar(intento), frappe.PermissionError)
		for d in (constancia, copiado):
			d.reload()
			self.assertEqual((d.is_private, d.file_url), (1, constancia.file_url))
		self.assertTrue(constancia.exists_on_disk())
		self.assertFalse(self.publico_en_disco(constancia.file_url))  # never moved: no public copy of the certificate
		self.assertIs(self.descargar(constancia.file_url, "Guest"), Forbidden)
		self.assertEqual(self.descargar(constancia.file_url, OPS).status_code, 200)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		self.assertIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# the staff deletes the copy: the disk file stays (Frappe keeps it while a row shares the content) but a File that
		# referenced the certificate went away, so the verification starts over (re-review 3); the carrier re-sends as is
		frappe.delete_doc("File", copiado.name)
		constancia.reload()
		self.assertTrue(constancia.exists_on_disk())
		self.assertEqual(self.descargar(constancia.file_url, OPS).status_code, 200)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		self.assertEqual(self.enviar(permiso="SICT-1")["estado"], "En revisión")
		self.assertEqual(self.verificar()["estado"], "Verificado")
		# a second carrier verified with the same bytes; the staff makes a copy public: Frappe rewrites every row with that
		# content (the two certificates included), so both Suppliers go back to Sin verificar and the badge goes
		frappe.get_doc({"doctype": "File", "attached_to_doctype": "Supplier", "attached_to_name": self.t2, "attached_to_field": "custom_constancia_fiscal", "file_name": "t2.pdf", "is_private": 1, "content": mismo}).insert(ignore_permissions=True)
		frappe.db.set_value("Supplier", self.t2, {"custom_constancia_fiscal": constancia.file_url, "custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS})
		copiado = frappe.get_doc({"doctype": "File", "file_name": "copia2.pdf", "is_private": 1, "content": mismo}).insert(ignore_permissions=True)
		self.assertEqual(copiado.file_url, constancia.file_url)
		copiado.is_private = 0
		copiado.save()
		for supplier in (self.t1, self.t2):
			self.assertEqual(frappe.db.get_value("Supplier", supplier, ["custom_verificacion_estado", "custom_verificado_por"], as_dict=True), {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None}, supplier)
		constancia.reload()
		self.assertEqual((constancia.is_private, constancia.file_url.startswith("/files/")), (0, True))  # Frappe's doing, hence the reset
		self.assertFalse(verificacion.documento_privado(self.sup("custom_constancia_fiscal").custom_constancia_fiscal))
		self.assertIn("Constancia", " ".join(verificacion.faltantes(self.sup("tax_id", "custom_constancia_fiscal", "custom_permiso_sict_numero", "custom_permiso_sict_documento"))))
		self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))

	def test_f3_mover_y_borrar_en_la_misma_peticion(self):
		"""Re-review 2, F3 bypass 2: the permission hook judges the File row as stored, not only the values sent: a
		request that moves a verification document out of its field (another field, another document, no document)
		and makes it public in the same call, or moves it first and deletes it next, is refused for the carrier; the
		staff keep their rights and the state behaviour is unchanged."""
		self.publicar()
		self.solicitud_lista()
		self.verificar()
		constancia = self.archivo("custom_constancia_fiscal")
		fuera = frappe.as_json(dict(frappe.get_doc("File", constancia.name).as_dict(), attached_to_field="custom_logo", is_private=0))
		for intento in (
			lambda: frappe.client.save(fuera),
			lambda: frappe.client.set_value("File", constancia.name, {"attached_to_field": "custom_logo", "is_private": 0}),
			lambda: frappe.client.set_value("File", constancia.name, {"attached_to_doctype": "Pagina Transportista", "attached_to_name": self.t1, "attached_to_field": "logo_url"}),
			lambda: frappe.client.set_value("File", constancia.name, {"attached_to_doctype": None, "attached_to_name": None, "attached_to_field": None}),
			lambda: frappe.client.set_value("File", constancia.name, "attached_to_field", "custom_logo"),  # move first...
			lambda: frappe.client.delete("File", constancia.name),  # ...then delete
		):
			self.assertIs(self.intentar(intento), frappe.PermissionError)
		# the hook's own verdict on a payload that hides the field: the stored row counts
		enviado = frappe.get_doc("File", constancia.name)
		enviado.attached_to_field = "custom_logo"
		enviado.is_private = 0
		self.assertFalse(verificacion.permiso_archivo(enviado, "write", DUENO) or verificacion.permiso_archivo(enviado, "delete", DUENO))
		self.assertTrue(verificacion.permiso_archivo(enviado, "write", OPS))
		constancia.reload()
		self.assertEqual((constancia.is_private, constancia.attached_to_field, constancia.attached_to_name), (1, "custom_constancia_fiscal", self.t1))
		self.assertTrue(constancia.exists_on_disk())
		self.assertFalse(self.publico_en_disco(constancia.file_url))
		self.assertIs(self.descargar(constancia.file_url, "Guest"), Forbidden)
		self.assertEqual(self.descargar(constancia.file_url, OPS).status_code, 200)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		self.assertIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# unchanged state behaviour: the staff may move it out in one call, and that resets
		d = frappe.get_doc("File", constancia.name)
		d.attached_to_field = "custom_logo"
		d.save()
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")

	def test_revocar_verificacion(self):
		"""Owner-approved revocation (instructions-26122602): Operaciones / System Manager only, reason required, only a
		Supplier Verificado and only the version the reviewer opened → Rechazado with the reason the carrier reads,
		who / when on the Supplier's timeline, Verificado por / en cleared, badge gone; the carrier re-sends as usual."""
		self.publicar()
		self.assertIn(api_landing.revocar_verificacion, frappe.whitelisted)
		self.assertNotIn(api_landing.revocar_verificacion, frappe.guest_methods)

		def revocar(motivo="Permiso vencido ZZ", usuario=OPS, modificado=None):
			return self.como(usuario, "revocar_verificacion", self.t1, motivo, modificado)

		# nothing verified yet: refused, whoever asks
		self.assertRaises(frappe.PermissionError, revocar, usuario=DUENO)
		self.assertRaises(frappe.PermissionError, revocar, usuario="Guest")
		self.assert400(revocar, texto="Solo se puede revocar un transportista Verificado (estado actual: Sin verificar)")
		self.solicitud_lista()
		self.assert400(revocar, texto="Solo se puede revocar un transportista Verificado (estado actual: En revisión)")
		self.verificar()
		self.assertRaises(frappe.PermissionError, revocar, usuario=DUENO)
		self.assert400(revocar, motivo="   ", texto="Indica el motivo de la revocación")
		# a stale Desk version is refused; the current one revokes
		abierto = self.modificado()
		frappe.db.set_value("Supplier", self.t1, "custom_descripcion_publica", "Cambio ZZ")  # moves `modified`
		self.assert400(revocar, modificado=abierto, texto="cambió después de abrirla")
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		r = revocar(modificado=self.modificado())
		sup = self.sup("custom_verificacion_estado", "custom_verificacion_motivo", "custom_verificado_por", "custom_verificado_en")
		self.assertEqual((r["ok"], r["estado"], r["motivo"]), (True, "Rechazado", "Permiso vencido ZZ"))
		self.assertEqual((sup.custom_verificacion_estado, sup.custom_verificacion_motivo, sup.custom_verificado_por, sup.custom_verificado_en), ("Rechazado", "Permiso vencido ZZ", None, None))
		# who / when: an Info comment by the reviewer on the Supplier's timeline
		comentarios = frappe.get_all("Comment", filters={"reference_doctype": "Supplier", "reference_name": self.t1, "comment_type": "Info"}, fields=["owner", "comment_email", "content", "creation"])
		self.assertEqual(len(comentarios), 1)
		self.assertEqual((comentarios[0].owner, comentarios[0].comment_email), (OPS, OPS))
		self.assertIn("Verificación revocada: Permiso vencido ZZ", comentarios[0].content)
		self.assertTrue(comentarios[0].creation)
		# the carrier sees the state and the reason; the badge is gone; it fixes and re-sends through the normal path
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		self.assertIn("Rechazado", html)
		self.assertIn("Permiso vencido ZZ", html)
		self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		self.assert400(revocar, texto="Solo se puede revocar un transportista Verificado (estado actual: Rechazado)")
		self.assertEqual(self.enviar(permiso="SICT-10")["estado"], "En revisión")
		self.assertEqual(self.verificar()["estado"], "Verificado")

	def test_supplier_nuevo_verificado_exige_los_cuatro_elementos(self):
		"""Re-review 2: a Supplier created as Verificado (API, Desk, import) goes through the same check as a save:
		staff only, the four items present, who / when stamped; a non-staff insert cannot set the state fields; the
		default insert starts Sin verificar; installs, patches and migrates are left alone."""
		grupo = frappe.db.get_value("Supplier", self.t1, "supplier_group")

		def nuevo(usuario="Administrator", ignore_permissions=False, **campos):
			frappe.set_user(usuario)
			try:
				doc = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"ZZ Nuevo {frappe.generate_hash(length=6)}", "supplier_group": grupo, **campos})
				doc.insert(ignore_permissions=ignore_permissions)
				return doc
			finally:
				frappe.set_user("Administrator")
				frappe.local.message_log = []

		# staff: Verificado without the items → refused, listing the four; nothing inserted
		e = self.assert400(nuevo, custom_verificacion_estado="Verificado", texto="No se puede verificar; falta")
		for falta in ("RFC", "Constancia", "Número de permiso", "Documento del permiso"):
			self.assertIn(falta, str(e))
		self.assert400(nuevo, usuario=OPS, ignore_permissions=True, custom_verificacion_estado="Verificado", tax_id=RFC_EMPRESA, texto="Constancia")
		# non-staff: the state fields are not theirs, even past the permission check
		for campos in ({"custom_verificacion_estado": "Verificado"}, {"custom_verificacion_estado": "En revisión"}, {"custom_verificado_por": DUENO}, {"custom_verificado_en": frappe.utils.now_datetime()}):
			with self.assertRaises(frappe.PermissionError, msg=str(campos)):
				nuevo(usuario=DUENO, ignore_permissions=True, **campos)
		self.assertEqual(frappe.db.count("Supplier", {"supplier_name": ["like", "ZZ Nuevo %"]}), 0)
		# the default: Sin verificar, by anyone
		doc = nuevo(usuario=DUENO, ignore_permissions=True)
		self.assertEqual((doc.custom_verificacion_estado, doc.custom_verificado_por), ("Sin verificar", None))
		# staff with the four items (t1's documents exist as private Files): Verificado stamped with who / when
		self.documentos()
		sup = self.sup("custom_constancia_fiscal", "custom_permiso_sict_documento")
		doc = nuevo(usuario=OPS, ignore_permissions=True, custom_verificacion_estado="Verificado", tax_id=RFC_PERSONA, custom_permiso_sict_numero="SICT-N1", custom_constancia_fiscal=sup.custom_constancia_fiscal, custom_permiso_sict_documento=sup.custom_permiso_sict_documento)
		self.assertEqual((doc.custom_verificacion_estado, doc.custom_verificado_por, bool(doc.custom_verificado_en)), ("Verificado", OPS, True))
		# En revisión on insert by the staff is allowed (a request taken over the counter)
		self.assertEqual(nuevo(custom_verificacion_estado="En revisión").custom_verificacion_estado, "En revisión")
		# installs, patches and migrates are left alone
		frappe.flags.in_install = True
		try:
			self.assertEqual(nuevo(custom_verificacion_estado="Verificado").custom_verificacion_estado, "Verificado")
		finally:
			frappe.flags.in_install = False

	def test_nota_pdf_con_restricciones_de_impresion(self):
		"""Re-review 2 note: a PDF that only restricts printing or editing (owner password, empty user password) opens
		without a password and is accepted; a PDF that needs a password to open is still refused with the clear 400."""
		self.publicar()

		def pdf_cifrado(**claves):
			escritor = PdfWriter()
			escritor.add_blank_page(width=72, height=72)
			escritor.encrypt(**claves)
			buf = io.BytesIO()
			escritor.write(buf)
			return buf.getvalue()

		restringido = pdf_cifrado(user_password="", owner_password="solo-impresion-zz")
		self.assertEqual(verificacion.documento_legible(restringido, "pdf"), "ok")
		r = self.subir(restringido, "custom_constancia_fiscal", nombre="restringido.pdf")
		self.assertTrue(r["ok"] and r["documentos"]["custom_constancia_fiscal"]["cargado"])
		self.assertTrue(verificacion.documento_privado(self.sup("custom_constancia_fiscal").custom_constancia_fiscal))
		for cifrado in (pdf_cifrado(user_password="clave-zz"), pdf_cifrado(user_password="clave-zz", owner_password="otra-zz", algorithm="AES-256")):
			self.assertEqual(verificacion.documento_legible(cifrado, "pdf"), "cifrado")
			self.assert400(self.subir, cifrado, nombre="cifrado.pdf", texto="protegido con contraseña")

	def test_f3_otra_ortografia_de_la_url(self):
		"""Re-review 3 (Comet routes 1 and 2): Frappe moves and deletes disk files by the LAST SEGMENT of any File URL,
		so an ordinary file of any user spelled /private/files//x.pdf, /private/files/./x.pdf, /files//x.pdf, with a
		trailing slash, an escape or a remote host reaches the certificate's disk file. A portal carrier changes no
		File row at all; a Desk user outside Operaciones cannot point a file at a certificate in any spelling; nobody
		saves a URL outside its normal form; the staff's normal-form repoint resets the verification, and the disk file
		that deletion then takes away counts as a missing document."""
		self.publicar()
		constancia = self.verificado_con(pdf_bytes((46, 46, 46)))
		nombre = constancia.file_url.rsplit("/", 1)[1]
		raras = (f"/private/files//{nombre}", f"/private/files/./{nombre}", f"/files//{nombre}", f"/private/files/{nombre}/", f"/private/files/x/../{nombre}", "/private/files/" + nombre.replace(".", "%2E", 1))
		normales = (f"https://ajeno.example/a/{nombre}", f"/private/files/{nombre}")  # the form check passes these; the disk name catches them
		espacios = (f"/private/files/ {nombre}", f"/private/files/{nombre} ", f"/private/files/{nombre}\t", f"/private/files/{nombre}\n")  # whitespace at a segment's ends: never normal
		for u in raras + espacios:
			self.assertFalse(verificacion.url_normal(u), repr(u))
		for u in normales:
			self.assertTrue(verificacion.url_normal(u), u)
		for u in raras + normales:
			self.assertIn(nombre, verificacion.nombres_disco(u), u)
		# a Desk user outside Operaciones with an ordinary private file of its own: free to change it, never towards a certificate
		propio = self.archivo_de(DESK, "propio-desk.txt", b"archivo del desk zz")
		url_propio = propio.file_url  # Frappe may suffix the name (a leftover of an earlier run on disk): compare with the stored URL
		self.assertTrue(verificacion.permiso_archivo(propio, "write", DESK) and verificacion.permiso_archivo(propio, "delete", DESK))
		for u in raras + normales + espacios:
			for valores in ({"file_url": u, "is_private": 0}, {"file_url": u}, {"thumbnail_url": u}):
				self.assertIs(self.intentar(lambda: frappe.client.set_value("File", propio.name, valores), DESK), frappe.PermissionError, (u, valores))
			self.assertIs(self.intentar(lambda: frappe.get_doc({"doctype": "File", "file_name": "colado.txt", "is_private": 1, "file_url": u}).insert(), DESK), frappe.PermissionError, u)
		propio.reload()
		self.assertEqual((propio.file_url, propio.is_private, propio.thumbnail_url or None), (url_propio, 1, None))
		# the portal carrier: no change, delete or share of any File row through the API, not even a harmless one of its own
		mio = self.archivo_de(DUENO, "propio-portal.txt", b"archivo del portal zz")
		self.assertFalse(verificacion.permiso_archivo(mio, "write", DUENO) or verificacion.permiso_archivo(mio, "delete", DUENO) or verificacion.permiso_archivo(mio, "share", DUENO))
		self.assertTrue(verificacion.permiso_archivo(mio, "read", DUENO) and verificacion.permiso_archivo(mio, "create", DUENO))
		self.assertIs(self.intentar(lambda: frappe.client.set_value("File", mio.name, "file_name", "otro.txt")), frappe.PermissionError)
		self.assertIs(self.intentar(lambda: frappe.client.set_value("File", mio.name, {"file_url": raras[0], "is_private": 0})), frappe.PermissionError)
		self.assertIs(self.intentar(lambda: frappe.client.delete("File", mio.name)), frappe.PermissionError)
		# the certificate is untouched: private on disk, no public copy, guest 403, staff 200, Verificado, badge
		constancia.reload()
		self.assertEqual((constancia.is_private, constancia.file_url.endswith("/" + nombre), constancia.exists_on_disk()), (1, True, True))
		self.assertFalse(self.publico_en_disco(constancia.file_url))
		self.assertIs(self.descargar(constancia.file_url, "Guest"), Forbidden)
		self.assertEqual(self.descargar(constancia.file_url, OPS).status_code, 200)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		self.assertIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# nobody saves a URL outside its normal form, the staff included: the hook's verdict for every spelling, and the
		# save itself for the spellings Frappe's own checks let through (file_url) or never look at (thumbnail_url)
		for u in raras + espacios:
			for campo in verificacion.CAMPOS_DISCO:
				d = frappe.get_doc("File", propio.name)
				d.set(campo, u)
				self.assert400(verificacion.validar_archivo, d, texto="forma normal")
			self.assert400(frappe.client.set_value, "File", propio.name, "thumbnail_url", u, texto="forma normal")
		for u in raras[:2]:
			self.assert400(frappe.client.set_value, "File", propio.name, "file_url", u, texto="forma normal")
		frappe.local.message_log = []
		propio.reload()
		self.assertEqual((propio.file_url, propio.thumbnail_url or None), (url_propio, None))
		# the staff points its own file at the certificate in normal form: allowed, and the verification starts over
		d = frappe.get_doc("File", propio.name)
		d.file_url = constancia.file_url
		d.save()
		self.assertEqual(self.sup("custom_verificacion_estado", "custom_verificado_por"), {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None})
		self.assertNotIn("lp-badge--ok", self.html(f"/transportista/{SLUG}/landing"))
		# deleting that file takes the certificate's disk file with it (Frappe deletes by the last segment): a missing document
		frappe.delete_doc("File", propio.name)
		constancia.reload()
		self.assertFalse(constancia.exists_on_disk())
		self.assertFalse(verificacion.documento_privado(constancia.file_url))
		self.assertIn("Constancia", " ".join(verificacion.faltantes(self.sup("tax_id", "custom_constancia_fiscal", "custom_permiso_sict_numero", "custom_permiso_sict_documento"))))
		self.assertFalse(verificacion.resumen(self.t1)["documentos"]["custom_constancia_fiscal"]["cargado"])
		self.assert400(self.enviar, permiso="SICT-2", texto="Sube el documento: Constancia")

	def test_f3_thumbnail_url(self):
		"""Re-review 3 (Comet route 3): Frappe deletes a File's thumbnail by the last segment of thumbnail_url whatever
		the row's own file, so a thumbnail_url naming a certificate deletes it when the row goes. A portal carrier or a
		Desk user outside Operaciones cannot set it (any spelling); the staff can, in normal form only, and that resets
		the verification; the deletion then leaves a missing document the carrier re-uploads."""
		self.publicar()
		constancia = self.verificado_con(pdf_bytes((47, 47, 47)))
		nombre = constancia.file_url.rsplit("/", 1)[1]
		propio = self.archivo_de(DESK, "miniatura-desk.txt", b"archivo del desk zz")
		mio = self.archivo_de(DUENO, "miniatura-portal.txt", b"archivo del portal zz")
		for u in (constancia.file_url, f"/private/files//{nombre}", f"/files/{nombre}", f"https://ajeno.example/{nombre}", f"/private/files/{nombre}/"):
			self.assertIs(self.intentar(lambda: frappe.client.set_value("File", propio.name, "thumbnail_url", u), DESK), frappe.PermissionError, u)
			self.assertIs(self.intentar(lambda: frappe.client.set_value("File", mio.name, "thumbnail_url", u)), frappe.PermissionError, u)
			d = frappe.get_doc("File", propio.name)
			d.thumbnail_url = u
			self.assertFalse(verificacion.permiso_archivo(d, "write", DESK), u)
		for d in (propio, mio):
			d.reload()
			self.assertIsNone(d.thumbnail_url or None)
		constancia.reload()
		self.assertTrue(constancia.exists_on_disk())
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Verificado")
		# the staff may set it, in normal form only, and that resets the verification
		self.assert400(frappe.client.set_value, "File", propio.name, "thumbnail_url", f"/private/files//{nombre}", texto="forma normal")
		frappe.client.set_value("File", propio.name, "thumbnail_url", constancia.file_url)
		self.assertEqual(self.sup("custom_verificacion_estado", "custom_verificado_por"), {"custom_verificacion_estado": "Sin verificar", "custom_verificado_por": None})
		constancia.reload()
		self.assertTrue(constancia.exists_on_disk())
		# deleting that file deletes the certificate's disk file (Frappe: the thumbnail by its last segment) → a missing document, re-uploaded by the carrier
		frappe.delete_doc("File", propio.name)
		constancia.reload()
		self.assertFalse(constancia.exists_on_disk())
		self.assertFalse(verificacion.resumen(self.t1)["documentos"]["custom_constancia_fiscal"]["cargado"])
		self.assert400(self.enviar, permiso="SICT-2", texto="Sube el documento: Constancia")
		self.subir(pdf_bytes((48, 48, 48)), "custom_constancia_fiscal", nombre="constancia2.pdf")
		self.assertEqual(self.enviar(permiso="SICT-2")["estado"], "En revisión")
		self.assertEqual(self.verificar()["estado"], "Verificado")

	def test_f3_segundo_transportista(self):
		"""Re-review 3: two carriers verified with the same bytes share one disk file. The second carrier changes no
		File row (a portal user); the staff deleting one carrier's row resets both (the disk file stays, the other row
		still references it); the staff flipping a copy public resets both (Frappe rewrites every row with that content)."""
		self.publicar()
		mismo = pdf_bytes((49, 49, 49))
		constancia = self.verificado_con(mismo)
		nombre = constancia.file_url.rsplit("/", 1)[1]
		self.usuario_portal(INTRUSO, self.t2)
		copia_t2 = self.archivo_de(INTRUSO, "t2.pdf", mismo, attached_to_doctype="Supplier", attached_to_name=self.t2, attached_to_field="custom_constancia_fiscal")
		self.assertEqual((copia_t2.file_url, copia_t2.owner), (constancia.file_url, INTRUSO))
		frappe.db.set_value("Supplier", self.t2, {"custom_constancia_fiscal": constancia.file_url, "custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS})
		# carrier 2: owner of its row, yet no change, repoint, thumbnail or delete through the API
		for intento in (
			lambda: frappe.client.set_value("File", copia_t2.name, "is_private", 0),
			lambda: frappe.client.set_value("File", copia_t2.name, "file_url", f"/private/files//{nombre}"),
			lambda: frappe.client.set_value("File", copia_t2.name, "thumbnail_url", constancia.file_url),
			lambda: frappe.client.set_value("File", copia_t2.name, "attached_to_field", "custom_logo"),
			lambda: frappe.client.delete("File", copia_t2.name),
		):
			self.assertIs(self.intentar(intento, INTRUSO), frappe.PermissionError)
		self.assertEqual(self.estados(), ("Verificado", "Verificado"))
		self.assertIs(self.descargar(constancia.file_url, "Guest"), Forbidden)
		self.assertEqual(self.descargar(constancia.file_url, INTRUSO).status_code, 200)  # its own upload: Frappe's read rule
		# the staff deletes carrier 2's row: the disk file stays (carrier 1 references it), both verifications start over
		frappe.delete_doc("File", copia_t2.name)
		constancia.reload()
		self.assertTrue(constancia.exists_on_disk())
		self.assertEqual(self.estados(), ("Sin verificar", "Sin verificar"))
		self.assertTrue(verificacion.documento_privado(constancia.file_url))  # carrier 1 still has its document: re-send without re-upload
		self.assertEqual(self.enviar(permiso="SICT-3")["estado"], "En revisión")
		self.assertEqual(self.verificar()["estado"], "Verificado")
		# the staff makes a fresh copy of the bytes public: Frappe rewrites every row with that content → both reset again
		frappe.db.set_value("Supplier", self.t2, {"custom_verificacion_estado": "Verificado", "custom_verificado_por": OPS})
		frappe.get_doc({"doctype": "File", "attached_to_doctype": "Supplier", "attached_to_name": self.t2, "attached_to_field": "custom_constancia_fiscal", "file_name": "t2b.pdf", "is_private": 1, "content": mismo}).insert(ignore_permissions=True)
		copia = frappe.get_doc({"doctype": "File", "file_name": "copia-staff.pdf", "is_private": 1, "content": mismo}).insert(ignore_permissions=True)
		self.assertEqual(copia.file_url, constancia.file_url)
		copia.is_private = 0
		copia.save()
		self.assertEqual(self.estados(), ("Sin verificar", "Sin verificar"))
		self.assertFalse(verificacion.documento_privado(self.sup("custom_constancia_fiscal").custom_constancia_fiscal))

	def test_portal_sigue_subiendo_y_borrando(self):
		"""Re-review 3: the portal's own endpoints keep working for the carrier (they run with ignore_permissions): page
		images upload and are removed, verification documents upload and replace each other, the request goes out;
		the same rows are out of the carrier's reach through the standard File API."""
		self.publicar()
		set_request(method="POST", path="/api/method/enfa_marketplace.api.landing.subir_imagen", data={"file": (io.BytesIO(png_bytes((7, 7, 7))), "foto.png")})
		try:
			r = self.como(DUENO, "subir_imagen", SLUG, "logo")
		finally:
			del frappe.local.request
		self.assertTrue(r["ok"] and r["file_url"].startswith("/files/"))
		fila = frappe.get_doc("File", {"file_url": r["file_url"]})
		self.assertEqual((fila.owner, fila.attached_to_doctype, fila.attached_to_name, fila.is_private), (DUENO, "Pagina Transportista", self.t1, 0))
		self.assertTrue(verificacion.permiso_archivo(fila, "create", DUENO))  # creation stays open to the carrier (nothing of a certificate in it)
		self.assertIs(self.intentar(lambda: frappe.client.set_value("File", fila.name, "file_name", "otra.png")), frappe.PermissionError)
		self.assertIs(self.intentar(lambda: frappe.client.delete("File", fila.name)), frappe.PermissionError)
		self.como(DUENO, "guardar_borrador", SLUG, json.dumps({"logo": r["file_url"]}))
		self.assertTrue(self.como(DUENO, "eliminar_imagen", SLUG, r["file_url"], "logo"))
		self.assertFalse(frappe.db.exists("File", fila.name))
		# verification documents: upload, replace (the previous row goes), the request
		r3 = self.subir(pdf_bytes((50, 50, 50)), "custom_constancia_fiscal", nombre="uno.pdf")
		primero = self.archivo("custom_constancia_fiscal")
		self.assertEqual((r3["ok"], primero.owner), (True, DUENO))
		self.assertIs(self.intentar(lambda: frappe.client.set_value("File", primero.name, "is_private", 0)), frappe.PermissionError)
		self.assertTrue(self.subir(pdf_bytes((51, 51, 51)), "custom_constancia_fiscal", nombre="dos.pdf")["ok"])
		self.assertFalse(frappe.db.exists("File", primero.name))
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Supplier", "attached_to_name": self.t1, "attached_to_field": "custom_constancia_fiscal"}), 1)
		self.subir(png_bytes(), "custom_permiso_sict_documento", nombre="permiso.png")
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA})
		self.assertEqual(self.enviar(permiso="SICT-1")["estado"], "En revisión")
		self.assertEqual(self.verificar()["estado"], "Verificado")

	def test_nombres_con_espacios_siguen_funcionando(self):
		"""Re-review 4 (instructions-26122604): ordinary file names with spaces keep working everywhere — upload, edit
		and delete by the staff, attaching to a Supplier, making an existing file public, a REST insert, the carrier's
		own upload, an older row — while the normal-form rule still refuses control characters and whitespace at a
		segment's ends."""
		self.publicar()
		for u in ("/private/files/Factura enero 2026.pdf", "/files/Orden de compra (1).pdf", "/private/files/v1.2 final.pdf", "/files/sub carpeta/Contrato firmado.pdf"):
			self.assertTrue(verificacion.url_normal(u), u)
		for u in ("/private/files/ Factura.pdf", "/private/files/Factura.pdf ", "/private/files/Factura.pdf\n", "/private/files/Fac\ttura.pdf", "/private/files/Factura.pdf\x7f", "/private/files/Factura.pdf ", "/private/files/ Factura.pdf", "/private/files/ /Factura.pdf"):
			self.assertFalse(verificacion.url_normal(u), repr(u))
		# the names carry a per-run mark: the DB rolls back after a test but the disk files stay, and Frappe refuses to
		# move a file onto an existing public one
		sello = frappe.generate_hash(length=5)
		# the staff uploads, edits and deletes a file with spaces in its name
		factura = frappe.get_doc({"doctype": "File", "file_name": f"Factura enero 2026 {sello}.pdf", "is_private": 1, "content": pdf_bytes((52, 52, 52))}).insert()
		self.assertIn(" ", factura.file_url)
		self.assertTrue(factura.exists_on_disk())
		frappe.client.set_value("File", factura.name, "file_name", f"Factura enero 2026 {sello} v2.pdf")
		self.assertEqual(frappe.db.get_value("File", factura.name, "file_name"), f"Factura enero 2026 {sello} v2.pdf")
		frappe.client.delete("File", factura.name)
		self.assertFalse(frappe.db.exists("File", factura.name))
		# Operaciones attaches a contract (a plain attachment, not a verification field) to the Supplier
		frappe.set_user(OPS)
		try:
			contrato = frappe.get_doc({"doctype": "File", "attached_to_doctype": "Supplier", "attached_to_name": self.t1, "file_name": f"Contrato firmado {sello}.pdf", "is_private": 1, "content": pdf_bytes((53, 53, 53))}).insert()
		finally:
			frappe.set_user("Administrator")
		self.assertIn(" ", contrato.file_url)
		self.assertEqual(self.sup("custom_verificacion_estado").custom_verificacion_estado, "Sin verificar")
		# an existing file with spaces is made public (Frappe moves it on disk)
		orden = frappe.get_doc({"doctype": "File", "file_name": f"Orden de compra ({sello}).pdf", "is_private": 1, "content": pdf_bytes((54, 54, 54))}).insert()
		frappe.client.set_value("File", orden.name, "is_private", 0)
		orden.reload()
		self.assertTrue(orden.file_url.startswith("/files/") and " " in orden.file_url and orden.exists_on_disk(), orden.file_url)
		# a File with a space through the REST client
		creado = frappe.client.insert({"doctype": "File", "file_name": f"v1.2 final {sello}.txt", "is_private": 1, "content": "texto zz"})
		self.assertIn(" ", creado["file_url"])
		# the carrier's own upload with a space (creation stays open to it)
		frappe.set_user(DUENO)
		try:
			mio = frappe.get_doc({"doctype": "File", "file_name": f"Mi factura enero {sello}.pdf", "is_private": 1, "content": pdf_bytes((55, 55, 55))}).insert()
		finally:
			frappe.set_user("Administrator")
		self.assertIn(" ", mio.file_url)
		# an older row with a space (made past the checks): the staff edits and publishes it
		viejo = self.archivo_de("Administrator", f"Reporte anual 2025 {sello}.pdf", pdf_bytes((56, 56, 56)))
		frappe.client.set_value("File", viejo.name, {"file_name": f"Reporte anual 2025 {sello} (final).pdf"})
		frappe.client.set_value("File", viejo.name, "is_private", 0)
		viejo.reload()
		self.assertTrue(viejo.file_url.startswith("/files/") and " " in viejo.file_url, viejo.file_url)
		frappe.local.message_log = []
