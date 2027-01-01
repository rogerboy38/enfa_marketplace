# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier landing (Landing P2, spec 12.1 subset; instructions-26122412 / 26122413): routing and the /landscape 301,
snapshot-only public rendering, colors as CSS variables, data-leak and XSS checks, noindex off the production host,
plan-gated routes (N1), the verification badge (N8) and the read-only query seam (N9).

Every test rolls back to the BaseV5 savepoint. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

from urllib.parse import parse_qsl, urlsplit

import os
import re

import frappe
from frappe.utils import set_request
from frappe.website.serve import get_response

from enfa_marketplace.landing import colores, consultas
from enfa_marketplace.tests.test_public_api import SLUG, TEL_PUBLICO, BasePublico
from enfa_marketplace.tests.test_whatsapp_api import TEL_T1
from enfa_marketplace.www.transportista.landing import ROLES_STAFF

DOMINIO = "erp.kordinia.com"
CLABE = "987654321098765432"
CURP = "ZZCU000101HDFRRR09"
NOTA_PRIVADA = "NOTA PRIVADA ZZ"
XSS_SCRIPT = "<script>alert('zz')</script>"
XSS_IMG = '"><img src=x onerror=alert(1)>'
XSS_JINJA = "{{7*7}}"
DUENO = "zz-landing-dueno@example.com"


def snapshot(**cambios):
	base = {
		"schema": 1,
		"titulo_hero": "PUBLICADO ZZ",
		"subtitulo_hero": "Subtítulo publicado ZZ",
		"imagen_hero": "",
		"logo": "",
		"quienes_somos": "Texto publicado ZZ.",
		"anos_experiencia": 7,
		"colores": {"primario": "#123456", "secundario": "#FD7A55", "fondo": "#FFFFFF", "texto": "#212529"},
		"mostrar": {"unidades": True, "cobertura": True, "rutas": True, "horario": True},
		"galeria": [],
		"clientes": [],
		"testimonios": [],
		"preguntas": [],
	}
	base.update(cambios)
	return base


class BaseLanding(BasePublico):
	def setUp(self):
		super().setUp()
		frappe.cache.delete_value("website_redirects")  # resolved redirects are cached per path
		frappe.db.set_single_value("Landing Plataforma", "dominio_produccion", DOMINIO)

	def pagina(self, ruta, usuario="Guest", base_url=None):
		"""Render a website route the way frappe.app does, as a given user; returns the werkzeug response."""
		frappe.set_user(usuario)
		kwargs = {"method": "GET", "path": ruta}
		if base_url:
			kwargs["base_url"] = base_url
		set_request(**kwargs)
		frappe.local.form_dict = frappe._dict(parse_qsl(urlsplit(ruta).query))
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def html(self, ruta, usuario="Guest", base_url=None):
		r = self.pagina(ruta, usuario, base_url)
		self.assertEqual(r.status_code, 200, ruta)
		return frappe.safe_decode(r.get_data())

	def publicar(self, snap=None, version=3, supplier=None, **borrador):
		"""A Pagina Transportista with a published snapshot and (optionally different) draft fields."""
		doc = frappe.new_doc("Pagina Transportista")
		doc.supplier = supplier or self.t1
		doc.estado = "Publicada"
		doc.titulo_hero = borrador.pop("titulo_hero", "BORRADOR ZZ")
		doc.quienes_somos = borrador.pop("quienes_somos", "Texto borrador ZZ.")
		for campo, valor in borrador.items():
			doc.set(campo, valor)
		doc.contenido_publicado = frappe.as_json(snap or snapshot())
		doc.version_publicada = version
		doc.insert(ignore_permissions=True)
		return doc

	def plan(self, plan):
		frappe.db.set_value("Supplier", self.t1, "custom_plan", plan)

	def operacion(self):
		"""Live operation data on t1: a route with a private price and note, coverage and schedule rows."""
		frappe.get_doc(
			{
				"doctype": "Ruta Transportista",
				"supplier": self.t1,
				"vehiculo": self.v1,
				"origen": "Querétaro ZZ",
				"destino": "Monterrey ZZ",
				"tipo_de_unidad": self.unidad,
				"tarifa_base": 98765.43,
				"dias_disponibles": "L,M,X",
				"notas": NOTA_PRIVADA,
			}
		).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", self.t1)
		sup.append("custom_cobertura", {"estado": "Querétaro", "ciudad": "Querétaro"})
		sup.append("custom_cobertura", {"estado": "Nuevo León", "ciudad": "Monterrey"})
		sup.append("custom_horario", {"dia": "Lunes", "apertura": "07:00:00", "cierre": "19:00:00", "cerrado": 0})
		sup.append("custom_horario", {"dia": "Domingo", "cerrado": 1})
		sup.save(ignore_permissions=True)

	def usuario_portal(self, email, supplier):
		"""A portal user linked to a carrier (Portal User row), the way carriers sign in."""
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Portal", "send_welcome_email": 0,
				 "user_type": "Website User"}
			).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", supplier)
		sup.append("portal_users", {"user": email})
		sup.save(ignore_permissions=True)
		return email

	def dueno(self):
		return self.usuario_portal(DUENO, self.t1)

	def css(self):
		return open(frappe.get_app_path("enfa_marketplace", "public", "css", "landing.bundle.css"), encoding="utf-8").read()


