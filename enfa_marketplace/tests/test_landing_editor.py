# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P4 (spec 3.4, 3.6, 8, 11, 12.1 subset; instructions-26122513) and Comet's review fixes F1-F6
(instructions-26122514): the portal editor "Mi página", the write endpoints of api.landing (guardar_borrador,
subir_imagen, eliminar_imagen, enviar_revision) and the review endpoints (aprobar, rechazar), the snapshot with
consent (N2) and resolved colors (F5), the plan limits with the downgrade rule (OD-2), the text limits of the rows
(F3), the cint years check (N7), the state guards (N3) and the En revisión + sent-version rule (F1), the timeline
notes on every state change (F2), the Supplier sync-back with empty values (F4), the plan list without the badge
line (F6) and the cache clear on approval. Re-review rounds: live files are never deleted and gallery rows go whole
(instructions-26122515); one reference at a time, dead URLs refused, only the editor's own uploads collected and the
migrated https:// logos (instructions-26122517).

Every test rolls back to the BaseV5 savepoint. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

import base64
import io
import json
import os
import re
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, now_datetime, set_request
from PIL import Image

from enfa_marketplace.api import landing as api_landing
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista import pagina_transportista as controlador
from enfa_marketplace.landing import colores
from enfa_marketplace.patches.v1_4 import logo_pagina_transportista_legado as parche_logo
from enfa_marketplace.tests.test_landing import DUENO, BaseLanding, snapshot
from enfa_marketplace.tests.test_public_api import SLUG

INTRUSO = "zz-landing-otro-transportista@example.com"
PNG_1X1 = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
JPG_ROTO = b"\xff\xd8\xff\xe0" + b"\x00" * 60  # a JPEG signature followed by garbage


def png_de(color):
	"""A small real PNG with its own bytes (Frappe reuses the URL of an identical upload by content hash)."""
	buf = io.BytesIO()
	Image.new("RGB", (2, 2), color).save(buf, format="PNG")
	return buf.getvalue()


