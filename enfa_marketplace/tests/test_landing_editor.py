# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P4 (spec 3.4, 3.6, 8, 11, 12.1 subset; instructions-26122513): the portal editor "Mi página", the write
endpoints of api.landing (guardar_borrador, subir_imagen, enviar_revision) and the review endpoints (aprobar,
rechazar), the snapshot with consent (N2), the plan limits with the downgrade rule (OD-2), the cint years check (N7),
the state guards (N3), the Supplier sync-back and the cache clear on approval.

Every test rolls back to the BaseV5 savepoint. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

import base64
import io
import json
from unittest.mock import patch

import frappe
from frappe.utils import set_request

from enfa_marketplace.api import landing as api_landing
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista import pagina_transportista as controlador
from enfa_marketplace.tests.test_landing import DUENO, BaseLanding, snapshot
from enfa_marketplace.tests.test_public_api import SLUG

INTRUSO = "zz-landing-otro-transportista@example.com"
PNG_1X1 = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


class BaseEditor(BaseLanding):
	def setUp(self):
		super().setUp()
		api_landing.limpiar_cache_todo()
		self.dueno()

	def como(self, usuario, funcion, *args, **kwargs):
		"""Call an api.landing function the way the request handler would, as `usuario`."""
		frappe.set_user(usuario)
		try:
			return getattr(api_landing, funcion)(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def borrador(self, usuario=DUENO, **datos):
		return self.como(usuario, "guardar_borrador", SLUG, json.dumps(datos))

	def pagina_doc(self):
		return frappe.get_doc("Pagina Transportista", self.t1)

	def subir(self, contenido, nombre="foto.png", campo="galeria", usuario=DUENO):
		set_request(method="POST", path="/api/method/enfa_marketplace.api.landing.subir_imagen", data={"file": (io.BytesIO(contenido), nombre)})
		try:
			return self.como(usuario, "subir_imagen", SLUG, campo)
		finally:
			del frappe.local.request


class TestEditorBorrador(BaseEditor):
	def test_borrador_no_cambia_lo_publico_hasta_aprobar(self):
		self.publicar()  # snapshot "PUBLICADO ZZ", version 3, draft "BORRADOR ZZ"
		r = self.borrador(titulo_hero="NUEVO TITULO ZZ", quienes_somos="Nuevo texto ZZ.", anos_experiencia="12")
		self.assertEqual((r["ok"], r["estado"], r["estado_anterior"], r["version_publicada"]), (True, "Borrador", "Publicada", 3))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("PUBLICADO ZZ", html)
		self.assertNotIn("NUEVO TITULO ZZ", html)
		doc = self.pagina_doc()
		self.assertEqual((doc.estado, doc.anos_experiencia, json.loads(doc.contenido_publicado)["titulo_hero"]), ("Borrador", 12, "PUBLICADO ZZ"))
		# the owner's preview shows the draft, with noindex
		html = self.html(f"/transportista/{SLUG}/landing?vista_previa=1", usuario=DUENO)
		self.assertIn("NUEVO TITULO ZZ", html)
		self.assertIn('content="noindex, nofollow"', html)
		# approval publishes it: version 4, stamps, cache dropped, public page updated
		r = self.como("Administrator", "aprobar", self.t1)
		self.assertEqual((r["estado"], r["version_publicada"]), ("Publicada", 4))
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		doc = self.pagina_doc()
		self.assertEqual((doc.publicado_por, bool(doc.publicado_en), doc.motivo_rechazo), ("Administrator", True, None))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("NUEVO TITULO ZZ", html)
		self.assertIn('data-version="4"', html)

	def test_enviar_revision_y_rechazo_conservan_el_snapshot(self):
		self.publicar()
		self.borrador(titulo_hero="PENDIENTE ZZ")
		r = self.como(DUENO, "enviar_revision", SLUG)
		self.assertEqual((r["estado"], bool(r["enviado_en"])), ("En revisión", True))
		self.assertRaises(frappe.ValidationError, self.como, DUENO, "enviar_revision", SLUG)  # already in review
		# a carrier cannot approve or reject
		self.assertRaises(frappe.PermissionError, self.como, DUENO, "aprobar", self.t1)
		self.assertRaises(frappe.PermissionError, self.como, DUENO, "rechazar", self.t1, "x")
		# staff rejects: reason required, state Rechazada, public snapshot untouched, timeline notes written
		self.assertRaises(frappe.ValidationError, self.como, "Administrator", "rechazar", self.t1, "  ")
		r = self.como("Administrator", "rechazar", self.t1, "Faltan fotos reales ZZ")
		doc = self.pagina_doc()
		self.assertEqual((r["estado"], doc.estado, doc.motivo_rechazo, doc.version_publicada), ("Rechazada", "Rechazada", "Faltan fotos reales ZZ", 3))
		self.assertIn("PUBLICADO ZZ", self.html(f"/transportista/{SLUG}/landing"))
		notas = frappe.get_all("Comment", filters={"reference_doctype": "Pagina Transportista", "reference_name": self.t1, "comment_type": "Info"}, pluck="content")
		self.assertTrue(any("Enviada a revisión" in n and "Borrador → En revisión" in n for n in notas), notas)
		self.assertTrue(any("Rechazada: Faltan fotos reales ZZ" in n and "En revisión → Rechazada" in n for n in notas), notas)
		# editing a rejected page makes it a draft again; sending it again works; a published page cannot be sent
		r = self.borrador(titulo_hero="CORREGIDO ZZ")
		self.assertEqual((r["estado"], r["estado_anterior"], r["motivo_rechazo"]), ("Borrador", "Rechazada", "Faltan fotos reales ZZ"))
		self.assertEqual(self.como(DUENO, "enviar_revision", SLUG)["estado"], "En revisión")
		self.como("Administrator", "aprobar", self.t1)
		self.assertRaises(frappe.ValidationError, self.como, DUENO, "enviar_revision", SLUG)
		self.assertEqual(self.pagina_doc().motivo_rechazo, None)

	def test_aprobar_sincroniza_supplier(self):
		self.plan("Pro")
		self.publicar()
		texto = "Texto público ZZ. " * 30  # 540 chars
		self.borrador(color_primario="#123456", logo="/files/logo-zz.png", quienes_somos=texto)
		self.como("Administrator", "aprobar", self.t1)
		sup = frappe.db.get_value("Supplier", self.t1, ["custom_color", "custom_logo", "custom_descripcion_publica"], as_dict=True)
		self.assertEqual((sup.custom_color, sup.custom_logo), ("#123456", "/files/logo-zz.png"))
		self.assertEqual(sup.custom_descripcion_publica, texto.strip()[:300])
		self.assertEqual(len(sup.custom_descripcion_publica), 300)
		# a page without logo keeps the Supplier's own logo
		self.borrador(logo="")
		self.como("Administrator", "aprobar", self.t1)
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, "custom_logo"), "/files/logo-zz.png")

	def test_consentimiento_en_el_snapshot(self):
		self.plan("Pro")
		self.publicar()
		self.borrador(
			clientes=[{"nombre": "Cliente Si ZZ", "logo": "", "consentimiento": 1}, {"nombre": "Cliente No ZZ", "logo": "", "consentimiento": 0}],
			testimonios=[{"autor": "Autor Si ZZ", "empresa": "", "texto": "Excelente servicio ZZ", "consentimiento": "1"},
			             {"autor": "Autor No ZZ", "empresa": "", "texto": "Sin permiso ZZ", "consentimiento": 0}],
		)
		self.como("Administrator", "aprobar", self.t1)
		snap = json.loads(self.pagina_doc().contenido_publicado)
		self.assertEqual(snap["clientes"], [{"nombre": "Cliente Si ZZ", "logo": "", "consentimiento": 1}])
		self.assertEqual([t["autor"] for t in snap["testimonios"]], ["Autor Si ZZ"])
		self.assertTrue(all(t["consentimiento"] == 1 for t in snap["testimonios"]))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("Cliente Si ZZ", html)
		self.assertIn("Excelente servicio ZZ", html)
		self.assertNotIn("Cliente No ZZ", html)
		self.assertNotIn("Sin permiso ZZ", html)
		# the rows without consent stay in the draft (the carrier may ask for consent later)
		self.assertEqual(len(self.pagina_doc().clientes), 2)

	def test_limites_del_plan_y_downgrade(self):
		self.plan("Gratis")
		self.publicar()
		fotos = [{"imagen": f"/files/zz-{i}.jpg", "descripcion": f"Foto {i}"} for i in range(4)]
		with self.assertRaises(frappe.ValidationError) as cm:
			self.borrador(galeria=fotos)
		self.assertIn("plan Gratis permite como máximo 3", str(cm.exception))
		self.borrador(galeria=fotos[:3])
		self.assertEqual(len(self.pagina_doc().galeria), 3)
		# FAQ is not in Gratis
		self.assertRaises(frappe.ValidationError, self.borrador, preguntas=[{"pregunta": "¿ZZ?", "respuesta": "Sí."}])
		# OD-2: a Pro carrier with 6 photos downgraded to Gratis keeps them and can keep saving, new rows are refused
		self.plan("Pro")
		seis = [{"imagen": f"/files/zz-{i}.jpg", "descripcion": f"Foto {i}"} for i in range(6)]
		self.borrador(galeria=seis)
		self.plan("Gratis")
		filas = [{"name": r.name, "imagen": r.imagen, "descripcion": r.descripcion + " editada"} for r in self.pagina_doc().galeria]
		r = self.borrador(galeria=filas, titulo_hero="Sigo editando ZZ")
		self.assertEqual(r["ok"], True)
		self.assertEqual([f.descripcion for f in self.pagina_doc().galeria], [f"Foto {i} editada" for i in range(6)])
		with self.assertRaises(frappe.ValidationError) as cm:
			self.borrador(galeria=filas + [{"imagen": "/files/zz-7.jpg", "descripcion": "nueva"}])
		self.assertIn("las filas que ya tenías se conservan", str(cm.exception))
		# approval keeps the six rows in the snapshot; the public page renders the plan's three (render-time cap)
		self.como("Administrator", "aprobar", self.t1)
		self.assertEqual(len(json.loads(self.pagina_doc().contenido_publicado)["galeria"]), 6)
		self.assertEqual(self.html(f"/transportista/{SLUG}/landing").count("lp-galeria__item"), 3)

	def test_permisos_de_los_endpoints(self):
		self.publicar()
		self.usuario_portal(INTRUSO, self.t2)
		for funcion, args in (("guardar_borrador", (SLUG, "{}")), ("enviar_revision", (SLUG,))):
			self.assertRaises(frappe.PermissionError, self.como, INTRUSO, funcion, *args)
			self.assertRaises(frappe.PermissionError, self.como, "Guest", funcion, *args)
		self.assertRaises(frappe.PermissionError, self.subir, PNG_1X1, usuario=INTRUSO)  # refused before any file is read
		self.assertRaises(frappe.PermissionError, self.como, "Guest", "aprobar", self.t1)
		for funcion in ("guardar_borrador", "subir_imagen", "enviar_revision", "aprobar", "rechazar"):
			self.assertIn(getattr(api_landing, funcion), frappe.whitelisted)
			self.assertNotIn(getattr(api_landing, funcion), frappe.guest_methods)

	def test_n7_anos_como_texto(self):
		self.publicar()
		self.borrador(anos_experiencia="5")
		self.assertEqual(self.pagina_doc().anos_experiencia, 5)
		self.assertRaises(frappe.ValidationError, self.borrador, anos_experiencia="120")
		self.assertRaises(frappe.ValidationError, self.borrador, anos_experiencia=-1)
		doc = self.pagina_doc()
		doc.anos_experiencia = "7"
		doc.save(ignore_permissions=True)  # the Desk may post text too: no TypeError, stored as an integer
		self.assertEqual(self.pagina_doc().anos_experiencia, 7)

	def test_n2_n3_guardas_de_estado_e_imagenes(self):
		self.publicar()
		# N3: estado and publication fields are not draft keys
		for clave in ("estado", "contenido_publicado", "version_publicada", "publicado_en", "motivo_rechazo", "supplier"):
			with self.assertRaises(frappe.ValidationError) as cm:
				self.borrador(**{clave: "x"})
			self.assertIn("Campos no permitidos", str(cm.exception))
		self.assertRaises(frappe.ValidationError, self.borrador, galeria=[{"imagen": "/files/a.jpg", "estado": "Publicada"}])
		# N3: a direct save that moves the state machine is refused; the flag the endpoints use lets it through
		doc = self.pagina_doc()
		doc.estado = "En revisión"
		self.assertRaises(frappe.ValidationError, doc.save, ignore_permissions=True)
		doc = self.pagina_doc()
		doc.version_publicada = 99
		self.assertRaises(frappe.ValidationError, doc.save, ignore_permissions=True)
		doc = self.pagina_doc()
		doc.quienes_somos = "Texto editado en Desk ZZ"  # a content edit without state change is fine
		doc.save(ignore_permissions=True)
		doc = self.pagina_doc()
		doc.flags.transicion_permitida = True
		doc.estado = "En revisión"
		doc.save(ignore_permissions=True)
		self.assertEqual(self.pagina_doc().estado, "En revisión")
		# spec 11.4 at save time: external or private images are refused, public uploads accepted
		for url in ("https://evil.example/x.png", "/private/files/x.png", "/files/../private/files/x.png"):
			self.assertRaises(frappe.ValidationError, self.borrador, logo=url)
			self.assertRaises(frappe.ValidationError, self.borrador, galeria=[{"imagen": url, "descripcion": ""}])
		self.borrador(logo="/files/ok-zz.png", imagen_hero="")
		self.assertEqual(self.pagina_doc().logo, "/files/ok-zz.png")

	def test_subir_imagen(self):
		self.publicar()
		self.assertEqual(api_landing.tipo_imagen(b"\xff\xd8\xff\xe0" + b"\x00" * 8), "jpg")
		self.assertEqual(api_landing.tipo_imagen(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "webp")
		self.assertIsNone(api_landing.tipo_imagen(b"GIF89a" + b"\x00" * 8))
		self.assertIsNone(api_landing.tipo_imagen(b"<svg xmlns='http://www.w3.org/2000/svg'/>"))
		# sniffed by content: a GIF named .png is refused, a PNG named .txt is accepted
		self.assertRaises(frappe.ValidationError, self.subir, b"GIF89a" + b"\x00" * 20, nombre="foto.png")
		self.assertRaises(frappe.ValidationError, self.subir, b"", nombre="vacio.png")
		self.assertRaises(frappe.ValidationError, self.subir, PNG_1X1, campo="estado")
		with patch.object(api_landing, "MAX_IMAGEN_BYTES", 32):
			self.assertRaises(frappe.ValidationError, self.subir, PNG_1X1)
		r = self.subir(PNG_1X1, nombre="imagen.txt", campo="logo")
		self.assertTrue(r["ok"])
		self.assertTrue(r["file_url"].startswith("/files/"), r["file_url"])
		self.assertTrue(r["file_url"].endswith(".png"), r["file_url"])
		archivo = frappe.get_doc("File", {"file_url": r["file_url"]})
		self.assertEqual((archivo.is_private, archivo.attached_to_doctype, archivo.attached_to_name), (0, "Pagina Transportista", self.t1))
		self.assertEqual((r["archivos"], r["maximo"]), (1, 40))
		# the URL is then a valid draft value; the per-page cap applies
		self.borrador(logo=r["file_url"])
		self.assertEqual(self.pagina_doc().logo, r["file_url"])
		with patch.object(api_landing, "MAX_ARCHIVOS_PAGINA", 1):
			with self.assertRaises(frappe.ValidationError) as cm:
				self.subir(PNG_1X1)
			self.assertIn("ya tiene 1 archivos", str(cm.exception))

	def test_pagina_sin_borrador_previo(self):
		# a carrier with no page yet: the first save creates it as Borrador; sending without a page is refused
		frappe.delete_doc("Pagina Transportista", self.t1, force=1, ignore_permissions=True) if frappe.db.exists("Pagina Transportista", self.t1) else None
		self.assertRaises(frappe.ValidationError, self.como, DUENO, "enviar_revision", SLUG)
		r = self.borrador(titulo_hero="Primera vez ZZ")
		self.assertEqual((r["estado"], r["version_publicada"], r["existe"]), ("Borrador", 0, True))
		self.assertEqual(self.pagina_doc().titulo_hero, "Primera vez ZZ")
		# the public page is still not published
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/landing").status_code, 302)


class TestEditorEnElPortal(BaseEditor):
	def test_mi_pagina_en_operacion(self):
		self.plan("Gratis")
		self.publicar()
		self.borrador(titulo_hero="Borrador en revisión ZZ")  # a published page is rejected only once it is a draft again
		self.como("Administrator", "rechazar", self.t1, "Sube el logo real ZZ")
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		for esperado in ('id="mi-pagina"', "Mi página", "Rechazada", "Sube el logo real ZZ", "Funciones de su plan", "Guardar borrador",
		                 "Vista previa", "Enviar a revisión", "plan Gratis", f"/transportista/{SLUG}/landing?vista_previa=1"):
			self.assertIn(esperado, html, esperado)
		self.assertRegex(html, r'"galeria":\s*3')  # the plan limits reach the editor script
		# the landing footer of the owner points to the editor; a guest sees no editing link
		html = self.html(f"/transportista/{SLUG}/landing?vista_previa=1", usuario=DUENO)
		self.assertIn(f'href="/transportista/{SLUG}/operacion#mi-pagina"', html)
		self.assertIn("Editar mi página", html)
		self.assertNotIn("lp-footer__editar", self.html(f"/transportista/{SLUG}/landing"))
		# another carrier never reaches the editor
		self.usuario_portal(INTRUSO, self.t2)
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/operacion", INTRUSO).status_code, 403)