def mezclar(a, b, porcentaje_a):
	"""What the browser computes for color-mix(in srgb, A p%, B): a per-channel sRGB blend, as #RRGGBB."""
	a, b = colores._normalizar(a), colores._normalizar(b)
	canales = []
	for i in (1, 3, 5):
		va, vb = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
		canales.append(round(va * porcentaje_a / 100 + vb * (100 - porcentaje_a) / 100))
	return "#%02X%02X%02X" % tuple(canales)


class TestLandingRutas(BaseLanding):
	def test_rutas_publicas_y_no_encontrado(self):
		self.publicar()
		for ruta in (f"/transportista/{SLUG}", f"/transportista/{SLUG}/landing"):
			html = self.html(ruta)
			self.assertIn('id="inicio"', html)
			self.assertIn("PUBLICADO ZZ", html)
		r = self.pagina("/transportista/zz-no-existe")
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, "/transportista-no-encontrado"))
		frappe.db.set_value("Supplier", self.t1, "custom_public_enabled", 0)
		r = self.pagina(f"/transportista/{SLUG}")
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, "/transportista-no-encontrado"))

	def test_pagina_publica_sin_snapshot_redirige(self):
		frappe.db.set_value("Supplier", self.t2, {"custom_slug": "test-enfa-v5-t2", "custom_public_enabled": 1})
		r = self.pagina("/transportista/test-enfa-v5-t2")
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, "/transportista-no-encontrado"))

	def test_landscape_301_conserva_query_string(self):
		self.publicar()
		r = self.pagina(f"/transportista/{SLUG}/landscape?utm_source=x&utm_campaign=y")
		self.assertEqual(r.status_code, 301)
		self.assertEqual(r.headers.get("Location"), f"/transportista/{SLUG}/landing?utm_source=x&utm_campaign=y")
		r = self.pagina(f"/transportista/{SLUG}/landscape/")
		self.assertEqual((r.status_code, r.headers.get("Location")), (301, f"/transportista/{SLUG}/landing"))
		r = self.pagina(f"/transportista/{SLUG}/landscape")
		self.assertEqual((r.status_code, r.headers.get("Location")), (301, f"/transportista/{SLUG}/landing"))


