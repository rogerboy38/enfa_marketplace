# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P4b (spec 3.8, 3.5 with D6 / D9 / D10, 11, 12.1; instructions-26122522): carrier verification. The badge
reads only Supplier.custom_verificacion_estado, on any plan; the carrier uploads two PRIVATE documents and sends RFC
and SICT permit number; Operaciones verifies or rejects; the documents are never public; reviewed-data changes reset
the state; verification and page approval are independent.

Every test rolls back to the BaseV5 savepoint. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

import io
import json
import re

import frappe
from frappe.utils import set_request
from PIL import Image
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
		if not frappe.db.exists("User", OPS):
			frappe.get_doc(
				{"doctype": "User", "email": OPS, "first_name": "ZZ Ops", "send_welcome_email": 0, "roles": [{"role": "Operaciones"}]}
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

	def verificar(self, usuario=OPS, supplier=None):
		return self.como(usuario, "verificar", supplier or self.t1)

	def rechazar(self, motivo, usuario=OPS):
		return self.como(usuario, "rechazar_verificacion", self.t1, motivo)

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
		# missing items: no verification, in Spanish, listing what is missing
		e = self.assert400(self.verificar, texto="No se puede verificar; falta")
		for falta in ("RFC", "Constancia", "Número de permiso", "Documento del permiso"):
			self.assertIn(falta, str(e))
		self.documentos()
		self.assert400(self.verificar, texto="RFC")
		frappe.db.set_value("Supplier", self.t1, {"tax_id": RFC_EMPRESA, "custom_permiso_sict_numero": "SICT-1"})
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
		# rejection: reason required, state Rechazado, the carrier reads it in the portal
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
		# Desk: the script is wired for Supplier and acts only for the reviewer roles, through the two endpoints
		self.assertIn("public/js/supplier.js", frappe.get_hooks("doctype_js").get("Supplier", []))
		fuente = open(frappe.get_app_path("enfa_marketplace", "public", "js", "supplier.js"), encoding="utf-8").read()
		guarda = fuente.index('frappe.user.has_role(["Operaciones", "System Manager"])')
		self.assertGreater(fuente.index("enfa_marketplace.api.landing.verificar"), guarda)
		self.assertGreater(fuente.index("enfa_marketplace.api.landing.rechazar_verificacion"), guarda)
		self.assertIn("custom_verificacion_estado", fuente)
		self.assertIn("enfa_marketplace.verificacion.validar_supplier", frappe.get_hooks("doc_events").get("Supplier", {}).get("validate", []))
