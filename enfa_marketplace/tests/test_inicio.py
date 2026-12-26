# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P5 (spec 5.2, 5.4, 5.5, 10, 11, 12.1; decisions OD-1 (a), N10, Q10; instructions-26122607): the platform
home /inicio — structure and home_page, services (seed and the two blocks), hero and header, figures (minimums, demo
exclusion, cache, no money), trust (hidden until a verified public carrier), featured carriers, clients and the
success story with consent, media and footer items, SEO / noindex / JSON-LD, the lead form without slug, autoescape,
and the hero CTA contrast fix folded into P5.

Every test rolls back to the BaseV5 savepoint (the patch's commits are stubbed). Runs on a site with allow_tests
(enfa-fresh), never on enfa-test."""

import re
from collections import Counter
from unittest.mock import patch

import frappe

from enfa_marketplace.landing import colores, inicio
from enfa_marketplace.patches.v1_5 import plataforma_inicio
from enfa_marketplace.tests.test_landing import DOMINIO, DUENO, BaseLanding, snapshot
from enfa_marketplace.tests.test_public_api import SLUG

PALABRAS_PROHIBIDAS = re.compile(r"garantiz|certificad|asegurad", re.I)
SLUG_T2 = "otro-transportista-zz"
PNG_URL = "/files/inicio-zz.png"


class TestInicio(BaseLanding):
	def setUp(self):
		super().setUp()
		inicio.limpiar_cache_cifras()
		frappe.db.set_single_value(
			"Landing Plataforma",
			{"titulo_hero": None, "subtitulo_hero": None, "imagen_hero": None, "quienes_somos": None, "whatsapp_asesor": None,
			 "razon_social": None, "domicilio_publico": None, "confianza_titulo": None, "confianza_texto": None,
			 "caso_exito_texto": None, "caso_exito_consentimiento": 0, "mostrar_cifras": 1, "min_transportistas": 10,
			 "min_viajes": 50, "min_estados": 5, "max_destacados": 6},
		)

	# --- helpers -------------------------------------------------------------------------------------------------

	def inicio(self, usuario="Guest", base_url=None):
		return self.html("/inicio", usuario, base_url)

	def single(self):
		return frappe.get_single("Landing Plataforma")

	def set_single(self, **valores):
		frappe.db.set_single_value("Landing Plataforma", valores)
		inicio.limpiar_cache_cifras()

	def publico(self, supplier, slug, **campos):
		"""A second public, published carrier (its page from BaseLanding.publicar)."""
		frappe.db.set_value("Supplier", supplier, {"custom_slug": slug, "custom_public_enabled": 1, **campos})
		if not frappe.db.exists("Pagina Transportista", supplier):
			self.publicar(supplier=supplier)
		inicio.limpiar_cache_cifras()

	def nuevo_supplier(self, nombre, slug=None, publicar=True, unidades=0):
		"""A carrier of its own (the suite's fixtures carry the "TEST" prefix, which Q10 excludes on purpose)."""
		sup = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": nombre, "supplier_group": frappe.db.get_value("Supplier", self.t1, "supplier_group")}
		).insert(ignore_permissions=True)
		if slug:
			self.publico(sup.name, slug) if publicar else frappe.db.set_value("Supplier", sup.name, {"custom_slug": slug, "custom_public_enabled": 1})
		for n in range(unidades):
			frappe.get_doc(
				{"doctype": "Vehicle", "license_plate": f"ZZ-{frappe.generate_hash(length=5)}-{n}", "make": "K", "model": "T", "last_odometer": 0,
				 "fuel_type": "Diesel", "uom": "Nos" if frappe.db.exists("UOM", "Nos") else "Unit", "custom_transportista": sup.name}
			).insert(ignore_permissions=True)
		return sup.name

	def cobertura(self, supplier, *estados):
		sup = frappe.get_doc("Supplier", supplier)
		for estado in estados:
			sup.append("custom_cobertura", {"estado": estado, "ciudad": ""})
		sup.save(ignore_permissions=True)
		inicio.limpiar_cache_cifras()

	def viaje(self, status, transportista=None):
		v = self.crear_viaje()
		frappe.db.set_value("Viaje", v.name, {"status": status, "transportista": transportista}, update_modified=False)
		inicio.limpiar_cache_cifras()
		return v.name

	def seccion(self, html, id_):
		m = re.search(rf'<section class="[^"]*" id="{id_}".*?</section>', html, re.S)
		return m.group(0) if m else ""

	# --- tests ---------------------------------------------------------------------------------------------------

	def test_inicio_200_estructura_y_home_page(self):
		"""/inicio renders for guests and signed-in users with one h1 and landmarks, the lead form without slug, the
		steps; the P5 patch sets home_page = inicio only when empty or login, idempotently; "/" then is the home."""
		html = self.inicio()
		self.assertEqual(html.count("<h1"), 1)
		for marca in ("<header", "<main", "<footer", "<nav", 'id="inicio"', 'id="contacto"', 'id="lp-form"', 'name="slug" value=""',
		              'action="/api/method/enfa_marketplace.api.landing.registrar_contacto"', 'id="como-funciona"', 'aria-live="polite"',
		              'href="/cotizar-flete"', 'href="/viajes-abiertos"', "Publicar carga", "Ir al portal de cargas", "ENFA Marketplace"):
			self.assertIn(marca, html, marca)
		self.assertEqual(html.count('class="lp-paso"'), 3)  # the three seeded steps
		self.assertNotIn("/private/files/", html)
		self.dueno()
		self.assertIn('id="inicio"', self.inicio(usuario=DUENO))
		# home_page: empty (enfa-fresh) → inicio; a second run changes nothing; "/" renders the home, not the login form
		frappe.db.set_single_value("Website Settings", "home_page", "")
		with patch.object(frappe.db, "commit"):
			self.assertTrue(plataforma_inicio.set_home_page())
			self.assertFalse(plataforma_inicio.set_home_page())
		self.assertEqual(frappe.db.get_single_value("Website Settings", "home_page"), "inicio")
		raiz = self.html("/")
		self.assertIn('id="lp-hero-titulo"', raiz)
		self.assertNotIn("for-login", raiz)
		# "login" (Frappe's default) is replaced too; anything else the owner chose is kept
		frappe.db.set_single_value("Website Settings", "home_page", "login")
		frappe.cache.delete_value("home_page")
		with patch.object(frappe.db, "commit"):
			self.assertTrue(plataforma_inicio.set_home_page())
		frappe.db.set_single_value("Website Settings", "home_page", "cotizar-flete")
		frappe.cache.delete_value("home_page")
		with patch.object(frappe.db, "commit"):
			self.assertFalse(plataforma_inicio.set_home_page())
		self.assertEqual(frappe.db.get_single_value("Website Settings", "home_page"), "cotizar-flete")

	def test_servicios_semilla_y_dos_bloques(self):
		"""The P5 seed fills the two service blocks only when the table is empty (existing features only); the home
		shows the blocks that have active rows, drops unsafe destinations and never overwrites the owner's rows."""
		lp = self.single()
		lp.set("servicios", [])
		lp.save(ignore_permissions=True)
		self.assertNotIn('id="servicios"', self.inicio())
		with patch.object(frappe.db, "commit"):
			self.assertTrue(plataforma_inicio.seed_servicios())
			self.assertFalse(plataforma_inicio.seed_servicios())
		lp = self.single()
		self.assertEqual(Counter(r.publico for r in lp.servicios), {"Quien envía carga": 3, "Transportistas": 3})
		self.assertTrue(all(r.activo and r.icono in inicio.ICONOS and r.destino for r in lp.servicios))
		html = self.inicio()
		bloque = self.seccion(html, "servicios")
		for marca in ("Para quien envía carga", "Para transportistas", "Cotiza tu flete al instante", "Portal de cargas abiertas", 'href="/viajes-abiertos"', 'href="/cotizar-flete"'):
			self.assertIn(marca, bloque, marca)
		self.assertEqual(bloque.count('class="lp-servicio"'), 6)
		# an inactive row disappears, an unsafe destination loses its link, the seed leaves the owner's rows alone
		lp.servicios[0].activo = 0
		lp.servicios[1].destino = "javascript:alert(1)"
		lp.servicios[1].titulo = "Enlace raro ZZ"
		lp.save(ignore_permissions=True)
		bloque = self.seccion(self.inicio(), "servicios")
		self.assertNotIn("Cotiza tu flete al instante", bloque)
		self.assertIn("Enlace raro ZZ", bloque)
		self.assertNotIn("javascript:", bloque)
		with patch.object(frappe.db, "commit"):
			self.assertFalse(plataforma_inicio.seed_servicios())
		self.assertEqual(self.single().servicios[1].titulo, "Enlace raro ZZ")
		# only the shipper block when every carrier row is inactive
		lp = self.single()
		for r in lp.servicios:
			if r.publico == "Transportistas":
				r.activo = 0
		lp.save(ignore_permissions=True)
		bloque = self.seccion(self.inicio(), "servicios")
		self.assertIn("Para quien envía carga", bloque)
		self.assertNotIn("Para transportistas", bloque)

	def test_hero_ctas_y_cabecera(self):
		"""Hero texts and CTA labels from the single (defaults otherwise) with fixed destinations; only a public image
		renders; the header shows the platform brand and the Plataforma / Ambas menu rows, never Transportista-only."""
		self.set_single(titulo_hero="Título ZZ <b>x</b>", subtitulo_hero="Sub ZZ", cta_primario_texto="Publica ya ZZ", cta_secundario_texto="Ver cargas ZZ", imagen_hero="/private/files/secreto-zz.png")
		html = self.inicio()
		hero = self.seccion(html, "inicio")
		self.assertIn("Título ZZ &lt;b&gt;x&lt;/b&gt;", hero)
		self.assertNotIn("<b>x</b>", hero)
		self.assertIn('class="lp-btn lp-btn--primary" href="/cotizar-flete">Publica ya ZZ<', hero)
		self.assertIn('class="lp-btn lp-btn--secondary" href="/viajes-abiertos">Ver cargas ZZ<', hero)
		self.assertNotIn("secreto-zz", html)
		self.assertNotIn("lp-hero--imagen", hero)
		self.set_single(imagen_hero=PNG_URL, titulo_hero=None, cta_primario_texto=None, cta_secundario_texto=None)
		hero = self.seccion(self.inicio(), "inicio")
		self.assertIn(f'src="{PNG_URL}"', hero)
		self.assertIn("lp-hero--imagen", hero)
		self.assertIn(inicio.TITULO_DEFAULT, hero)
		self.assertIn(">Publicar carga<", hero)
		self.assertIn(">Ir al portal de cargas<", hero)
		# header: brand text (no website logo on the test site), platform CTA, menu rows by visible_en
		lp = self.single()
		lp.append("menu", {"etiqueta": "Solo transportista ZZ", "tipo": "Ancla", "destino": "#x", "visible_en": "Transportista", "orden": 9, "activo": 1})
		lp.append("menu", {"etiqueta": "Solo plataforma ZZ", "tipo": "Ruta", "destino": "/viajes-abiertos", "visible_en": "Plataforma", "orden": 8, "activo": 1})
		lp.append("menu", {"etiqueta": "Externo ZZ", "tipo": "URL", "destino": "http://inseguro.example", "visible_en": "Ambas", "orden": 10, "activo": 1})
		lp.save(ignore_permissions=True)
		html = self.inicio()
		cabecera = re.search(r"<header.*?</header>", html, re.S).group(0)
		self.assertIn("ENFA Marketplace", cabecera)
		self.assertIn("Solo plataforma ZZ", cabecera)
		self.assertNotIn("Solo transportista ZZ", cabecera)
		self.assertNotIn("Externo ZZ", cabecera)  # http is not a safe destination
		self.assertIn('href="/cotizar-flete">Cotizar<', cabecera)

	def test_cifras_minimos_demo_y_cache(self):
		"""Spec 5.4 / Q10: figures are computed, hide below their minimums (section hidden when none qualifies or
		mostrar_cifras is off), exclude demo / test carriers and their trips, dedupe states by normalized spelling,
		show no money and live one hour in the cache."""
		self.publicar()  # t1 (BasePublico, a "TEST" fixture): public and published, excluded by Q10 like any test record
		uno = self.nuevo_supplier("Fletes Uno ZZ", "fletes-uno-zz")
		dos = self.nuevo_supplier("Fletes Dos ZZ", "fletes-dos-zz")
		demo = self.nuevo_supplier("Transportes Demo ZZ", "demo-zz")
		prueba = self.nuevo_supplier("Fletes del Norte ZZ", "transportes-demo")  # the demo slug itself
		self.assertTrue(inicio.es_demo("Transportes Demo", None) and inicio.es_demo("Acme", "transportes-demo") and inicio.es_demo("Fletes TEST SA", "fletes"))
		self.assertTrue(inicio.es_demo("Fletes Norte", "fletes-norte", "TEST V5 Transp 1"))  # the document name counts too
		self.assertFalse(inicio.es_demo("Fletes Norte", "fletes-norte", "Fletes Norte"))
		self.cobertura(uno, "Nuevo León", "nuevo leon ", "Jalisco")
		self.cobertura(dos, "Querétaro")
		self.cobertura(demo, "Yucatán")
		self.cobertura(self.t1, "Chiapas")  # a test fixture's state never counts
		self.viaje("Entregado", uno)
		self.viaje("Cerrado", dos)
		self.viaje("Entregado", demo)
		self.viaje("Entregado", prueba)
		self.viaje("Entregado", self.t1)
		self.viaje("Abierto", uno)
		self.viaje("Entregado", None)  # a platform trip without a carrier counts
		self.assertEqual(inicio.calcular_cifras(), {"transportistas": 2, "viajes": 3, "estados": 3})
		self.assertEqual(sorted(f.name for f in inicio.transportistas_activos()), sorted([uno, dos]))
		# below the defaults (10 / 50 / 5) nothing qualifies: no section at all
		self.assertNotIn('id="cifras"', self.inicio())
		self.set_single(min_transportistas=2, min_viajes=3, min_estados=3)
		seccion = self.seccion(self.inicio(), "cifras")
		self.assertTrue(seccion)
		for clave, valor in (("transportistas", 2), ("viajes", 3), ("estados", 3)):
			self.assertIn(f'data-cifra="{clave}"><span class="lp-cifra__valor">{valor}</span>', seccion, clave)
		self.assertNotIn("$", seccion)
		self.assertNotIn("MXN", seccion)
		# each figure hides on its own minimum
		self.set_single(min_viajes=4)
		seccion = self.seccion(self.inicio(), "cifras")
		self.assertNotIn('data-cifra="viajes"', seccion)
		self.assertIn('data-cifra="transportistas"', seccion)
		# the switch hides everything
		self.set_single(mostrar_cifras=0)
		self.assertNotIn('id="cifras"', self.inicio())
		self.set_single(mostrar_cifras=1, min_viajes=3)
		# one-hour cache: a new completed trip shows only after the cache is dropped
		self.assertIn('data-cifra="viajes"><span class="lp-cifra__valor">3<', self.inicio())
		v = self.crear_viaje()
		frappe.db.set_value("Viaje", v.name, {"status": "Entregado", "transportista": uno}, update_modified=False)
		self.assertIn('data-cifra="viajes"><span class="lp-cifra__valor">3<', self.inicio())
		inicio.limpiar_cache_cifras()
		self.assertIn('data-cifra="viajes"><span class="lp-cifra__valor">4<', self.inicio())
		# a disabled carrier is not active
		frappe.db.set_value("Supplier", dos, "disabled", 1)
		inicio.limpiar_cache_cifras()
		self.assertEqual(inicio.calcular_cifras()["transportistas"], 1)

	def test_confianza_oculta_hasta_un_verificado(self):
		"""Spec 3.8: the trust section appears only once a public, published, non-demo carrier is Verificado; its
		copy promises nothing; the single's own title and text replace the defaults."""
		self.publicar()
		uno = self.nuevo_supplier("Fletes Uno ZZ", "fletes-uno-zz")
		self.assertNotIn('id="confianza"', self.inicio())
		frappe.db.set_value("Supplier", self.t1, "custom_verificacion_estado", "Verificado")  # a test fixture: excluded
		self.assertNotIn('id="confianza"', self.inicio())
		frappe.db.set_value("Supplier", uno, "custom_verificacion_estado", "Verificado")
		seccion = self.seccion(self.inicio(), "confianza")
		self.assertIn(inicio.CONFIANZA_TITULO_DEFAULT, seccion)
		self.assertIn("RFC", seccion)
		self.assertIn("SICT", seccion)
		self.assertIsNone(PALABRAS_PROHIBIDAS.search(seccion), PALABRAS_PROHIBIDAS.search(seccion))
		self.set_single(confianza_titulo="Revisión ZZ", confianza_texto="Texto confianza ZZ")
		seccion = self.seccion(self.inicio(), "confianza")
		self.assertIn("Revisión ZZ", seccion)
		self.assertIn("Texto confianza ZZ", seccion)
		# a verified demo carrier or a verified carrier without a published page does not unlock it
		frappe.db.set_value("Supplier", uno, "custom_verificacion_estado", "Sin verificar")
		demo = self.nuevo_supplier("Transportes Demo ZZ", "demo-zz")
		frappe.db.set_value("Supplier", demo, "custom_verificacion_estado", "Verificado")
		dos = self.nuevo_supplier("Fletes Dos ZZ", "fletes-dos-zz", publicar=False)
		frappe.db.set_value("Supplier", dos, "custom_verificacion_estado", "Verificado")
		self.assertNotIn('id="confianza"', self.inicio())
		self.publicar(supplier=dos)
		self.assertIn('id="confianza"', self.inicio())

	def test_destacados(self):
		"""Featured carriers: custom_destacado + public + enabled + published, up to max_destacados; each card shows
		name, units, coverage states and the landing link; only a public logo renders."""
		self.publicar()  # the test fixture t1 is a featured candidate too: featured is the staff's explicit flag (no demo filter)
		self.assertNotIn('id="transportistas"', self.inicio())
		frappe.db.set_value("Supplier", self.t1, {"custom_destacado": 1, "custom_logo": PNG_URL})
		self.cobertura(self.t1, "Nuevo León", "Jalisco")
		seccion = self.seccion(self.inicio(), "transportistas")
		self.assertIn(frappe.db.get_value("Supplier", self.t1, "supplier_name"), seccion)
		self.assertIn(f'href="/transportista/{SLUG}/landing"', seccion)
		self.assertIn(f'src="{PNG_URL}"', seccion)
		self.assertIn(">1 unidad<", seccion)  # BaseV5 gives t1 one vehicle
		self.assertIn("Nuevo León · Jalisco", seccion)
		self.assertEqual(seccion.count('class="lp-destacado"'), 1)
		# a second carrier featured without a published page: absent; published: present (2 units); the cap applies;
		# a private logo gives the initial
		dos = self.nuevo_supplier("Fletes Dos ZZ", SLUG_T2, publicar=False, unidades=2)
		frappe.db.set_value("Supplier", dos, {"custom_destacado": 1, "custom_logo": "/private/files/logo-zz.png"})
		self.assertEqual(self.seccion(self.inicio(), "transportistas").count('class="lp-destacado"'), 1)
		self.publicar(supplier=dos)
		seccion = self.seccion(self.inicio(), "transportistas")
		self.assertEqual(seccion.count('class="lp-destacado"'), 2)
		self.assertIn(">2 unidades<", seccion)
		self.assertNotIn("/private/files/", seccion)
		self.assertIn('class="lp-destacado__inicial"', seccion)
		self.set_single(max_destacados=1)
		self.assertEqual(self.seccion(self.inicio(), "transportistas").count('class="lp-destacado"'), 1)
		# not featured or disabled: absent
		self.set_single(max_destacados=6)
		frappe.db.set_value("Supplier", dos, "custom_destacado", 0)
		frappe.db.set_value("Supplier", self.t1, "disabled", 1)
		self.assertNotIn('id="transportistas"', self.inicio())

	def test_clientes_consentimiento_y_caso_exito(self):
		"""N10: client logos only with consentimiento = 1; the success story only with its own consent and a text."""
		self.assertNotIn('id="clientes"', self.inicio())
		lp = self.single()
		si = lp.append("clientes", {"nombre": "Cliente Sí ZZ", "logo": PNG_URL, "consentimiento": 1})
		no = lp.append("clientes", {"nombre": "Cliente No ZZ", "logo": PNG_URL, "consentimiento": 1})
		lp.caso_exito_titulo = "Caso ZZ"
		lp.caso_exito_texto = "Texto del caso ZZ"
		lp.caso_exito_autor = "Autor ZZ"
		lp.caso_exito_empresa = "Empresa ZZ"
		lp.caso_exito_consentimiento = 0
		lp.save(ignore_permissions=True)
		frappe.db.set_value("Cliente Pagina Transportista", no.name, "consentimiento", 0)
		seccion = self.seccion(self.inicio(), "clientes")
		self.assertIn("Cliente Sí ZZ", seccion)
		self.assertNotIn("Cliente No ZZ", seccion)
		self.assertNotIn("Texto del caso ZZ", seccion)
		self.set_single(caso_exito_consentimiento=1)
		seccion = self.seccion(self.inicio(), "clientes")
		self.assertIn("Texto del caso ZZ", seccion)
		self.assertIn("Autor ZZ · Empresa ZZ", seccion)
		self.set_single(caso_exito_texto="")
		self.assertNotIn("Caso ZZ", self.seccion(self.inicio(), "clientes"))
		frappe.db.set_value("Cliente Pagina Transportista", si.name, "consentimiento", 0)
		self.assertNotIn('id="clientes"', self.inicio())

	def test_medios_y_pie(self):
		"""Spec 5.5: media only with rows (links https only); footer items render only when set — WhatsApp through
		normalizar_whatsapp (invalid → hidden), social links https only, razon_social, domicilio, year; the floating
		WhatsApp button follows the advisor number."""
		html = self.inicio()
		pie = re.search(r"<footer.*?</footer>", html, re.S).group(0)
		self.assertNotIn('id="medios"', html)
		self.assertNotIn("lp-footer__legal", pie)
		self.assertNotIn("lp-footer__redes", pie)
		self.assertNotIn('class="lp lp-wa"', html)
		self.assertIn(f"© {frappe.utils.getdate().year}", pie)
		self.assertIn('href="#inicio"', pie)
		if frappe.db.exists("Web Page", {"route": "privacidad", "published": 1}):
			self.assertIn('href="/privacidad"', pie)
		# an invalid advisor number is hidden; a valid one gives the footer link and the floating button
		self.set_single(whatsapp_asesor="12345")
		html = self.inicio()
		self.assertNotIn('class="lp lp-wa"', html)
		self.assertNotIn("12345", re.search(r"<footer.*?</footer>", html, re.S).group(0))
		self.set_single(whatsapp_asesor="+52 1 55 1234 5678")
		html = self.inicio()
		self.assertIn('class="lp lp-wa"', html)
		self.assertIn("+5215512345678", html)
		self.assertIn("api.whatsapp.com/send/?phone=5215512345678", html)
		# social links: https only (the single refuses http at save; the renderer filters too); legal lines only when
		# set; media rows (https links only, a title without a safe link stays plain text)
		lp = self.single()
		lp.append("redes", {"red": "Facebook", "url": "http://facebook.com/enfa-zz"})
		self.assertRaises(frappe.ValidationError, lp.save, ignore_permissions=True)
		frappe.local.message_log = []
		self.assertEqual(inicio.redes(frappe._dict(redes=[frappe._dict(red="Facebook", url="http://facebook.com/x"), frappe._dict(red="Otra", url="https://x.example")])), [])
		self.assertEqual(inicio.menciones(frappe._dict(menciones=[frappe._dict(medio="Radio ZZ", titulo="Entrevista ZZ", url="http://radio.example/x", fecha=None)]))[0]["url"], "")
		lp = self.single()
		lp.append("redes", {"red": "Instagram", "url": "https://instagram.com/enfa-zz"})
		lp.append("menciones", {"medio": "Diario ZZ", "titulo": "Nota ZZ", "url": "https://diario.example/nota-zz", "fecha": "2026-01-15"})
		lp.append("menciones", {"medio": "Radio ZZ", "titulo": "Entrevista ZZ"})
		lp.razon_social = "Kordinia SA de CV ZZ"
		lp.domicilio_publico = "Calle Uno 123, Monterrey ZZ"
		lp.save(ignore_permissions=True)
		html = self.inicio()
		pie = re.search(r"<footer.*?</footer>", html, re.S).group(0)
		self.assertIn('href="https://instagram.com/enfa-zz"', pie)
		self.assertNotIn("facebook.com", pie)
		self.assertIn("Kordinia SA de CV ZZ", pie)
		self.assertIn("Calle Uno 123, Monterrey ZZ", pie)
		medios = self.seccion(html, "medios")
		self.assertIn('href="https://diario.example/nota-zz"', medios)
		self.assertIn("<span>Entrevista ZZ</span>", medios)
		self.assertIn("2026", medios)

	def test_seo_noindex_y_json_ld(self):
		"""Spec 10 / 11: canonical on the production domain, noindex off it (TEST), OG tags, Organization JSON-LD
		with the footer data, serialized so no user text can close the script."""
		lp = self.single()
		lp.append("redes", {"red": "LinkedIn", "url": "https://linkedin.com/company/enfa-zz"})
		lp.save(ignore_permissions=True)
		# written after the save: a Desk save sanitizes HTML out of Data fields, and the renderer must stand on its own
		self.set_single(titulo_hero="Inicio </script><script>alert(1)</script> ZZ", razon_social="Kordinia </script><script>alert(1)</script> ZZ")
		html = self.inicio()
		self.assertIn(f'<link rel="canonical" href="https://{DOMINIO}/">', html)
		self.assertIn('content="noindex, nofollow"', html)
		self.assertIn(f'content="https://{DOMINIO}/"', html)  # og:url
		self.assertIn('"@type": "Organization"', html)
		self.assertIn('"name": "Kordinia \\u003c/script\\u003e\\u003cscript\\u003ealert(1)\\u003c/script\\u003e ZZ"', html)  # JSON-LD pre-escaped
		self.assertIn('"sameAs": ["https://linkedin.com/company/enfa-zz"]', html)
		self.assertNotIn("</script><script>alert(1)</script> ZZ", html)  # nowhere raw: title, meta, h1, footer
		self.assertIn("Inicio &lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt; ZZ", html)
		self.assertIn("Kordinia &lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt; ZZ", html)
		# on the production host the page is indexable
		indexable = self.html("/inicio", base_url=f"https://{DOMINIO}")
		self.assertNotIn("noindex", indexable)
		self.assertIn(f'<link rel="canonical" href="https://{DOMINIO}/">', indexable)

	def test_contraste_cta_hero_sin_imagen(self):
		"""P5 fold-in: on a hero without image the primary and secondary CTAs take the page background with the ink
		text (a pair landing.colores validates at 4.5:1), so a button never disappears into a band of its own color
		(orange on orange on the legacy palette); the carrier landing and the home render that case."""
		css = self.css()
		regla = re.search(r"\.lp-hero:not\(\.lp-hero--imagen\) \.lp-btn--primary, \.lp-hero:not\(\.lp-hero--imagen\) \.lp-btn--secondary \{([^}]*)\}", css)
		self.assertIsNotNone(regla)
		self.assertIn("background: var(--bg)", regla.group(1))
		self.assertIn("color: var(--ink)", regla.group(1))
		self.assertIn("border-color: var(--bg)", regla.group(1))
		self.assertIn(".lp-hero:not(.lp-hero--imagen) .lp-btn--primary:hover", css)
		self.assertGreaterEqual(colores.contraste(colores.ENFA["texto"], colores.ENFA["fondo"]), colores.MIN_CONTRASTE)
		self.assertLess(colores.contraste("#f97316", "#f97316"), 1.01)  # the legacy failure: band and button alike
		# the carrier landing without a hero image: the band has no image class and carries the primary button
		self.publicar(snap=snapshot(imagen_hero=""))
		landing = self.html(f"/transportista/{SLUG}/landing")
		hero = self.seccion(landing, "inicio")
		self.assertTrue(hero.startswith('<section class="lp-hero" id="inicio"'), hero[:80])
		self.assertIn('class="lp-btn lp-btn--primary"', hero)
		# the home without image: same band, both CTAs inside it
		hero = self.seccion(self.inicio(), "inicio")
		self.assertTrue(hero.startswith('<section class="lp-hero" id="inicio"'), hero[:80])
		self.assertIn("lp-btn--primary", hero)
		self.assertIn("lp-btn--secondary", hero)

	def test_quienes_somos_formulario_y_autoescape(self):
		"""The platform text renders only when set and escaped; Jinja-looking text stays literal; the lead form on the
		home carries no slug (a platform submission for registrar_contacto)."""
		self.assertNotIn('id="quienes-somos"', self.inicio())
		self.set_single(quienes_somos="Somos ENFA ZZ {{7*7}} <img src=x onerror=alert(1)>")
		html = self.inicio()
		seccion = self.seccion(html, "quienes-somos")
		self.assertIn("Somos ENFA ZZ {{7*7}} &lt;img src=x onerror=alert(1)&gt;", seccion)
		self.assertNotIn("<img src=x", seccion)
		self.assertNotIn("49", seccion)
		from enfa_marketplace.api import landing as api_landing

		self.assertIsNone(api_landing._slug(""))
		self.assertIsNone(api_landing._slug(None))
		self.assertIn('<input type="hidden" name="slug" value="">', html)