class TestLandingContenido(BaseLanding):
	def test_publico_muestra_snapshot_no_el_borrador(self):
		self.publicar(version=3)
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("PUBLICADO ZZ", html)
		self.assertIn("Texto publicado ZZ.", html)
		self.assertNotIn("BORRADOR ZZ", html)
		self.assertNotIn("Texto borrador ZZ.", html)
		self.assertIn('data-version="3"', html)
		self.assertNotIn("lp-preview", html)
		self.assertNotIn("Editar mi página", html)  # a guest never sees the editing link

	def test_vista_previa_solo_dueno_o_staff(self):
		self.publicar()
		ruta = f"/transportista/{SLUG}/landing?vista_previa=1"
		r = self.pagina(ruta)  # guest: back to the public page
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, f"/transportista/{SLUG}/landing"))
		html = self.html(ruta, usuario="Administrator")  # staff (System Manager)
		self.assertIn("BORRADOR ZZ", html)
		self.assertNotIn("PUBLICADO ZZ", html)
		self.assertIn("lp-preview", html)
		self.assertIn('content="noindex, nofollow"', html)
		self.assertIn('data-version="0"', html)
		html = self.html(ruta, usuario=self.dueno())  # the carrier itself
		self.assertIn("BORRADOR ZZ", html)
		self.assertIn("Editar mi página", html)

	def test_colores_como_variables_css(self):
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn(".lp{--c1:#123456;--c2:#FD7A55;--bg:#FFFFFF;--ink:#212529;--on-c1:#", html)
		self.assertEqual(html.count("<style>.lp{--c1:"), 1)  # one block, nothing from free text
		# an invalid palette in the snapshot never breaks the page: the carrier accent, else ENFA teal
		frappe.db.set_value("Pagina Transportista", self.t1, "contenido_publicado",
		                    frappe.as_json(snapshot(colores={"primario": "rojo"})))
		self.assertIn("--c1:#28BAA4;", self.html(f"/transportista/{SLUG}/landing"))
		frappe.db.set_value("Supplier", self.t1, "custom_color", "#f97316")
		self.assertIn("--c1:#F97316;", self.html(f"/transportista/{SLUG}/landing"))

	def test_sin_fuga_de_datos_privados(self):
		self.plan("Pro")
		self.operacion()
		frappe.db.set_value("Supplier", self.t1, {"custom_whatsapp_publico": TEL_PUBLICO, "custom_clabe": CLABE,
		                                          "custom_curp": CURP})
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn(TEL_PUBLICO, html)
		self.assertIn("Querétaro ZZ", html)
		self.assertIn("Monterrey ZZ", html)
		self.assertIn("Lun · Mar · Mié", html)
		self.assertIn('"telephone": "%s"' % TEL_PUBLICO, html)
		self.assertIn('"areaServed"', html)
		for privado in (TEL_T1, CLABE, CURP, NOTA_PRIVADA, "98765", "98,765", self.v1):
			self.assertNotIn(privado, html, privado)

	def test_sin_whatsapp_publico_no_hay_boton(self):
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn("api.whatsapp.com", html)
		self.assertNotIn("lp-wa", html)
		self.assertNotIn(TEL_T1, html)  # the private number is not a fallback on the landing

	def test_xss_escapado(self):
		self.plan("Pro")
		self.publicar(snapshot(
			titulo_hero=XSS_SCRIPT,
			subtitulo_hero=XSS_IMG,
			quienes_somos=XSS_JINJA + " <b>negrita</b>",
			testimonios=[{"autor": XSS_IMG, "empresa": "ZZ", "texto": XSS_SCRIPT, "consentimiento": 1}],
		))
		lp = frappe.get_single("Landing Plataforma")
		lp.append("menu", {"etiqueta": "<svg onload=alert(1)>", "tipo": "Ancla", "destino": "#inicio",
		                   "visible_en": "Transportista", "orden": 99, "activo": 1})
		lp.append("menu", {"etiqueta": "Malo", "tipo": "URL", "destino": "javascript:alert(1)",
		                   "visible_en": "Transportista", "orden": 100, "activo": 1})
		lp.save(ignore_permissions=True)
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn("<script>alert", html)
		self.assertIn("&lt;script&gt;alert", html)
		self.assertNotIn("<img src=x onerror", html)
		self.assertIn("&lt;img src=x onerror=alert(1)&gt;", html)
		self.assertIn("{{7*7}}", html)
		self.assertNotIn("<b>negrita</b>", html)
		self.assertNotIn("<svg onload", html)
		self.assertNotIn("javascript:alert", html)
		self.assertNotIn("</script>alert", html)  # JSON-LD cannot close its own <script>
		self.assertIn("\\u003c", html)

	def test_noindex_fuera_del_dominio_de_produccion(self):
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")  # host localhost != dominio_produccion
		self.assertIn('content="noindex, nofollow"', html)
		self.assertIn(f'<link rel="canonical" href="https://{DOMINIO}/transportista/{SLUG}/landing">', html)
		self.assertRegex(html, r'<meta property="og:type"\s+content="website">')
		self.assertRegex(html, r'<meta property="og:url"\s+content="https://%s/transportista/%s/landing">' % (DOMINIO, SLUG))
		html = self.html(f"/transportista/{SLUG}/landing", base_url=f"https://{DOMINIO}/")
		self.assertNotIn("noindex", html)

	def test_formulario_de_contacto_es_de_p3(self):
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn('id="contacto"', html)
		# P3 ships templates/includes/landing_form.html through the P2 include seam (its tests: test_landing_form.py)
		self.assertIn('<form class="lp-form"', html)