def jpg_de(lado=96):
	"""A real JPEG big enough to be cut in half for the truncation check."""
	imagen = Image.new("RGB", (lado, lado))
	pixeles = imagen.load()
	for x in range(lado):
		for y in range(lado):
			pixeles[x, y] = (x * 255 // lado, y * 255 // lado, 128)
	buf = io.BytesIO()
	imagen.save(buf, format="JPEG", quality=90)
	return buf.getvalue()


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

	def enviar(self, usuario=DUENO):
		return self.como(usuario, "enviar_revision", SLUG)

	def aprobar(self, usuario="Administrator"):
		return self.como(usuario, "aprobar", self.t1)

	def rechazar(self, motivo, usuario="Administrator"):
		return self.como(usuario, "rechazar", self.t1, motivo)

	def pagina_doc(self):
		return frappe.get_doc("Pagina Transportista", self.t1)

	def notas(self):
		return frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Pagina Transportista", "reference_name": self.t1, "comment_type": "Info"},
			pluck="content",
			order_by="creation asc",
		)

	def subir(self, contenido, nombre="foto.png", campo="galeria", usuario=DUENO):
		set_request(method="POST", path="/api/method/enfa_marketplace.api.landing.subir_imagen", data={"file": (io.BytesIO(contenido), nombre)})
		try:
			return self.como(usuario, "subir_imagen", SLUG, campo)
		finally:
			del frappe.local.request

	def eliminar(self, url, campo, fila=None, usuario=DUENO):
		"""eliminar_imagen for one reference: the field (logo / imagen_hero) or the table with the saved row name."""
		return self.como(usuario, "eliminar_imagen", SLUG, url, campo, fila)

	def archivo(self, nombre, contenido=None):
		"""A real public File with its own bytes for a draft URL: a /files/ URL whose file does not exist is refused at
		save time (instructions-26122517), so the tests' image URLs are real files, not made-up paths."""
		doc = frappe.get_doc(
			{"doctype": "File", "file_name": f"{nombre}.png", "is_private": 0, "content": contenido or f"archivo {nombre} zz".encode()}
		).insert(ignore_permissions=True)
		return doc.file_url

	@staticmethod
	def en_disco(url):
		return os.path.exists(frappe.get_site_path("public", url.lstrip("/")))

	def assert400(self, callable_, *args, texto=None, **kwargs):
		"""The editor refuses bad input with a 400 (DatosInvalidos) in Spanish, never a 417 or a 500."""
		with self.assertRaises(frappe.ValidationError) as cm:
			callable_(*args, **kwargs)
		self.assertEqual(getattr(cm.exception, "http_status_code", None), 400, str(cm.exception))
		if texto:
			self.assertIn(texto, str(cm.exception))
		return cm.exception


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
		# sent and approved: version 4, stamps, cache dropped, public page updated
		self.enviar()
		r = self.aprobar()
		self.assertEqual((r["estado"], r["version_publicada"]), ("Publicada", 4))
		self.assertIsNone(frappe.cache.hget(api_landing.CACHE, self.t1))
		doc = self.pagina_doc()
		self.assertEqual((doc.publicado_por, bool(doc.publicado_en), doc.motivo_rechazo), ("Administrator", True, None))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("NUEVO TITULO ZZ", html)
		self.assertIn('data-version="4"', html)

	def test_f1_aprobar_y_rechazar_solo_en_revision_y_la_version_enviada(self):
		self.publicar()
		self.borrador(titulo_hero="PENDIENTE ZZ")
		# a Borrador can be neither approved nor rejected
		self.assert400(self.aprobar, texto="Solo se puede aprobar una página En revisión")
		self.assert400(self.rechazar, "motivo ZZ", texto="Solo se puede rechazar una página En revisión")
		r = self.enviar()
		self.assertEqual((r["estado"], bool(r["enviado_en"])), ("En revisión", True))
		self.assert400(self.enviar, texto="ya está en revisión")  # nothing changed since it was sent
		# an edit after sending (Desk style: a direct save keeps En revisión) is detected: approve refused until re-sent
		doc = self.pagina_doc()
		doc.quienes_somos = "Editado en el Desk durante la revisión ZZ"
		doc.save(ignore_permissions=True)
		self.assertEqual(self.pagina_doc().estado, "En revisión")
		self.assert400(self.aprobar, texto="cambió después de enviarse a revisión")
		r = self.enviar()  # re-send with the changes
		self.assertEqual(r["estado"], "En revisión")
		self.assertTrue(any("Reenviada a revisión" in n for n in self.notas()), self.notas())
		r = self.aprobar()
		self.assertEqual((r["estado"], r["version_publicada"]), ("Publicada", 4))
		self.assertIn("Editado en el Desk durante la revisión ZZ", self.html(f"/transportista/{SLUG}/landing"))
		# a portal edit after sending moves the page to Borrador: approve refused, re-send required
		self.borrador(titulo_hero="OTRA RONDA ZZ")
		self.enviar()
		self.borrador(titulo_hero="OTRA RONDA EDITADA ZZ")
		self.assertEqual(self.pagina_doc().estado, "Borrador")
		self.assert400(self.aprobar)
		self.enviar()
		self.assertEqual(self.aprobar()["version_publicada"], 5)
		# a published page cannot be sent again without an edit
		self.assert400(self.enviar, texto="ya está publicada")

	def test_f1_botones_del_desk_solo_en_revision(self):
		fuente = open(
			frappe.get_app_path("enfa_marketplace", "enfa_marketplace", "doctype", "pagina_transportista", "pagina_transportista.js"),
			encoding="utf-8",
		).read()
		guarda = fuente.index('if (frm.doc.estado !== "En revisión") {\n\t\t\treturn;')
		self.assertGreater(fuente.index('__("Aprobar y publicar")'), guarda)
		self.assertGreater(fuente.index('__("Rechazar")'), guarda)
		self.assertLess(fuente.index('__("Ver vista previa")'), guarda)  # the preview link stays for every state
		for viejo in ('frm.doc.estado !== "Publicada"', '["Borrador", "En revisión"].includes'):
			self.assertNotIn(viejo, fuente)

	def test_f2_nota_en_cada_cambio_de_estado(self):
		self.publicar()
		self.assertEqual(self.notas(), [])
		self.borrador(titulo_hero="UNO ZZ")
		self.assertTrue(any("Borrador editado" in n and "Publicada → Borrador" in n for n in self.notas()), self.notas())
		antes = len(self.notas())
		self.borrador(titulo_hero="DOS ZZ")  # Borrador → Borrador: no state change, no note
		self.assertEqual(len(self.notas()), antes)
		self.enviar()
		self.assertTrue(any("Enviada a revisión" in n and "Borrador → En revisión" in n for n in self.notas()), self.notas())
		self.rechazar("Faltan fotos reales ZZ")
		self.assertTrue(any("Rechazada: Faltan fotos reales ZZ" in n and "En revisión → Rechazada" in n for n in self.notas()), self.notas())
		self.borrador(titulo_hero="TRES ZZ")
		self.assertTrue(any("Rechazada → Borrador" in n for n in self.notas()), self.notas())
		self.enviar()
		self.borrador(titulo_hero="CUATRO ZZ")
		self.assertTrue(any("En revisión → Borrador" in n for n in self.notas()), self.notas())
		self.enviar()
		self.aprobar()
		self.assertTrue(any("Aprobada y publicada (versión 4)" in n and "En revisión → Publicada" in n for n in self.notas()), self.notas())
		self.assertEqual(len(self.notas()), 8)

	def test_enviar_revision_y_rechazo_conservan_el_snapshot(self):
		self.publicar()
		self.borrador(titulo_hero="PENDIENTE ZZ")
		self.enviar()
		# a carrier cannot approve or reject
		self.assertRaises(frappe.PermissionError, self.aprobar, DUENO)
		self.assertRaises(frappe.PermissionError, self.rechazar, "x", DUENO)
		# staff rejects: reason required, state Rechazada, public snapshot untouched
		self.assert400(self.rechazar, "  ", texto="Indica el motivo")
		r = self.rechazar("Faltan fotos reales ZZ")
		doc = self.pagina_doc()
		self.assertEqual((r["estado"], doc.estado, doc.motivo_rechazo, doc.version_publicada), ("Rechazada", "Rechazada", "Faltan fotos reales ZZ", 3))
		self.assertIn("PUBLICADO ZZ", self.html(f"/transportista/{SLUG}/landing"))
		# editing a rejected page makes it a draft again, the reason stays visible until it is re-sent
		r = self.borrador(titulo_hero="CORREGIDO ZZ")
		self.assertEqual((r["estado"], r["estado_anterior"], r["motivo_rechazo"]), ("Borrador", "Rechazada", "Faltan fotos reales ZZ"))
		r = self.enviar()
		self.assertEqual((r["estado"], r["motivo_rechazo"]), ("En revisión", ""))  # cleared on re-send (review note)
		self.assertIsNone(self.pagina_doc().motivo_rechazo)
		self.aprobar()
		self.assertEqual(self.pagina_doc().motivo_rechazo, None)
		self.assertIn("CORREGIDO ZZ", self.html(f"/transportista/{SLUG}/landing"))

	def test_f3_limites_de_texto_de_las_filas(self):
		self.plan("Premium")
		self.publicar()
		largo = "x" * 5000
		foto = self.archivo("f3-foto")
		casos = (
			({"testimonios": [{"autor": "A", "empresa": "", "texto": largo, "consentimiento": 1}]}, "Testimonios, fila 1: texto supera el máximo de 400"),
			({"preguntas": [{"pregunta": "¿ZZ?", "respuesta": largo}]}, "Preguntas frecuentes, fila 1: respuesta supera el máximo de 600"),
			({"clientes": [{"nombre": "c" * 81, "logo": "", "consentimiento": 1}]}, "Clientes, fila 1: nombre supera el máximo de 80"),
			({"galeria": [{"imagen": foto, "descripcion": "d" * 121}]}, "Galería, fila 1: descripcion supera el máximo de 120"),
			({"testimonios": [{"autor": "a" * 61, "empresa": "", "texto": "ok", "consentimiento": 1}]}, "autor supera el máximo de 60"),
			({"testimonios": [{"autor": "A", "empresa": "e" * 81, "texto": "ok", "consentimiento": 1}]}, "empresa supera el máximo de 80"),
			({"preguntas": [{"pregunta": "p" * 141, "respuesta": "ok"}]}, "pregunta supera el máximo de 140"),
			({"titulo_hero": "t" * 81}, "Título principal supera el máximo de 80"),
			({"subtitulo_hero": "s" * 201}, "Subtítulo supera el máximo de 200"),
			({"quienes_somos": "q" * 1501}, "¿Quiénes somos? supera el máximo de 1500"),
		)
		for datos, mensaje in casos:
			with self.assertRaises(frappe.ValidationError) as cm:
				self.borrador(**datos)
			self.assertIn(mensaje, str(cm.exception), datos)
		# the limits themselves are fine
		self.borrador(
			testimonios=[{"autor": "a" * 60, "empresa": "e" * 80, "texto": "t" * 400, "consentimiento": 1}],
			preguntas=[{"pregunta": "p" * 140, "respuesta": "r" * 600}],
			clientes=[{"nombre": "c" * 80, "logo": "", "consentimiento": 1}],
			galeria=[{"imagen": foto, "descripcion": "d" * 120}],
		)
		doc = self.pagina_doc()
		self.assertEqual((len(doc.testimonios[0].texto), len(doc.preguntas[0].respuesta)), (400, 600))

	def test_f4_sincroniza_supplier_tambien_vacios(self):
		self.plan("Pro")
		self.publicar()
		texto = "Texto público ZZ. " * 30  # 540 chars
		logo = self.archivo("logo-zz")
		self.borrador(color_primario="#123456", logo=logo, quienes_somos=texto)
		self.enviar()
		self.aprobar()
		sup = frappe.db.get_value("Supplier", self.t1, ["custom_color", "custom_logo", "custom_descripcion_publica"], as_dict=True)
		self.assertEqual((sup.custom_color, sup.custom_logo), ("#123456", logo))
		self.assertEqual(sup.custom_descripcion_publica, texto.strip()[:300])
		self.assertEqual(len(sup.custom_descripcion_publica), 300)
		self.assertIn(logo, self.html(f"/transportista/{SLUG}/landing"))
		# owner decision 4(a): clearing logo, colour and description on the page clears the Supplier and the public page follows
		self.borrador(logo="", color_primario="", quienes_somos="")
		self.enviar()
		self.aprobar()
		sup = frappe.db.get_value("Supplier", self.t1, ["custom_color", "custom_logo", "custom_descripcion_publica"], as_dict=True)
		self.assertEqual((sup.custom_color or "", sup.custom_logo or "", sup.custom_descripcion_publica or ""), ("", "", ""))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn(logo, html)
		self.assertIn("lp-header__inicial", html)  # the header shows the initial, not a logo
		self.assertNotIn('property="og:image"', html)

	def test_f5_snapshot_con_colores_resueltos(self):
		self.publicar()
		self.borrador(color_primario="#abc", color_secundario="", color_fondo="", color_texto="")
		self.enviar()
		self.aprobar()
		snap = json.loads(self.pagina_doc().contenido_publicado)
		self.assertEqual(snap["colores"], colores.resolver({"primario": "#abc"}))
		self.assertEqual(snap["colores"]["primario"], "#AABBCC")
		self.assertEqual((snap["colores"]["secundario"], snap["colores"]["fondo"], snap["colores"]["texto"]), ("#FD7A55", "#FFFFFF", "#212529"))
		self.assertIn(snap["colores"]["on_primario"], ("#FFFFFF", "#212529"))
		self.assertTrue(all(re.fullmatch(r"#[0-9A-F]{6}", v) for v in snap["colores"].values()), snap["colores"])
		self.assertIn("--c1:#AABBCC", self.html(f"/transportista/{SLUG}/landing"))

	def test_consentimiento_en_el_snapshot(self):
		self.plan("Pro")
		self.publicar()
		self.borrador(
			clientes=[{"nombre": "Cliente Si ZZ", "logo": "", "consentimiento": 1}, {"nombre": "Cliente No ZZ", "logo": "", "consentimiento": 0}],
			testimonios=[{"autor": "Autor Si ZZ", "empresa": "", "texto": "Excelente servicio ZZ", "consentimiento": "1"},
			             {"autor": "Autor No ZZ", "empresa": "", "texto": "Sin permiso ZZ", "consentimiento": 0}],
		)
		self.enviar()
		self.aprobar()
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
		fotos = [{"imagen": self.archivo(f"zz-{i}"), "descripcion": f"Foto {i}"} for i in range(4)]
		with self.assertRaises(frappe.ValidationError) as cm:
			self.borrador(galeria=fotos)
		self.assertIn("plan Gratis permite como máximo 3", str(cm.exception))
		self.borrador(galeria=fotos[:3])
		self.assertEqual(len(self.pagina_doc().galeria), 3)
		# FAQ is not in Gratis
		self.assertRaises(frappe.ValidationError, self.borrador, preguntas=[{"pregunta": "¿ZZ?", "respuesta": "Sí."}])
		# OD-2: a Pro carrier with 6 photos downgraded to Gratis keeps them and can keep saving, new rows are refused
		self.plan("Pro")
		seis = [{"imagen": self.archivo(f"zz-seis-{i}"), "descripcion": f"Foto {i}"} for i in range(6)]
		self.borrador(galeria=seis)
		self.plan("Gratis")
		filas = [{"name": r.name, "imagen": r.imagen, "descripcion": r.descripcion + " editada"} for r in self.pagina_doc().galeria]
		r = self.borrador(galeria=filas, titulo_hero="Sigo editando ZZ")
		self.assertEqual(r["ok"], True)
		self.assertEqual([f.descripcion for f in self.pagina_doc().galeria], [f"Foto {i} editada" for i in range(6)])
		with self.assertRaises(frappe.ValidationError) as cm:
			self.borrador(galeria=filas + [{"imagen": self.archivo("zz-7"), "descripcion": "nueva"}])
		self.assertIn("las filas que ya tenías se conservan", str(cm.exception))
		# approval keeps the six rows in the snapshot; the public page renders the plan's three (render-time cap)
		self.enviar()
		self.aprobar()
		self.assertEqual(len(json.loads(self.pagina_doc().contenido_publicado)["galeria"]), 6)
		self.assertEqual(self.html(f"/transportista/{SLUG}/landing").count("lp-galeria__item"), 3)

	def test_permisos_de_los_endpoints(self):
		self.publicar()
		self.usuario_portal(INTRUSO, self.t2)
		for funcion, args in (("guardar_borrador", (SLUG, "{}")), ("enviar_revision", (SLUG,)), ("eliminar_imagen", (SLUG, "/files/x.png"))):
			self.assertRaises(frappe.PermissionError, self.como, INTRUSO, funcion, *args)
			self.assertRaises(frappe.PermissionError, self.como, "Guest", funcion, *args)
		self.assertRaises(frappe.PermissionError, self.subir, PNG_1X1, usuario=INTRUSO)  # refused before any file is read
		self.assertRaises(frappe.PermissionError, self.como, "Guest", "aprobar", self.t1)
		for funcion in ("guardar_borrador", "subir_imagen", "eliminar_imagen", "enviar_revision", "aprobar", "rechazar"):
			self.assertIn(getattr(api_landing, funcion), frappe.whitelisted)
			self.assertNotIn(getattr(api_landing, funcion), frappe.guest_methods)

	def test_n7_anos_como_texto(self):
		self.publicar()
		self.borrador(anos_experiencia="5")
		self.assertEqual(self.pagina_doc().anos_experiencia, 5)
		for malo in ("120", -1, "abc", "5 años", "7.5"):
			with self.assertRaises(frappe.ValidationError) as cm:
				self.borrador(anos_experiencia=malo)
			self.assertIn("número entero entre 0 y 99", str(cm.exception), malo)
		self.assertEqual(self.pagina_doc().anos_experiencia, 5)  # "abc" was never stored as 0
		doc = self.pagina_doc()
		doc.anos_experiencia = "7"
		doc.save(ignore_permissions=True)  # the Desk may post text too: no TypeError, stored as an integer
		self.assertEqual(self.pagina_doc().anos_experiencia, 7)
		self.borrador(anos_experiencia="")
		self.assertEqual(self.pagina_doc().anos_experiencia, 0)

	def test_n2_n3_guardas_de_estado_e_imagenes(self):
		self.publicar()
		# N3: estado and publication fields are not draft keys; malformed rows are a 400, never a 500
		for clave in ("estado", "contenido_publicado", "version_publicada", "publicado_en", "motivo_rechazo", "supplier"):
			self.assert400(self.borrador, texto="Campos no permitidos", **{clave: "x"})
		self.assert400(self.borrador, texto="campos no permitidos en la fila", galeria=[{"imagen": "/files/a.jpg", "estado": "Publicada"}])
		self.assert400(self.borrador, texto="fila no válida", galeria=["no-es-una-fila"])
		self.assert400(self.borrador, texto="se esperaba una lista", galeria={"imagen": "/files/a.jpg"})
		self.assert400(self.como, DUENO, "guardar_borrador", SLUG, "{no es json", texto="no válidos")
		self.assert400(self.como, DUENO, "guardar_borrador", SLUG, "[1, 2]", texto="no válidos")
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
		ok = self.archivo("ok-zz")
		self.borrador(logo=ok, imagen_hero="")
		self.assertEqual(self.pagina_doc().logo, ok)

	def test_subir_y_eliminar_imagen(self):
		self.publicar()
		self.assertEqual(api_landing.tipo_imagen(b"\xff\xd8\xff\xe0" + b"\x00" * 8), "jpg")
		self.assertEqual(api_landing.tipo_imagen(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "webp")
		self.assertIsNone(api_landing.tipo_imagen(b"GIF89a" + b"\x00" * 8))
		self.assertIsNone(api_landing.tipo_imagen(b"<svg xmlns='http://www.w3.org/2000/svg'/>"))
		self.assertTrue(api_landing.imagen_decodificable(PNG_1X1))
		self.assertFalse(api_landing.imagen_decodificable(JPG_ROTO))
		# every refusal is a 400 in Spanish: wrong type, corrupt JPG, empty, bad field, too big
		self.assert400(self.subir, b"GIF89a" + b"\x00" * 20, nombre="foto.png", texto="Solo se aceptan")
		self.assert400(self.subir, JPG_ROTO, nombre="foto.jpg", texto="dañada o incompleta")
		self.assert400(self.subir, b"", nombre="vacio.png", texto="Adjunta una imagen")
		self.assert400(self.subir, PNG_1X1, campo="estado", texto="Campo de imagen no válido")
		with patch.object(api_landing, "MAX_IMAGEN_BYTES", 32):
			self.assert400(self.subir, PNG_1X1, texto="supera")
		r = self.subir(PNG_1X1, nombre="imagen.txt", campo="logo")  # sniffed by content: a PNG named .txt is accepted
		self.assertTrue(r["ok"])
		self.assertTrue(r["file_url"].startswith("/files/") and r["file_url"].endswith(".png"), r["file_url"])
		archivo = frappe.get_doc("File", {"file_url": r["file_url"]})
		self.assertEqual((archivo.is_private, archivo.attached_to_doctype, archivo.attached_to_name), (0, "Pagina Transportista", self.t1))
		self.assertEqual((r["archivos"], r["maximo"]), (1, 60))
		# the URL is then a valid draft value; the resumen carries the slot count
		r2 = self.borrador(logo=r["file_url"])
		self.assertEqual((self.pagina_doc().logo, r2["archivos"], r2["maximo_archivos"]), (r["file_url"], 1, 60))
		# the per-page cap, with the message that tells the carrier how to free space
		with patch.object(api_landing, "MAX_ARCHIVOS_PAGINA", 1):
			self.assert400(self.subir, PNG_1X1, texto="quita alguna imagen con «Quitar»")
		# eliminar_imagen frees the slot: only the page's own file, nothing else, and it needs the reference to drop
		self.assert400(self.eliminar, "/files/no-es-de-la-pagina.png", "logo", texto="no pertenece a tu página")
		self.assert400(self.como, DUENO, "eliminar_imagen", SLUG, r["file_url"], texto="Indica de dónde quitar")
		self.assert400(self.eliminar, r["file_url"], "galeria", ["fila"], texto="identificador de la fila")
		# a file that is not the page's (distinct bytes: Frappe reuses the URL of an identical upload by content hash)
		otro = frappe.get_doc({"doctype": "File", "file_name": "ajeno-zz.txt", "is_private": 0, "content": b"archivo ajeno zz"}).insert(ignore_permissions=True)
		self.assert400(self.eliminar, otro.file_url, "logo", texto="no pertenece a tu página")
		r3 = self.eliminar(r["file_url"], "logo")
		self.assertEqual((r3["ok"], r3["eliminado"], r3["diferido"], r3["archivos"]), (True, True, False, 0))  # not live: deleted now
		self.assertFalse(frappe.db.exists("File", {"file_url": r["file_url"]}))
		self.assertTrue(frappe.db.exists("File", otro.name))
		self.assertFalse(self.pagina_doc().logo)  # the draft no longer points at the deleted file
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": "Pagina Transportista", "attached_to_name": self.t1}), 0)

	def test_pagina_sin_borrador_previo(self):
		# a carrier with no page yet: the first save creates it as Borrador; sending without a page is refused
		if frappe.db.exists("Pagina Transportista", self.t1):
			frappe.delete_doc("Pagina Transportista", self.t1, force=1, ignore_permissions=True)
		self.assert400(self.enviar, texto="Guarda primero")
		r = self.borrador(titulo_hero="Primera vez ZZ")
		self.assertEqual((r["estado"], r["version_publicada"], r["existe"]), ("Borrador", 0, True))
		self.assertEqual(self.pagina_doc().titulo_hero, "Primera vez ZZ")
		# the public page is still not published
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/landing").status_code, 302)


	def test_fail1_archivos_en_vivo_nunca_se_borran(self):
		self.plan("Pro")
		self.publicar()
		u_logo = self.subir(png_de((10, 20, 30)), campo="logo")["file_url"]
		u_hero = self.subir(png_de((40, 50, 60)), campo="imagen_hero")["file_url"]
		u_foto = self.subir(png_de((70, 80, 90)), campo="galeria")["file_url"]
		self.assertEqual(len({u_logo, u_hero, u_foto}), 3)
		self.borrador(logo=u_logo, imagen_hero=u_hero, galeria=[{"imagen": u_foto, "descripcion": "Foto viva ZZ"}])
		self.enviar()
		self.aprobar()
		html = self.html(f"/transportista/{SLUG}/landing")
		for u in (u_logo, u_hero, u_foto):
			self.assertIn(u, html)
		self.assertEqual(api_landing.contar_archivos(self.t1), 3)
		# remove the logo and the photo, replace the hero: the live version keeps every file until the next approval
		r = self.eliminar(u_logo, "logo")
		self.assertEqual((r["ok"], r["eliminado"], r["diferido"]), (True, False, True))
		self.assertIn("sigue en la versión publicada", r["mensaje"])
		r = self.eliminar(u_foto, "galeria", self.pagina_doc().galeria[0].name)
		self.assertEqual((r["eliminado"], r["diferido"]), (False, True))
		u_hero2 = self.subir(png_de((1, 2, 3)), campo="imagen_hero")["file_url"]
		self.borrador(imagen_hero=u_hero2)  # replacing: the old hero leaves the draft but stays live
		doc = self.pagina_doc()
		self.assertEqual((bool(doc.logo), doc.imagen_hero, len(doc.galeria)), (False, u_hero2, 0))
		for u in (u_logo, u_hero, u_foto, u_hero2):
			self.assertTrue(frappe.db.exists("File", {"file_url": u, "attached_to_name": self.t1}), u)
		self.assertEqual(api_landing.contar_archivos(self.t1), 4)
		html = self.html(f"/transportista/{SLUG}/landing")  # the public page still serves the old files
		for u in (u_logo, u_hero, u_foto):
			self.assertIn(u, html)
		self.assertNotIn(u_hero2, html)
		# approval: the new version serves the new hero, the three old files are deleted, the new one stays
		self.enviar()
		self.aprobar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn(u_hero2, html)
		for u in (u_logo, u_hero, u_foto):
			self.assertNotIn(u, html)
			self.assertFalse(frappe.db.exists("File", {"file_url": u}), u)
		self.assertTrue(frappe.db.exists("File", {"file_url": u_hero2, "attached_to_name": self.t1}))
		self.assertEqual(api_landing.contar_archivos(self.t1), 1)

	def test_fail2_quitar_fila_de_galeria_guardada(self):
		self.plan("Pro")
		self.publicar()  # the live snapshot has no gallery: the photo is not live
		u = self.subir(png_de((5, 6, 7)), campo="galeria")["file_url"]
		self.borrador(galeria=[{"imagen": u, "descripcion": "Guardada ZZ"}, {"imagen": self.archivo("otra-zz"), "descripcion": "Otra"}])
		self.assertEqual(len(self.pagina_doc().galeria), 2)
		r = self.eliminar(u, "galeria", self.pagina_doc().galeria[0].name)  # no 417: the whole row goes first, the file last
		self.assertEqual((r["ok"], r["eliminado"], r["diferido"], r["archivos"]), (True, True, False, 0))
		self.assertEqual([f.descripcion for f in self.pagina_doc().galeria], ["Otra"])
		self.assertFalse(frappe.db.exists("File", {"file_url": u}))
		# an empty gallery row is a 400 in Spanish, not Frappe's 417 mandatory error
		self.assert400(self.borrador, texto="sube una imagen o quita la fila", galeria=[{"imagen": "", "descripcion": "sin imagen"}])
		self.assert400(self.borrador, texto="sube una imagen o quita la fila", galeria=[{"descripcion": "sin clave imagen"}])
		# the editor reports real errors (never "quitada" on failure) and ✕ frees the slot through the same call
		fuente = open(frappe.get_app_path("enfa_marketplace", "www", "transportista", "operacion.html"), encoding="utf-8").read()
		eliminar = fuente[fuente.index("function eliminar(url, ref, hecho)") : fuente.index("function estadoUI(r)")]
		self.assertIn('.fail((err) => { msg(""); caja("bad", esc(errorDe(err))); });', eliminar)
		self.assertNotIn(".always(", eliminar)
		self.assertIn("if (b.dataset.delFila) {", fuente)
		self.assertIn('eliminar(url, { campo: t, fila: f.name || "" }, () => { B[t].splice(i, 1); pinta(); });', fuente)
		self.assertIn(".pg-fila__img input[type=file], .pg-imagen__fila input[type=file] { flex:1 1 100%; max-width:100%;", fuente)

	def test_fail3_nombre_de_fila_no_texto(self):
		self.publicar()
		for nombre in (["a", "b"], {"name": "x"}, 5):
			self.assert400(self.borrador, texto="identificador de la fila", galeria=[{"name": nombre, "imagen": "/files/a.jpg", "descripcion": ""}])
		self.borrador(galeria=[{"name": "fila-que-no-existe", "imagen": self.archivo("fail3-a"), "descripcion": "nueva"}])  # unknown text name: a new row
		self.assertEqual(len(self.pagina_doc().galeria), 1)

	def test_recomendaciones_version_abierta_jpg_truncado_y_400(self):
		self.publicar()
		self.borrador(titulo_hero="V1 ZZ")
		self.enviar()
		abierto = self.pagina_doc().enviado_en  # what the reviewer's form shows
		self.borrador(titulo_hero="V2 ZZ")  # the carrier edits and re-sends while that tab is open
		self.enviar()
		self.assert400(self.como, "Administrator", "aprobar", self.t1, abierto, texto="versión que abriste")
		actual = self.pagina_doc().enviado_en
		self.assertEqual(self.como("Administrator", "aprobar", self.t1, str(actual))["estado"], "Publicada")
		self.assertIn("V2 ZZ", self.html(f"/transportista/{SLUG}/landing"))
		# truncated JPEG: verify passes the header, the full decode refuses the cut file
		completo = jpg_de()
		self.assertTrue(api_landing.imagen_decodificable(completo))
		cortado = completo[: len(completo) * 6 // 10]
		self.assertFalse(api_landing.imagen_decodificable(cortado))
		self.assert400(self.subir, cortado, nombre="foto.jpg", texto="dañada o incompleta")
		self.assertTrue(self.subir(completo, nombre="foto.jpg")["ok"])
		# validation paths answer 400 (DatosInvalidos), never 417
		self.assert400(self.borrador, texto="número entero", anos_experiencia="abc")
		self.assert400(self.borrador, texto="supera el máximo", quienes_somos="q" * 1501)
		self.assert400(self.borrador, texto="supera el máximo", testimonios=[{"autor": "A", "empresa": "", "texto": "x" * 5000, "consentimiento": 1}])

	def test_fail1b_misma_imagen_en_dos_sitios_y_url_muerta(self):
		"""instructions-26122517 FAIL 1: removing one copy of an image used twice keeps the file for the other copy; a
		/files/ URL whose file is gone is refused on save and on approve (400, Spanish) and can be dropped."""
		self.plan("Pro")
		self.publicar()
		u = self.subir(png_de((11, 22, 33)), campo="galeria")["file_url"]
		self.borrador(imagen_hero=u, galeria=[{"imagen": u, "descripcion": "Doble ZZ"}])
		fila = self.pagina_doc().galeria[0].name
		# the gallery copy goes, only that one: the hero keeps the image and the file stays
		r = self.eliminar(u, "galeria", fila)
		self.assertEqual((r["ok"], r["eliminado"], r["en_uso"], r["diferido"], r["archivos"]), (True, False, True, False, 1))
		self.assertIn("lo usa en otra parte", r["mensaje"])
		doc = self.pagina_doc()
		self.assertEqual((doc.imagen_hero, len(doc.galeria)), (u, 0))
		self.assertTrue(self.en_disco(u))
		self.borrador(titulo_hero="Guardado tras quitar ZZ")  # the next save still serves the hero
		self.assertEqual(self.pagina_doc().imagen_hero, u)
		self.assertTrue(self.en_disco(u))
		self.assertIn(u, self.html(f"/transportista/{SLUG}/landing?vista_previa=1", usuario=DUENO))
		self.enviar()
		self.aprobar()
		self.assertIn(u, self.html(f"/transportista/{SLUG}/landing"))
		self.assertEqual(json.loads(self.pagina_doc().contenido_publicado)["imagen_hero"], u)
		self.assertTrue(self.en_disco(u))
		# the hero copy goes too: the live version shows the file, so the deletion waits for the next approval
		r = self.eliminar(u, "imagen_hero")
		self.assertEqual((r["eliminado"], r["en_uso"], r["diferido"]), (False, False, True))
		self.assertTrue(self.en_disco(u))
		self.assertFalse(self.pagina_doc().imagen_hero)
		# a dead URL (the File deleted behind the editor's back) is refused on approve and on save, 400 in Spanish
		muerta = self.subir(png_de((44, 55, 66)), campo="logo")["file_url"]
		self.borrador(logo=muerta)
		self.enviar()
		for nombre in frappe.get_all("File", filters={"file_url": muerta}, pluck="name"):
			frappe.delete_doc("File", nombre, ignore_permissions=True)
		self.assertFalse(self.en_disco(muerta))
		self.assert400(self.aprobar, texto="ya no existe en el sitio")
		self.assert400(self.borrador, texto="ya no existe en el sitio", logo=muerta, titulo_hero="Con imagen muerta ZZ")
		self.assertNotEqual(self.pagina_doc().titulo_hero, "Con imagen muerta ZZ")  # nothing of that save was written
		self.assertEqual(json.loads(self.pagina_doc().contenido_publicado)["logo"], "")  # never published
		# the carrier drops the dead copy and carries on
		r = self.eliminar(muerta, "logo")
		self.assertEqual((r["ok"], r["eliminado"], r["archivos"]), (True, False, 1))  # the slot left is the live hero image
		self.assertIn("ya no existía", r["mensaje"])
		self.assertEqual(frappe.db.get_value("Pagina Transportista", self.t1, "archivos_subidos").count('"url"'), 1)  # dead record dropped
		self.assertFalse(self.pagina_doc().logo)
		self.borrador(titulo_hero="Sin imagen muerta ZZ")
		self.enviar()
		self.assertEqual(self.aprobar()["estado"], "Publicada")
		# the editor removes one copy at a time and keeps the file locally when the screen uses it elsewhere
		fuente = open(frappe.get_app_path("enfa_marketplace", "www", "transportista", "operacion.html"), encoding="utf-8").read()
		for esperado in (
			"function eliminar(url, ref, hecho)",
			"if (usos(url) > 1) { hecho();",
			'args: { slug: PG.slug, file_url: url, campo: ref.campo, fila: ref.fila || "" }',
			'eliminar(B[k], { campo: k }, () => { B[k] = ""; pinta(); });',
			'eliminar(f[c], { campo: t, fila: f.name || "" }, () => { if (t === "galeria") B[t].splice(i, 1); else B[t][i][c] = ""; pinta(); });',
		):
			self.assertIn(esperado, fuente, esperado)

	def test_fail2b_solo_se_recolectan_las_subidas_del_editor(self):
		"""instructions-26122517 FAIL 2: the collector never touches a file somebody else attached to the page (a private
		PDF, a public Desk attachment), however old; an abandoned editor upload is collected per the FAIL 1 rule."""
		self.publicar()
		hace = add_to_date(now_datetime(), hours=-3)
		pdf = frappe.get_doc(  # a private staff document (text: Frappe parses real PDFs on insert, the content is beside the point)
			{"doctype": "File", "file_name": "contrato-zz.txt", "is_private": 1, "attached_to_doctype": "Pagina Transportista",
			 "attached_to_name": self.t1, "content": b"contrato privado zz"}
		).insert(ignore_permissions=True)
		desk = frappe.get_doc(
			{"doctype": "File", "file_name": "desk-zz.png", "is_private": 0, "attached_to_doctype": "Pagina Transportista",
			 "attached_to_name": self.t1, "content": png_de((99, 98, 97))}
		).insert(ignore_permissions=True)
		u = self.subir(png_de((1, 1, 1)), campo="galeria")["file_url"]  # uploaded, never placed in the draft
		for nombre in (pdf.name, desk.name, *frappe.get_all("File", filters={"file_url": u}, pluck="name")):
			frappe.db.set_value("File", nombre, "creation", hace, update_modified=False)
		registro = api_landing._subidas(self.t1)
		self.assertEqual([s["url"] for s in registro], [u])  # only the editor's upload is recorded
		frappe.db.set_value("Pagina Transportista", self.t1, "archivos_subidos", json.dumps([{**s, "en": str(hace)} for s in registro]), update_modified=False)
		self.assertEqual(api_landing.contar_archivos(self.t1), 1)  # the staff files take no carrier slot
		self.borrador(titulo_hero="Guardado ZZ")  # the collector runs: the abandoned upload goes, the staff files stay
		self.assertFalse(frappe.db.exists("File", {"file_url": u}))
		self.assertFalse(self.en_disco(u))
		for ajeno in (pdf, desk):
			self.assertTrue(frappe.db.exists("File", ajeno.name), ajeno.file_name)
			self.assertTrue(ajeno.exists_on_disk(), ajeno.file_name)
		self.assertEqual(api_landing.contar_archivos(self.t1), 0)
		self.assertIsNone(frappe.db.get_value("Pagina Transportista", self.t1, "archivos_subidos"))
		self.enviar()
		self.aprobar()
		for ajeno in (pdf, desk):
			self.assertTrue(frappe.db.exists("File", ajeno.name) and ajeno.exists_on_disk(), ajeno.file_name)
		# a Desk attachment staff placed in the draft is not the editor's either: dropping the reference keeps the file
		doc = self.pagina_doc()
		doc.imagen_hero = desk.file_url
		doc.save(ignore_permissions=True)
		r = self.eliminar(desk.file_url, "imagen_hero")
		self.assertEqual((r["ok"], r["eliminado"], r["archivos"]), (True, False, 0))
		self.assertIn("no se subió desde el editor", r["mensaje"])
		self.assertFalse(self.pagina_doc().imagen_hero)
		self.assertTrue(frappe.db.exists("File", desk.name) and desk.exists_on_disk())

	def test_logo_legado_no_bloquea_guardar_y_el_parche_lo_limpia(self):
		"""instructions-26122517, migrated-logo note: an https:// logo copied by the P1 patch is emptied with a notice
		instead of blocking the save (portal and Desk); a NEW external logo is still refused; the patch normalizes
		https://host/files/x.png to its public upload and clears the rest, idempotently and without moving `modified`."""
		self.publicar()
		legado = "https://cdn.ejemplo.test/logos/transportes-demo.png"
		frappe.db.set_value("Pagina Transportista", self.t1, "logo", legado, update_modified=False)
		# the editor posts the stored value back: the save succeeds, the logo is emptied, the notice travels in `avisos`
		r = self.borrador(logo=legado, titulo_hero="Sigo editando ZZ")
		self.assertEqual((r["ok"], r["logo"]), (True, ""))
		self.assertTrue(any("logotipo anterior" in a for a in r["avisos"]), r["avisos"])
		doc = self.pagina_doc()
		self.assertEqual((doc.logo, doc.titulo_hero), (None, "Sigo editando ZZ"))
		self.assertEqual(self.borrador(titulo_hero="Otra vez ZZ")["avisos"], [])  # nothing legacy left: no notice
		# a NEW external value is still spec 11.4: refused, 400
		self.assert400(self.borrador, texto="deben subirse desde el editor", logo="https://evil.example/x.png")
		# a Desk save (staff) is not blocked either
		frappe.db.set_value("Pagina Transportista", self.t1, "logo", legado, update_modified=False)
		doc = self.pagina_doc()
		doc.quienes_somos = "Editado en el Desk ZZ"
		doc.save(ignore_permissions=True)
		doc = self.pagina_doc()
		self.assertEqual((doc.logo, doc.quienes_somos), (None, "Editado en el Desk ZZ"))
		# the patch: https://host/files/<upload> becomes the upload, anything else is cleared; a second run changes nothing
		u = self.subir(png_de((7, 7, 7)), campo="logo")["file_url"]
		frappe.db.set_value("Pagina Transportista", self.t1, "logo", f"https://enfa-test.ngrok.io{u}", update_modified=False)
		self.publicar(supplier=self.t2)
		frappe.db.set_value("Pagina Transportista", self.t2, "logo", "http://otro.ejemplo.test/logo.gif", update_modified=False)
		modificado = frappe.db.get_value("Pagina Transportista", self.t1, "modified")
		r = parche_logo.execute()
		self.assertGreaterEqual(r["revisadas"], 2)
		self.assertTrue(r["normalizados"] >= 1 and r["limpiados"] >= 1, r)
		self.assertEqual(frappe.db.get_value("Pagina Transportista", self.t1, "logo"), u)
		self.assertIsNone(frappe.db.get_value("Pagina Transportista", self.t2, "logo"))
		self.assertEqual(frappe.db.get_value("Pagina Transportista", self.t1, "modified"), modificado)
		r = parche_logo.execute()
		self.assertEqual((r["normalizados"], r["limpiados"]), (0, 0))
		self.assertEqual(frappe.db.get_value("Pagina Transportista", self.t1, "logo"), u)
		self.assertEqual(parche_logo.normalizar(f"https://x.test{u}?v=1"), u)
		self.assertEqual(parche_logo.normalizar("https://x.test/files/no-existe-zz.png"), "")
		self.assertEqual(parche_logo.normalizar("https://x.test/private/files/a.png"), "")
		# the editor mirrors an emptied logo and shows the notices after a save
		fuente = open(frappe.get_app_path("enfa_marketplace", "www", "transportista", "operacion.html"), encoding="utf-8").read()
		self.assertIn("function sincroniza(r) {", fuente)
		self.assertIn("estadoUI(r); sincroniza(r);", fuente)
		self.assertIn("+ avisosDe(r)", fuente)


class TestEditorEnElPortal(BaseEditor):
	def test_mi_pagina_en_operacion(self):
		self.plan("Gratis")
		self.publicar()
		self.borrador(titulo_hero="Borrador en revisión ZZ")
		self.enviar()
		self.rechazar("Sube el logo real ZZ")
		html = self.html(f"/transportista/{SLUG}/operacion", usuario=DUENO)
		for esperado in ('id="mi-pagina"', "Mi página", "Rechazada", "Sube el logo real ZZ", "Funciones de su plan", "Guardar borrador",
		                 "Vista previa", "Enviar a revisión", "plan Gratis", "de 60 archivos", f"/transportista/{SLUG}/landing?vista_previa=1"):
			self.assertIn(esperado, html, esperado)
		self.assertRegex(html, r'"galeria":\s*3')  # the plan limits reach the editor script
		self.assertNotIn("Insignia de verificado", html)  # F6: verification is on every plan (spec 3.5 / D9)
		self.assertNotIn("Te avisaremos", html)  # review note: no notice is sent, the page must not promise one
		self.assertIn("Aquí verás el resultado", html)
		# the landing footer of the owner points to the editor; a guest sees no editing link
		html = self.html(f"/transportista/{SLUG}/landing?vista_previa=1", usuario=DUENO)
		self.assertIn(f'href="/transportista/{SLUG}/operacion#mi-pagina"', html)
		self.assertIn("Editar mi página", html)
		self.assertNotIn("lp-footer__editar", self.html(f"/transportista/{SLUG}/landing"))
		# another carrier never reaches the editor
		self.usuario_portal(INTRUSO, self.t2)
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/operacion", INTRUSO).status_code, 403)