class TestLandingPlanes(BaseLanding):
	def test_rutas_solo_en_planes_con_rutas(self):
		self.operacion()
		doc = self.publicar()
		self.assertEqual(doc.mostrar_rutas, 1)  # the default does not block saving on Gratis (N1)
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn('id="rutas"', html)
		self.assertNotIn("Monterrey ZZ", html)
		self.assertIn("Querétaro · Querétaro", html)  # coverage and schedule stay
		self.assertIn('id="horario"', html)
		self.plan("Pro")
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn('id="rutas"', html)
		self.assertIn("Monterrey ZZ", html)

	def test_insignia_lee_verificacion_estado(self):
		self.plan("Pro")  # the badge never derives from the plan (N8; P4b removed insignia_verificada from the features)
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertNotIn("lp-badge--ok", html)
		self.assertNotIn("Verificado", html)
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "Verificado")
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("lp-badge--ok", html)
		self.assertIn("Verificado", html)

	def test_topes_y_secciones_por_plan(self):
		fotos = [{"imagen": f"/files/zz-{i}.jpg", "descripcion": f"Foto {i}"} for i in range(14)]
		clientes = [{"nombre": "Cliente ZZ A", "logo": "", "consentimiento": 1},
		            {"nombre": "Cliente ZZ B", "logo": "", "consentimiento": 0}]
		preguntas = [{"pregunta": "¿Pregunta ZZ?", "respuesta": "Respuesta ZZ"}]
		self.publicar(snapshot(galeria=fotos, clientes=clientes, preguntas=preguntas))
		html = self.html(f"/transportista/{SLUG}/landing")  # Gratis
		self.assertEqual(html.count("lp-galeria__item"), 3)
		self.assertNotIn('id="clientes"', html)
		self.assertNotIn('id="preguntas"', html)
		self.plan("Pro")
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertEqual(html.count("lp-galeria__item"), 12)
		self.assertIn("Cliente ZZ A", html)
		self.assertNotIn("Cliente ZZ B", html)  # no consent, no logo on the page
		self.assertNotIn('id="preguntas"', html)
		self.plan("Premium")
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn('id="preguntas"', html)
		self.assertIn("¿Pregunta ZZ?", html)


class TestConsultas(BaseLanding):
	def test_snapshot_publico(self):
		self.assertIsNone(consultas.snapshot_publico(self.t1))
		self.publicar()
		snap = consultas.snapshot_publico(self.t1)
		self.assertEqual(snap["titulo_hero"], "PUBLICADO ZZ")
		# the JSON column only stores valid JSON (MariaDB CHECK); a value that is not an object is still "no snapshot"
		frappe.db.set_value("Pagina Transportista", self.t1, "contenido_publicado", "[]")
		self.assertIsNone(consultas.snapshot_publico(self.t1))
		frappe.db.set_value("Pagina Transportista", self.t1, "contenido_publicado", None)
		self.assertIsNone(consultas.snapshot_publico(self.t1))
		self.assertIsNone(consultas.snapshot_publico(None))
		self.assertIsNone(consultas.snapshot_publico("zz-no-existe"))

	def test_contexto_menu(self):
		lp = frappe.get_single("Landing Plataforma")
		lp.append("menu", {"etiqueta": "Solo plataforma ZZ", "tipo": "Ancla", "destino": "#x",
		                   "visible_en": "Plataforma", "orden": 1, "activo": 1})
		lp.append("menu", {"etiqueta": "Inactivo ZZ", "tipo": "Ancla", "destino": "#y",
		                   "visible_en": "Transportista", "orden": 2, "activo": 0})
		lp.append("menu", {"etiqueta": "Transportista ZZ", "tipo": "Ancla", "destino": "#z",
		                   "visible_en": "Transportista", "orden": 0, "activo": 1})
		lp.save(ignore_permissions=True)
		etiquetas = [m["etiqueta"] for m in consultas.contexto_menu("Transportista")]
		self.assertEqual(etiquetas[0], "Transportista ZZ")
		self.assertNotIn("Solo plataforma ZZ", etiquetas)
		self.assertNotIn("Inactivo ZZ", etiquetas)
		self.assertIn("Solo plataforma ZZ", [m["etiqueta"] for m in consultas.contexto_menu("Plataforma")])
		self.assertRaises(ValueError, consultas.contexto_menu, "Otro")


class TestLandingRevision(BaseLanding):
	"""Comet P2 review F1-F8 (instructions-26122415)."""

	def test_f1_colores_de_boton_no_los_pisa_el_enlace(self):
		css = self.css()
		self.assertNotRegex(css, r"\.lp a \{")  # the generic anchor rule no longer beats the button classes
		self.assertIn(".lp a:not(.lp-btn) { color: inherit; }", css)
		self.assertRegex(css, r"\.lp-btn--primary \{[^}]*color: var\(--on-c1\)")
		self.assertRegex(css, r"\.lp-btn--secondary \{[^}]*color: var\(--on-c2\)")
		self.assertRegex(css, r"\.lp-btn--wa \{[^}]*color: var\(--lp-on-wa\)")
		self.assertIn("--lp-on-wa: #212529;", css)
		self.assertGreaterEqual(colores.contraste("#212529", "#25D366"), 4.5)  # dark text on WhatsApp green
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("lp-btn lp-btn--secondary lp-header__cta", html)
		self.assertIn("lp-btn lp-btn--primary", html)

	def test_f2_otro_transportista_no_ve_el_borrador(self):
		self.assertNotIn("Transportista Admin", ROLES_STAFF)
		self.publicar()
		ruta = f"/transportista/{SLUG}/landing?vista_previa=1"
		otro = self.usuario_portal("zz-landing-otro@example.com", self.t2)  # carrier B
		r = self.pagina(ruta, usuario=otro)
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, f"/transportista/{SLUG}/landing"))
		if frappe.db.exists("Role", "Transportista Admin"):
			frappe.get_doc("User", otro).add_roles("Transportista Admin")  # the role alone grants nothing
			self.assertEqual(self.pagina(ruta, usuario=otro).status_code, 302)
		if frappe.get_meta("User").has_field("custom_transportista"):
			# the field is editable by the user itself, so it must NOT grant access (re-review F2)
			frappe.db.set_value("User", otro, "custom_transportista", self.t1)
			self.assertEqual(self.pagina(ruta, usuario=otro).status_code, 302)
		# ownership comes only from the portal link (supplier_del_usuario), the same gate as /operacion
		self.assertIn("BORRADOR ZZ", self.html(ruta, usuario=self.dueno()))
		# staff: Operaciones previews as System Manager does
		ops = "zz-landing-ops@example.com"
		if not frappe.db.exists("User", ops):
			frappe.get_doc({"doctype": "User", "email": ops, "first_name": "ZZ Ops", "send_welcome_email": 0,
			                "roles": [{"role": "Operaciones"}]}).insert(ignore_permissions=True)
		self.assertIn("BORRADOR ZZ", self.html(ruta, usuario=ops))

	def test_f3_solo_imagenes_publicas(self):
		self.plan("Pro")
		frappe.db.set_value("Supplier", self.t1, "custom_logo", "https://evil.example/logo.png")
		self.publicar(snapshot(
			imagen_hero="https://evil.example/hero.jpg",
			logo="/private/files/secreto.png",
			galeria=[{"imagen": "http://evil.example/a.jpg", "descripcion": "externa"},
			         {"imagen": "/files/ok.jpg", "descripcion": "publica"},
			         {"imagen": "/files/../private/files/x.jpg", "descripcion": "traversal"}],
			clientes=[{"nombre": "Cliente ZZ", "logo": "https://evil.example/c.png", "consentimiento": 1}],
		))
		html = self.html(f"/transportista/{SLUG}/landing")
		for externo in ("evil.example", "/private/files/", "/files/../private"):
			self.assertNotIn(externo, html, externo)
		self.assertIn('src="/files/ok.jpg"', html)
		self.assertEqual(html.count("lp-galeria__item"), 1)
		self.assertIn("Cliente ZZ", html)  # the client stays, without its external logo
		self.assertNotIn('property="og:image"', html)  # no public image → no og:image either
		self.assertNotIn("lp-hero--imagen", html)

	def test_f5_paleta_oscura_legible(self):
		self.plan("Premium")
		self.publicar(snapshot(colores={"primario": "#28BAA4", "secundario": "#FD7A55", "fondo": "#111111", "texto": "#FFFFFF"},
		                       preguntas=[{"pregunta": "¿ZZ?", "respuesta": "ZZ"}]))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn("--bg:#111111;--ink:#FFFFFF;", html)
		self.assertIn('id="preguntas"', html)
		css = self.css()
		for selector in (".lp-card {", ".lp-paso {", ".lp-faq__item {", ".lp-logo {", ".lp-btn {", ".lp-header__toggle {"):
			regla = css[css.index(selector):]
			regla = regla[: regla.index("}")]
			self.assertIn("var(--lp-surface)", regla, selector)
			self.assertNotIn("#fff", regla, selector)
		for selector in (".lp-chip {", ".lp-badge {", ".lp-testimonio {", ".lp-footer {", ".lp-figura {"):
			regla = css[css.index(selector):]
			regla = regla[: regla.index("}")]
			self.assertIn("var(--lp-soft)", regla, selector)
		self.assertIn("--lp-surface: color-mix(in srgb, var(--bg) 94%, var(--ink));", css)
		self.assertIn("--lp-muted: color-mix(in srgb, var(--ink) 72%, var(--bg));", css)
		# what the browser computes for #FFFFFF on #111111: ink and muted text stay >= 4.5:1 on every surface
		for ink, bg in (("#FFFFFF", "#111111"), ("#212529", "#FFFFFF")):
			superficies = (bg, mezclar(bg, ink, 94), mezclar(bg, ink, 90))
			apagado = mezclar(ink, bg, 72)
			for fondo in superficies:
				self.assertGreaterEqual(colores.contraste(ink, fondo), 4.5, (ink, fondo))
				self.assertGreaterEqual(colores.contraste(apagado, fondo), 4.5, (apagado, fondo))

	def test_f6_f7_tooltip_y_dimensiones(self):
		self.plan("Pro")
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "Verificado")
		self.publicar(snapshot(galeria=[{"imagen": "/files/zz.jpg", "descripcion": "ZZ"}],
		                       clientes=[{"nombre": "Cliente ZZ", "logo": "/files/zz-logo.png", "consentimiento": 1}]))
		html = self.html(f"/transportista/{SLUG}/landing")
		self.assertIn('title="RFC y permiso SICT revisados por ENFA"', html)
		self.assertRegex(html, r'<img class="lp-figura__img" src="/files/zz.jpg"[^>]*width="800" height="600"')
		self.assertRegex(html, r'<img class="lp-logo__img" src="/files/zz-logo.png"[^>]*width="40" height="40"')

	def test_f8_desplazamiento_suave_y_banner(self):
		css = self.css()
		self.assertIn("html { scroll-behavior: smooth; }", css)
		self.assertIn("@media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; }", css)
		self.assertNotRegex(css, r"body\.lp-body \{[^}]*scroll-behavior")
		self.assertIn(".lp-hero, .lp-section { scroll-margin-top: var(--lp-sticky); }", css)
		self.assertIn("body.lp-body:has(.lp-preview)", css)
		self.assertIn(".lp-top { position: sticky; top: 0;", css)
		self.assertNotRegex(css, r"\.lp-preview \{[^}]*position: sticky")
		self.assertNotRegex(css, r"\.lp-header \{[^}]*position: sticky")
		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing?vista_previa=1", usuario="Administrator")
		self.assertIn('<div class="lp lp-top">', html)
		self.assertIn('class="lp-preview"', html)


class TestLandingP2Fix(BaseLanding):
	"""P2-fix (instructions-26122428): esbuild bundles with hashed paths, the sticky header fix and the page language."""

	def test_bundles_por_bundled_asset(self):
		from frappe.utils.jinja_globals import bundled_asset

		self.publicar()
		html = self.html(f"/transportista/{SLUG}/landing")
		# the template asks Frappe for the hashed path (assets.json after bench build; the entry name before it)
		self.assertIn(f'href="{bundled_asset("landing.bundle.css")}"', html)
		self.assertIn(f'src="{bundled_asset("landing.bundle.js")}" defer', html)
		self.assertNotIn("/assets/enfa_marketplace/css/landing.css", html)
		self.assertNotIn("/assets/enfa_marketplace/js/landing.js", html)
		for archivo in ("css/landing.bundle.css", "js/landing.bundle.js"):
			self.assertTrue(os.path.exists(frappe.get_app_path("enfa_marketplace", "public", archivo)), archivo)

	def test_html_lang_sigue_el_idioma_de_la_peticion(self):
		self.publicar()
		anterior = frappe.local.lang
		try:
			frappe.local.lang = "es"
			self.assertIn('<html lang="es"', self.html(f"/transportista/{SLUG}/landing"))
			frappe.local.lang = "en"
			self.assertIn('<html lang="en"', self.html(f"/transportista/{SLUG}/landing"))
		finally:
			frappe.local.lang = anterior

	def test_css_cabecera_fija_y_banda_del_hero(self):
		css = self.css()
		self.assertRegex(css, r"body\.lp-body \{[^}]*height: auto;[^}]*min-height: 100vh;")  # undoes Frappe's body height 100%
		self.assertRegex(css, r"@media \(min-width: 768px\) and \(max-width: 1023\.98px\) \{ \.lp \{ --lp-sticky: \d+px; \} \}")
		self.assertIn(".lp-hero:not(.lp-hero--imagen) { min-height: 0; }", css)


class TestLandingP6Correcciones(BaseLanding):
	"""P6 findings (instructions-26122615): F-P6-1 the mobile menu is closed from the first paint and still usable
	without scripts; F-P6-2 the footer version label keeps the credit colour without opacity."""

	def js(self):
		return open(frappe.get_app_path("enfa_marketplace", "public", "js", "landing.bundle.js"), encoding="utf-8").read()

	def test_f_p6_1_menu_cerrado_desde_el_primer_pintado_y_alternativa_sin_script(self):
		"""Below 768 px the stylesheet hides the list itself, so the script has nothing to close on load and the header
		keeps its first-paint height (the old open-then-closed start shifted the page: CLS .29 / .35); the toggle opens
		it with lp-header__nav--abierto; a <noscript> style parsed before the list shows it and hides the toggle when
		scripts are off, so the menu stays usable."""
		css = self.css()
		self.assertRegex(css, r"\.lp-header__nav \{[^}]*display: none;[^}]*\}")
		self.assertIn(".lp-header__nav--abierto { display: block; }", css)
		self.assertNotIn("lp-header__nav--cerrado", css)
		escritorio = re.search(r"@media \(min-width: 768px\) \{\n(.*?)\n\}", css, re.S).group(1)
		self.assertIn(".lp-header__toggle { display: none; }", escritorio)
		self.assertIn(".lp-header__nav { display: block; flex-basis: auto; }", escritorio)
		js = self.js()
		self.assertNotIn("lp-header__nav--cerrado", js)
		self.assertIn('nav.classList.toggle("lp-header__nav--abierto", abierto);', js)
		# the only calls that close the menu answer a menu link, Escape or a click outside: none at start-up
		resto = js.split("var abrir = function (abierto) {", 1)[1]
		despues = resto.split("};", 1)[1]
		self.assertNotIn("abrir(", despues.split('toggle.addEventListener("click"', 1)[0])
		self.assertEqual(despues.count("abrir(false)"), 3)
		self.publicar()
		sin_script = "<noscript><style>.lp-header__nav { display: block; } .lp-header__toggle { display: none; }</style></noscript>"
		for ruta in (f"/transportista/{SLUG}/landing", "/inicio"):
			cabecera = re.search(r"<header.*?</header>", self.html(ruta), re.S).group(0)
			self.assertIn('<nav class="lp-header__nav" id="lp-nav"', cabecera)
			self.assertNotIn("lp-header__nav--abierto", cabecera)
			self.assertIn('aria-expanded="false"', cabecera)
			self.assertIn(sin_script, cabecera)
			self.assertLess(cabecera.index(sin_script), cabecera.index('<nav class="lp-header__nav"'))

	def test_f_p6_2_contraste_de_la_etiqueta_de_version_del_pie(self):
		"""The version label takes the credit colour at full opacity: --lp-muted (ink 72 % over the page background)
		on the footer's --lp-soft (background 90 % over the ink) is 5.06:1 on the ENFA palette; the old opacity .7
		blended it down to 2.81:1 (Lighthouse, P6)."""
		css = self.css()
		regla = re.search(r"\.lp-footer__version \{([^}]*)\}", css)
		self.assertIsNotNone(regla)
		self.assertNotIn("opacity", regla.group(1))
		pie_css = css.split("/* 11 footer */", 1)[1].split("/* 12 floating WhatsApp */", 1)[0]
		self.assertNotIn("opacity", re.sub(r"/\*.*?\*/", "", pie_css, flags=re.S))  # no opacity declaration in the footer block
		apagado = mezclar(colores.ENFA["texto"], colores.ENFA["fondo"], 72)
		suave = mezclar(colores.ENFA["fondo"], colores.ENFA["texto"], 90)
		self.assertEqual((apagado, suave), ("#5F6265", "#E9E9EA"))
		self.assertGreaterEqual(colores.contraste(apagado, suave), colores.MIN_CONTRASTE)
		self.assertLess(colores.contraste(mezclar(apagado, suave, 70), suave), colores.MIN_CONTRASTE)
		self.publicar(version=3)
		pie = re.search(r"<footer.*?</footer>", self.html(f"/transportista/{SLUG}/landing"), re.S).group(0)
		self.assertIn('<span class="lp-footer__version" data-version="3">v3</span>', pie)
