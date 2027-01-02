# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2C (instructions-27010101): Cotizaciones Abiertas (the carrier's own open quotes, the
two channels, the channel tag and its derivation rule, the Pro key and the feature flag of the WhatsApp channel, the
"Cotizar" action that only bids), the live block on /admin, and the carries (the slug through the bid form and its
return page, the per-carrier fee list, the fee preview on a broken trip id, the WhatsApp note); the 2E carries 4a / 4b and, after
the PR #25 review (instructions-27010201), the bid answered late that must never touch the next quote's form. Every test rolls back."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from unittest.mock import patch

import frappe
from frappe.utils import add_days, add_to_date, flt, now_datetime, today

from enfa_marketplace import cotizaciones as modelo
from enfa_marketplace import fletes as modelo_fletes
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace import portal
from enfa_marketplace.api import cotizaciones as api
from enfa_marketplace.api import public
from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.test_cotizacion_flete import _doc
from enfa_marketplace.enfa_marketplace.web_form.cotizar_viaje import cotizar_viaje as web_form_module
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2
from enfa_marketplace.tests.test_panel_datos import SLUG_T2
from enfa_marketplace.tests.test_panel_fletes import ROTO, BaseFletes
from enfa_marketplace.tests.test_public_api import SLUG
from enfa_marketplace.tests.test_whatsapp_api import TEL_CLIENTE

MARCA_SCRIPT = "// Cotizaciones Abiertas (Phase 2C"
MARCA_FORM = "Cotizar Viaje web form: the folder script"
STOCK = ("web-sidebar", "sidebar-item", 'href="/rfq"', 'href="/supplier-quotations"', 'href="/purchase-orders"', 'href="/purchase-invoices"')


class BaseCotizaciones(BaseFletes):
	def setUp(self):
		super().setUp()
		self.ruta_admin = f"/transportista/{SLUG}/admin"

	# --- helpers -----------------------------------------------------------------------------------------------
	def cotizacion(self, slug=SLUG, origen_publico=None, publicar=False, estado=None, **kw):
		"""A submitted quote request (Enviada) of the test customer with a public folio: `slug` ties it to a carrier's
		cotizador / page, `origen_publico` is the channel stamp (None: an unstamped row, as before the stamp existed),
		`publicar` opens its trip for bids (Viaje Abierto), `estado` forces a later state."""
		valores = {
			"cliente": self.cliente, "origen": "Saltillo, Coah.", "destino": "Monterrey, NL", "tipo_de_unidad": self.unidad,
			"tarifas_manuales": 1, "fecha_viaje": add_days(today(), 4), "vigencia_hasta": add_days(today(), 7),
			"custom_transportista_slug": slug, "custom_origen_publico": origen_publico,
			"custom_folio_publico": f"ZZC-{frappe.generate_hash(length=6).upper()}",
		}
		valores.update(kw)
		cf = _doc(**valores)
		cf.flags.ignore_permissions = True
		cf.insert()
		cf.submit()
		if publicar:
			cf.publicar()
		if estado and estado != "Enviada":
			frappe.db.set_value("Cotizacion Flete", cf.name, "estado", estado)
		if origen_publico is None:
			# the shape of a row from before the stamp existed: the Select takes its default (Portal) on insert, so clear it
			frappe.db.set_value("Cotizacion Flete", cf.name, "custom_origen_publico", None, update_modified=False)
		return frappe.get_doc("Cotizacion Flete", cf.name)

	def resumen(self, supplier=None):
		return modelo.resumen(supplier or self.t1)

	def cotizar(self, usuario, viaje, tarifa, vehiculo=None, **kw):
		return self.como(usuario, api.cotizar, viaje, tarifa, vehiculo or self.v1, **kw)

	def seccion(self, html):
		"""The Cotizaciones Abiertas block of the page."""
		ini = html.rindex("<section", 0, html.index('id="cotizaciones"'))
		return html[ini : html.index("</section>", ini)]

	def script_de(self, html, marca):
		"""The inline <script> that holds `marca` (the page's own script, not Frappe's)."""
		inicio = html.rindex("<script>", 0, html.index(marca)) + len("<script>")
		return html[inicio : html.index("</script>", inicio)]

	def node(self):
		return shutil.which("node")

	def correr(self, node, arnes, script, entrada):
		"""node --check the script, then replay the harness on it; the harness output as a dict."""
		with tempfile.TemporaryDirectory() as carpeta:
			datos = os.path.join(carpeta, "entrada.json")
			with open(datos, "w") as f:
				json.dump(entrada, f, default=str)
			check = subprocess.run([node, "--check", script], capture_output=True, text=True, timeout=60)
			self.assertEqual(check.returncode, 0, check.stderr)
			r = subprocess.run([node, arnes, script, datos], capture_output=True, text=True, timeout=60)
		self.assertEqual(r.returncode, 0, r.stderr)
		return json.loads(r.stdout)


# ---------------------------------------------------------------- A. channel rule
class TestCanal(BaseCotizaciones):
	def test_regla_de_derivacion(self):
		self.assertEqual((modelo.canal("Widget", None), modelo.canal("Portal", SLUG), modelo.canal("WhatsApp", SLUG)), ("Widget", "Portal", "WhatsApp"))
		self.assertEqual((modelo.canal(None, SLUG), modelo.canal("", " x "), modelo.canal(None, None), modelo.canal("", ""), modelo.canal("Otro", "")), ("Widget", "Widget", "Portal", "Portal", "Portal"))
		self.assertEqual([modelo.etiqueta_canal(c) for c in ("Widget", "Portal", "WhatsApp")], ["Plugin", "Portal", "WhatsApp"])
		# a trip: its quote's stamped origin, else its own slug → Widget, else Portal
		con_quote = self.cotizacion(origen_publico="Portal", publicar=True)
		self.assertEqual(modelo.canal_de_viaje(con_quote.viaje), "Portal")
		self.assertEqual(modelo.canal_de_viaje(self.crear_viaje(transportista_slug=SLUG).name), "Widget")
		self.assertEqual(modelo.canal_de_viaje(self.crear_viaje().name), "Portal")
		self.assertIsNone(modelo.canal_de_viaje("ZZ-NO-EXISTE"))
		self.assertEqual([c["etiqueta"] for c in self.resumen()["canales"]], ["Plugin", "Portal"])

	def test_el_bot_estampa_whatsapp(self):
		cuerpo = {"origen": "Querétaro, Qro.", "destino": "Monterrey, N.L.", "tipo_de_unidad": self.unidad_con_costos(), "fecha": add_days(today(), 5)}
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=self.ruta(580)):
			status, r = self.llamar("cotizar_y_crear_viaje", TEL_CLIENTE, input=cuerpo)
		self.assertEqual(status, 200, r)
		cf = frappe.get_doc("Cotizacion Flete", r["cotizacion_flete"])
		self.assertEqual((cf.custom_origen_publico, cf.estado, cf.custom_transportista_slug or None), ("WhatsApp", "Enviada", None))
		self.assertEqual(modelo.canal_de_viaje(r["viaje"]), "WhatsApp")
		self.assertEqual(modelo.canal(cf.custom_origen_publico, cf.custom_transportista_slug), "WhatsApp")
		# a WhatsApp quote carries no carrier slug: it is nobody's Source A row
		self.assertNotIn(cf.name, [f.cotizacion for f in modelo.filas(self.t1)])


# ---------------------------------------------------------------- B. rows
class TestFilas(BaseCotizaciones):
	def test_propias_enviada_y_cotizada_mas_recientes_primero(self):
		recibida = self.cotizacion()  # Enviada, no trip yet
		publicada = self.cotizacion(publicar=True)  # Enviada, its trip open for bids
		cotizada = self.cotizacion(publicar=True)
		self.ofertar(cotizada.viaje, self.t2, self.v2, 18000)  # another carrier's bid: the quote is Cotizada
		ajena = self.cotizacion(slug=SLUG_T2, publicar=True)
		self.cotizacion(slug=None)
		self.cotizacion(publicar=True, estado="Aceptada")
		self.cotizacion(estado="Rechazada")
		self.cotizacion(estado="Expirada")
		_doc(cliente=self.cliente, origen="A", destino="B", tipo_de_unidad=self.unidad, tarifas_manuales=1, custom_transportista_slug=SLUG).insert()  # Borrador
		self.assertEqual(frappe.db.get_value("Cotizacion Flete", cotizada.name, "estado"), "Cotizada")
		r = self.resumen()
		self.assertEqual([f.cotizacion for f in r["filas"]], [cotizada.name, publicada.name, recibida.name])  # newest first
		self.assertEqual((r["total"], r["ultima"]["cotizacion"], r["truncado"], r["maximo"], r["estados"]), (3, cotizada.name, False, modelo.MAX_COTIZACIONES, ["Enviada", "Cotizada"]))
		por = {f.cotizacion: f for f in r["filas"]}
		self.assertEqual((por[recibida.name].estado, por[recibida.name].estado_etiqueta, por[recibida.name].viaje, por[recibida.name].accion), ("Enviada", "Recibida", None, None))
		self.assertEqual((por[publicada.name].estado, por[publicada.name].viaje, por[publicada.name].viaje_abierto, por[publicada.name].accion), ("Enviada", publicada.viaje, True, "cotizar"))
		self.assertEqual((por[cotizada.name].estado_etiqueta, por[cotizada.name].accion, por[cotizada.name].mi_cotizacion), ("Con ofertas", "cotizar", None))  # t2's bid is not mine
		self.assertTrue(por[recibida.name].folio.startswith("ZZC-") and por[recibida.name].fecha_txt and por[recibida.name].creado and por[publicada.name].cierre_txt)
		# the rows show the request, never the customer's price, cost or identity
		for f in r["filas"]:
			self.assertEqual((f.origen, f.destino), ("Saltillo, Coah.", "Monterrey, NL"))
			for ausente in ("precio_sugerido", "costo_total", "cliente", "precio_cliente", "costo_cotizado", "precio_cotizado"):
				self.assertNotIn(ausente, f, ausente)
		# the other carrier sees only its own; the API resolves the carrier like every endpoint (the slug for staff)
		self.assertEqual([f.cotizacion for f in modelo.filas(self.t2)], [ajena.name])
		self.assertEqual([f["cotizacion"] for f in self.como(USUARIO_T1, api.cotizaciones_abiertas)["filas"]], [cotizada.name, publicada.name, recibida.name])
		self.assertEqual(self.como("Administrator", api.cotizaciones_abiertas, SLUG_T2)["total"], 1)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api.cotizaciones_abiertas, SLUG)
		self.assertRaises(frappe.PermissionError, self.como, "Guest", api.cotizaciones_abiertas)
		self.assertIn("no válid", str(self.assert400(self.como, USUARIO_T1, api.cotizaciones_abiertas, ROTO)))

	def test_canal_por_fila_whatsapp_oculto_y_clave_pro(self):
		widget = self.cotizacion(origen_publico="Widget")
		portal_ = self.cotizacion(origen_publico="Portal")
		sin_origen = self.cotizacion()  # no stamp and a slug → Plugin
		wa = self.cotizacion(origen_publico="WhatsApp")
		# the Pro key, under the name the owner asked for: false on Gratis, true on Pro and Premium
		self.assertEqual(modelo.CLAVE_WHATSAPP, "whatsapp_cotizaciones")
		self.assertEqual([public.features_por_plan(p)["whatsapp_cotizaciones"] for p in ("Gratis", None, "Pro", "Premium")], [False, False, True, True])
		self.assertFalse(modelo.WHATSAPP_VISIBLE)  # the flag ships off: nobody sees the channel yet

		def etiquetas(supplier):
			return {f.cotizacion: f.canal_etiqueta for f in modelo.filas(supplier)}

		for plan in ("Gratis", "Pro", "Premium"):
			frappe.db.set_value("Supplier", self.t1, "custom_plan", plan)
			self.assertEqual(etiquetas(self.t1), {widget.name: "Plugin", portal_.name: "Portal", sin_origen.name: "Plugin"}, plan)
			r = self.resumen()
			self.assertEqual((r["whatsapp_visible"], [c["canal"] for c in r["canales"]], r["total"]), (False, ["Widget", "Portal"], 3), plan)
		# with the flag on the Pro key gates: Gratis still hides the row, Pro and Premium show it with its tag
		with patch.object(modelo, "WHATSAPP_VISIBLE", True):
			frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")
			self.assertNotIn(wa.name, etiquetas(self.t1))
			self.assertFalse(modelo.whatsapp_habilitado("Gratis"))
			for plan in ("Pro", "Premium"):
				frappe.db.set_value("Supplier", self.t1, "custom_plan", plan)
				self.assertEqual(etiquetas(self.t1)[wa.name], "WhatsApp", plan)
				r = self.resumen()
				self.assertEqual((r["whatsapp_visible"], [c["canal"] for c in r["canales"]], r["total"]), (True, ["Widget", "Portal", "WhatsApp"], 4), plan)
		# the page of the Free carrier: the tag per row and on the "Última" line, no WhatsApp row, no WhatsApp tag
		frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")
		sec = self.seccion(self.html(USUARIO_T1, self.ruta_admin))
		self.assertEqual((sec.count("ws-canal--widget"), sec.count("ws-canal--portal"), sec.count("ws-canal--whatsapp")), (2 + 1 + 1, 1 + 1, 0))  # rows + the Última line + the Canales header
		self.assertNotIn(f'data-cotizacion="{wa.name}"', sec)
		self.assertNotIn("WhatsApp", sec)
		self.assertIn(f'data-cotizacion="{sin_origen.name}"', sec)


# ---------------------------------------------------------------- C. the "Cotizar" action
class TestCotizar(BaseCotizaciones):
	def test_cotizar_crea_o_actualiza_la_oferta_y_nunca_acepta(self):
		q = self.cotizacion(publicar=True)
		viaje = q.viaje
		antes = frappe.db.count("Cotizacion Transportista")
		r = self.cotizar(USUARIO_T1, viaje, "15000", observaciones="Salida 6 am")
		self.assertEqual(frappe.db.count("Cotizacion Transportista"), antes + 1)
		cot = frappe.get_doc("Cotizacion Transportista", r["cotizacion"])
		self.assertEqual((cot.viaje, cot.transportista, cot.vehiculo, flt(cot.tarifa), cot.status, cot.observaciones), (viaje, self.t1, self.v1, 15000.0, "Enviada", "Salida 6 am"))
		self.assertEqual((r["ok"], r["actualizada"], r["viaje"], r["status"]), (True, False, viaje, "Enviada"))
		# Option A: only the net while the fee is hidden, on the answer and on the refreshed row
		comision = flt(cot.comision_estimada)
		self.assertEqual(r["mi_cotizacion"], {"name": cot.name, "status": "Enviada", "ingreso": flt(15000 - comision, 2)})
		self.assertEqual((r["fila"]["accion"], r["fila"]["estado"], r["fila"]["estado_etiqueta"], r["fila"]["mi_cotizacion"]["ingreso"]), ("cotizado", "Cotizada", "Con ofertas", flt(15000 - comision, 2)))
		self.assertNotIn("tarifa", r["fila"]["mi_cotizacion"])
		# never an acceptance: the trip stays open and unassigned, its quote is Cotizada (the customer decides)
		self.assertEqual(frappe.db.get_value("Viaje", viaje, ["status", "cotizacion_aceptada", "transportista"]), ("Abierto", None, None))
		self.assertEqual(frappe.db.get_value("Cotizacion Flete", q.name, "estado"), "Cotizada")
		self.assertFalse([n for n in dir(api) + dir(modelo) if "acept" in n.lower()])
		# a second call updates the carrier's own open bid instead of adding one
		r2 = self.cotizar(USUARIO_T1, viaje, 14000)
		self.assertEqual((r2["cotizacion"], r2["actualizada"], frappe.db.count("Cotizacion Transportista")), (cot.name, True, antes + 1))
		self.assertEqual(flt(frappe.db.get_value("Cotizacion Transportista", cot.name, "tarifa")), 14000.0)
		# with the fee shown the answer carries tarifa and comision too
		self.mostrar_comision(1)
		try:
			r3 = self.cotizar(USUARIO_T1, viaje, 14000)
			self.assertEqual(set(r3["mi_cotizacion"]), {"name", "status", "ingreso", "tarifa", "comision"})
			self.assertEqual((r3["mi_cotizacion"]["tarifa"], r3["mi_cotizacion"]["ingreso"]), (14000.0, flt(14000 - r3["mi_cotizacion"]["comision"], 2)))
			self.assertEqual(set(self.resumen()["filas"][0]["mi_cotizacion"]), {"name", "status", "ingreso", "tarifa", "comision"})
		finally:
			self.mostrar_comision(0)
		# the customer accepts: Asignado / Adjudicado → Fletes · En espera (2B), and the quote leaves this list
		cot.reload()
		cot.flags.ignore_permissions = True
		cot.aceptar()
		v = frappe.get_doc("Viaje", viaje)
		self.assertEqual((v.status, v.estado_operativo, v.cotizacion_aceptada, v.transportista), ("Asignado", "Adjudicado", cot.name, self.t1))
		self.assertEqual(frappe.db.get_value("Cotizacion Flete", q.name, "estado"), "Aceptada")
		self.assertEqual(self.bucket_de(modelo_fletes.resumen(self.t1), viaje), "espera")
		self.assertNotIn(q.name, [f.cotizacion for f in modelo.filas(self.t1)])
		self.assertIn("Abierto", str(self.assert400(self.cotizar, USUARIO_T1, viaje, 1000)))

	def test_cotizar_rechaza_lo_que_no_procede(self):
		q = self.cotizacion(publicar=True)
		viaje = q.viaje
		ofertas = lambda: frappe.db.count("Cotizacion Transportista", {"viaje": viaje})  # viaje_t1() below adds bids on another trip
		# another carrier's vehicle, an unknown vehicle, no vehicle
		self.assertIn("no pertenece", str(self.assert400(self.cotizar, USUARIO_T1, viaje, 1000, self.v2)))
		self.assertIn("no pertenece", str(self.assert400(self.cotizar, USUARIO_T1, viaje, 1000, "ZZ-NO-EXISTE")))
		self.assertIn("Indica el viaje", str(self.assert400(self.como, USUARIO_T1, api.cotizar, viaje, 1000, "")))
		# amounts: blank, zero, negative, text, NaN, exponent, boolean, oversized
		for malo in ("", "0", 0, -5, "abc", "NaN", "1e5", True, 10**9):
			self.assert400(self.cotizar, USUARIO_T1, viaje, malo)
		# broken Unicode in the ids, the note and the slug (R2), non-text ids
		for kw in ({"viaje": ROTO}, {"vehiculo": ROTO}, {"observaciones": ROTO}, {"slug": ROTO}):
			e = self.assert400(self.como, USUARIO_T1, api.cotizar, kw.get("viaje", viaje), 1000, kw.get("vehiculo", self.v1), observaciones=kw.get("observaciones"), slug=kw.get("slug"))
			self.assertIn("no válid", str(e))
		self.assert400(self.como, USUARIO_T1, api.cotizar, 123, 1000, self.v1)
		self.assert400(self.como, USUARIO_T1, api.cotizar, viaje, 1000, ["v1"])
		# an unknown trip, a trip that is not open, a closed deadline
		self.assertRaises(frappe.DoesNotExistError, self.cotizar, USUARIO_T1, "VIA-2099-99999", 1000)
		self.assertIn("Abierto", str(self.assert400(self.cotizar, USUARIO_T1, self.viaje_t1().name, 1000)))
		frappe.db.set_value("Viaje", viaje, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		self.assertIn("cerraron", str(self.assert400(self.cotizar, USUARIO_T1, viaje, 1000)))
		frappe.db.set_value("Viaje", viaje, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=5))
		# another carrier's slug, a guest
		self.assertRaises(frappe.PermissionError, self.cotizar, USUARIO_T2, viaje, 1000, self.v2, slug=SLUG)
		self.assertRaises(frappe.PermissionError, self.cotizar, "Guest", viaje, 1000)
		self.assertEqual(ofertas(), 0)
		# an open trip is open to every carrier: t2 bids on it with its own slug; the quote stays t1's (no row for t2)
		r = self.cotizar(USUARIO_T2, viaje, 1000, self.v2, slug=SLUG_T2)
		self.assertEqual(frappe.db.get_value("Cotizacion Transportista", r["cotizacion"], "transportista"), self.t2)
		self.assertIsNone(r["fila"])
		self.assertEqual(ofertas(), 1)


# ---------------------------------------------------------------- D. the page, the menu and the script
class TestPagina(BaseCotizaciones):
	def test_bloque_en_vivo_y_placeholders_restantes(self):
		q1 = self.cotizacion(publicar=True)
		q2 = self.cotizacion(origen_publico="Portal")
		respuesta = self.pagina(USUARIO_T1, self.ruta_admin)
		self.assertEqual(respuesta.status_code, 200)
		self.assertNotIn("max-age", respuesta.headers.get("Cache-Control", ""))
		html = respuesta.get_data(as_text=True)
		self.assertNotIn("no such element", html)
		sec = self.seccion(html)
		for marca in ('id="cotizaciones-total"', ">2<", "Cotizaciones Abiertas", 'id="cotizaciones-canales"', 'id="cotizaciones-ultima"', 'id="cotizaciones-tabla"',
		              f'data-cotizacion="{q1.name}"', f'data-cotizacion="{q2.name}"', f'data-cotizar="{q1.viaje}"', f'data-viaje="{q1.viaje}"', "Sin viaje publicado",
		              "Recibida", "Plugin", "Portal", 'id="cotizar-form"', 'id="cotizar-vehiculo"', f'value="{self.v1}"', 'id="cotizar-tarifa"', 'id="cotizar-enviar"',
		              'id="cotizar-cancelar"', "Fletes · En espera", "Enviar cotización", "Saltillo, Coah. → Monterrey, NL"):
			self.assertIn(marca, sec, marca)
		self.assertNotIn("ws-soon", sec)  # live, not a placeholder
		self.assertNotIn("Próximamente", sec)
		self.assertEqual(sec.count("<tr data-cotizacion="), 2)
		self.assertEqual(sec.count("data-cotizar="), 1)  # only the quote with an open trip offers "Cotizar"
		# never the customer's price, cost or identity
		cf = frappe.get_doc("Cotizacion Flete", q1.name)
		for ausente in (frappe.format_value(cf.precio_sugerido, {"fieldtype": "Currency"}), str(cf.precio_sugerido), str(cf.costo_total), self.cliente, "precio_sugerido", "precio_cliente"):
			self.assertNotIn(ausente, sec, ausente)
		# no placeholder since 2E (Inicio live since 2D, Gastos since 2E); the menu entry points at the live block; the script is in the page
		self.assertEqual(html.count("Próximamente"), 0)
		for marca in ('id="inicio"', 'id="gastos"', 'id="menu-cotizaciones"', 'href="#cotizaciones"', MARCA_SCRIPT, "enfa_marketplace.api.cotizaciones.cotizar", "enfa_marketplace.portal.comision_para_tarifa"):
			self.assertIn(marca, html, marca)
		self.assertEqual(panel.secciones(), [])
		self.assertEqual(panel.seccion_cotizaciones()["id"], "cotizaciones")
		for ausente in STOCK:
			self.assertNotIn(ausente, html, ausente)
		from enfa_marketplace.www.transportista import admin as pagina_admin

		self.assertEqual(pagina_admin.no_cache, 1)
		# the empty state of a carrier without quotes; staff by slug sees the same block behind the pill
		self.assertIn("No tienes cotizaciones abiertas", self.seccion(self.html(USUARIO_T2, f"/transportista/{SLUG_T2}/admin")))
		staff = self.html("Administrator", self.ruta_admin)
		self.assertIn("Vista de staff", staff)
		self.assertIn(f'data-cotizacion="{q1.name}"', self.seccion(staff))
		# the shell menu: Cotizar Viaje carries the slug for staff and for a user with several carriers, not for a single carrier
		self.assertIn('href="/cotizar-viaje"', html)
		self.assertIn(f'href="/cotizar-viaje/new?slug={SLUG}"', staff)
		self.segunda_fila()
		self.fijar(self.t1, politica=1)
		self.assertIn(f'href="/cotizar-viaje/new?slug={SLUG}"', self.html(USUARIO_T1, self.ruta_admin))

	def escenario_node(self):
		"""Three open quotes (one with the carrier's own bid), the page rendered and its script replayed under node by
		cotizaciones_arnes.js: (the harness output, q, otra, enviada, the page)."""
		node = self.node()
		if not node:
			self.skipTest("node is not on PATH")
		q = self.cotizacion(publicar=True)
		otra = self.cotizacion(publicar=True)  # the next quote the carrier bids on right after the first (4b, instructions-27010108)
		enviada = self.cotizacion(publicar=True)  # a quote with the carrier's own open bid: "Modificar cotización enviada" (4a)
		self.cotizar(USUARIO_T1, enviada.viaje, 12000)
		html = self.html(USUARIO_T1, self.ruta_admin)
		entrada = {"ids": sorted(set(re.findall(r'\bid="([^"]+)"', html))), "ocultos": sorted(set(re.findall(r'<[^>]*\bid="([^"]+)"[^>]*\shidden[\s>]', html))),
		           "botones": re.findall(r'data-cotizar="([^"]+)"', self.seccion(html)), "modificar": re.findall(r'data-modificar="([^"]+)"', self.seccion(html)),  # the block, not the script's template
		           "comision": {"mostrar": True, "modelo": "Marketplace", "porcentaje": 2.5, "comision": 25.0, "tarifa": 1000.0, "ingreso": 975.0, "neto": 975.0}}
		self.assertEqual((sorted(entrada["botones"]), entrada["modificar"]), (sorted([q.viaje, otra.viaje]), [enviada.viaje]))
		entrada["botones"] = [q.viaje, otra.viaje]
		arnes = os.path.join(os.path.dirname(__file__), "cotizaciones_arnes.js")
		with tempfile.TemporaryDirectory() as carpeta:
			script = os.path.join(carpeta, "pagina.js")
			with open(script, "w") as f:
				f.write(self.script_de(html, MARCA_SCRIPT))
			s = self.correr(node, arnes, script, entrada)
		return s, q, otra, enviada, html

	def test_script_de_cotizaciones_en_node(self):
		s, q, otra, enviada, _ = self.escenario_node()
		self.assertEqual((s["inicio"]["form_oculto"], s["inicio"]["llamadas"], s["inicio"]["modo_oculto"]), (True, [], True))
		self.assertEqual((s["abierto"]["form_oculto"], s["abierto"]["viaje_txt"], s["abierto"]["aviso_oculto"], s["abierto"]["modo_oculto"], s["abierto"]["boton_txt"]), (False, q.viaje, True, True, "Enviar cotización"))
		t = s["tarifa"]
		self.assertEqual(t["llamadas"], ["enfa_marketplace.portal.comision_para_tarifa"])
		self.assertEqual(t["args"][0], {"tarifa": 1000, "viaje": q.viaje, "vehiculo": "TST-V5-1", "slug": SLUG})
		self.assertFalse(t["aviso_oculto"])
		for texto in ("Ingreso por viaje", "2.5", "Comisión de la plataforma"):
			self.assertIn(texto, t["aviso_html"], texto)
		self.assertEqual((s["vacio"]["llamadas"], "mayor que cero" in s["vacio"]["msg"]), ([], True))
		e = s["enviado"]
		self.assertEqual(e["llamadas"], ["enfa_marketplace.api.cotizaciones.cotizar"])
		self.assertEqual(e["args"][0], {"viaje": q.viaje, "tarifa": "1000", "vehiculo": "TST-V5-1", "observaciones": "nota", "slug": SLUG})
		self.assertIn("Cotizado", e["accion_html"])
		self.assertIn("Ingreso por viaje", e["accion_html"])
		self.assertIn("Modificar cotización enviada", e["accion_html"])  # the repainted row offers the change while the trip is open (4a)
		self.assertEqual((e["estado_txt"], e["form_oculto"], e["temporizadores"]), ("Con ofertas", False, 1))  # the close waits for its 1.2 s
		self.assertIn("enviada", e["msg"])
		self.assertTrue(s["cerrado_tras_enviar"]["form_oculto"])  # nothing else opened: the timer closes the form
		# 4b: a bid, then "Cotizar" on the next quote and a price typed before the delayed close fires: the form stays, with the price
		c = s["carrera"]
		self.assertEqual((c["form_oculto"], c["viaje_txt"], c["tarifa_valor"], c["temporizadores"]), (False, otra.viaje, "2000", 0))
		# 4a: "Modificar cotización enviada" opens the form for that trip in its mode, the price empty; the same endpoint updates the bid
		m = s["modificar"]
		self.assertEqual((m["form_oculto"], m["viaje_txt"], m["modo_oculto"], m["boton_txt"], m["tarifa_valor"]), (False, enviada.viaje, False, "Actualizar cotización", ""))
		m = s["modificado"]
		self.assertEqual((m["llamadas"], m["args"][0]["viaje"], m["args"][0]["tarifa"]), (["enfa_marketplace.api.cotizaciones.cotizar"], enviada.viaje, "1200"))
		self.assertIn("actualizada", m["msg"])
		self.assertIn("Modificar cotización enviada", m["accion_html"])
		self.assertTrue(s["cerrado_tras_modificar"]["form_oculto"])
		self.assertTrue(s["cancelado"]["form_oculto"])

	def test_4b_respuesta_tardia_no_cierra_el_siguiente_formulario(self):
		"""PR #25 review (instructions-27010201): the answer of a bid that arrives after the carrier opened the next quote and typed
		its price repaints the bid's row but never touches the newer form: no message, no 1.2 s close, the price stays; an error
		answer is still shown and names its trip; a late answer with no other opening behaves as an instant one."""
		s, q, otra, enviada, html = self.escenario_node()
		script = self.script_de(html, MARCA_SCRIPT)
		for marca in ("apertura += 1", "envio = apertura", "apertura !== envio", "apertura === envio"):
			self.assertIn(marca, script, marca)
		self.assertNotIn("viajeActual === enviado", script)  # the old rule read the current trip when the answer arrived
		p = s["tardia_pendiente"]
		self.assertEqual((p["form_oculto"], p["viaje_txt"], p["msg"], p["pendientes"], p["temporizadores"], p["llamadas"]), (False, q.viaje, "Enviando…", 1, 0, ["enfa_marketplace.api.cotizaciones.cotizar"]))
		a = s["tardia_otro_abierto"]
		self.assertEqual((a["form_oculto"], a["viaje_txt"], a["tarifa_valor"], a["msg"], a["temporizadores"]), (False, otra.viaje, "2000", "", 0))
		r = s["tardia_respondida"]
		self.assertEqual((r["form_oculto"], r["viaje_txt"], r["tarifa_valor"], r["temporizadores"], r["msg"], r["enviar_deshabilitado"]), (False, otra.viaje, "2000", 0, "", False))
		self.assertIn("Cotizado", r["accion_html"])  # the bid's row still repaints
		self.assertIn("Modificar cotización enviada", r["accion_html"])
		t = s["tardia_tras_correr"]
		self.assertEqual((t["form_oculto"], t["viaje_txt"], t["tarifa_valor"]), (False, otra.viaje, "2000"))
		e = s["tardia_error"]
		self.assertEqual((e["form_oculto"], e["viaje_txt"], e["tarifa_valor"], e["temporizadores"]), (False, otra.viaje, "2500", 0))
		self.assertIn(q.viaje, e["msg"])
		self.assertIn("Prueba de error", e["msg"])
		self.assertEqual((s["tardia_error_tras_correr"]["form_oculto"], s["tardia_error_tras_correr"]["tarifa_valor"]), (False, "2500"))
		m = s["tardia_misma"]
		self.assertEqual((m["form_oculto"], m["viaje_txt"], m["temporizadores"]), (False, q.viaje, 1))
		self.assertIn("enviada", m["msg"])
		self.assertTrue(s["tardia_misma_cerrada"]["form_oculto"])


# ---------------------------------------------------------------- E. carries
class TestCarries(BaseCotizaciones):
	def test_formulario_cotizar_viaje_lleva_el_slug_y_lista_la_comision_por_transportista(self):
		# the folder script ships with the app; Frappe appends it to the form's page; the synced client_script is untouched
		ruta_js = os.path.join(os.path.dirname(web_form_module.__file__), "cotizar_viaje.js")
		self.assertTrue(os.path.exists(ruta_js))
		with open(ruta_js) as f:
			codigo = f.read()
		for delimitador in ("{" + "{", "{" + "%", "{" + "#"):
			self.assertNotIn(delimitador, codigo, delimitador)  # the file passes through Jinja at render time
		abierto = self.crear_viaje()
		r = self.pagina(USUARIO_T1, f"/cotizar-viaje/new?viaje={abierto.name}&slug={SLUG}")
		self.assertEqual(r.status_code, 200)
		html = r.get_data(as_text=True)
		self.assertIn(MARCA_FORM, html)
		self.assertIn("frappe.init_client_script = () =>", html)  # Frappe's wrapper of the synced client_script
		self.assertLess(html.index("enfa_fill("), html.index(MARCA_FORM))  # the folder script runs after that wrapper exists
		form = frappe.get_doc("Web Form", "cotizar-viaje")
		self.assertIn("enfa_fill", form.client_script)  # still in the document, superseded at runtime
		self.assertEqual((form.success_url, form.is_standard), ("/viajes-abiertos", 1))
		node = self.node()
		if not node:
			self.skipTest("node is not on PATH")
		arnes = os.path.join(os.path.dirname(__file__), "cotizar_arnes.js")
		lista = {"mostrar": True, "modelo": "Marketplace", "porcentaje": 3.5, "comision": 35.0, "tarifa": 1000.0, "ingreso": 965.0, "neto": 965.0, "aproximado": True,
		         "por_transportista": [{"slug": SLUG, "porcentaje": 3.5, "comision": 35.0, "ingreso": 965.0}, {"slug": SLUG_T2, "porcentaje": 1.8, "comision": 18.0, "ingreso": 982.0}]}
		s = self.correr(node, arnes, ruta_js, {"search": f"?viaje=VIA-2027-00001&slug={SLUG}", "comision": lista})
		c = s["carga"]
		self.assertEqual(c["success_url"], f"/viajes-abiertos?slug={SLUG}")
		self.assertEqual(c["llamadas"], ["enfa_marketplace.portal.viajes_abiertos_options", "enfa_marketplace.portal.mis_vehiculos_options"])
		self.assertEqual(c["args"], [{"slug": SLUG}, {"slug": SLUG}])
		self.assertEqual([o["value"] for o in c["opciones_viaje"]], ["", "VIA-2027-00001", "VIA-2027-00002"])
		self.assertEqual([o["value"] for o in c["opciones_vehiculo"]], ["", "TST-V5-1"])
		self.assertEqual(c["valores"], {"viaje": "VIA-2027-00001"})  # the ?viaje= preset
		self.assertEqual((c["manejadores"], c["inicializador_original"], c["mensajes"]), (["tarifa", "vehiculo", "viaje"], 0, []))
		t = s["tarifa"]
		self.assertEqual(t["llamadas"], ["enfa_marketplace.portal.comision_para_tarifa"])
		self.assertEqual(t["args"][0], {"slug": SLUG, "tarifa": 1000, "viaje": "VIA-2027-00001", "vehiculo": "TST-V5-1"})
		self.assertTrue(t["aviso_visible"])
		for texto in ("Ingreso por viaje", "$965.00", SLUG, SLUG_T2, "$982.00", "comisión más alta", "<ul"):
			self.assertIn(texto, t["aviso_html"], texto)
		self.assertEqual((s["sin_tarifa"]["llamadas"], s["sin_tarifa"]["aviso_visible"]), ([], False))
		# without a slug: no slug anywhere, the success URL untouched, one line without the per-carrier list
		s = self.correr(node, arnes, ruta_js, {"search": "?viaje=VIA-2027-00002", "comision": {"mostrar": True, "modelo": "Marketplace", "porcentaje": 1.8, "comision": 18.0, "tarifa": 1000.0, "ingreso": 982.0, "neto": 982.0}})
		self.assertEqual((s["carga"]["success_url"], s["carga"]["args"], s["carga"]["valores"]), ("/viajes-abiertos", [{}, {}], {"viaje": "VIA-2027-00002"}))
		self.assertEqual(s["tarifa"]["args"][0], {"tarifa": 1000, "viaje": "VIA-2027-00002", "vehiculo": "TST-V5-1"})
		self.assertIn("$982.00", s["tarifa"]["aviso_html"])
		self.assertNotIn("<ul", s["tarifa"]["aviso_html"])
		# a Reseller trip: no fee, the tarifa is the income; the fee hidden: nothing shows
		s = self.correr(node, arnes, ruta_js, {"search": f"?slug={SLUG}", "comision": {"mostrar": True, "modelo": "Reseller", "porcentaje": 0, "comision": 0, "tarifa": 1000.0, "ingreso": 1000.0, "neto": 1000.0}})
		self.assertIn("Sin comisión", s["tarifa"]["aviso_html"])
		self.assertIn("$1000.00", s["tarifa"]["aviso_html"])
		s = self.correr(node, arnes, ruta_js, {"search": f"?slug={SLUG}", "comision": {"mostrar": False}})
		self.assertEqual((s["tarifa"]["llamadas"], s["tarifa"]["aviso_visible"]), (["enfa_marketplace.portal.comision_para_tarifa"], False))

	def test_vista_previa_con_viaje_roto_400_y_nota_whatsapp(self):
		# the fee preview used to hand a broken trip id to MariaDB (500) while the fee was shown: a 400 now, flag on or off
		for flag in (1, 0):
			self.mostrar_comision(flag)
			try:
				for kw in ({"viaje": ROTO}, {"slug": ROTO}, {"vehiculo": ROTO}):
					self.assertIn("no válid", str(self.assert400(self.como, USUARIO_T1, portal.comision_para_tarifa, 1000, **kw)))
			finally:
				self.mostrar_comision(0)
		abierto = self.crear_viaje()
		self.assertEqual(self.como(USUARIO_T1, portal.comision_para_tarifa, 1000, abierto.name), {"mostrar": False})
		self.mostrar_comision(1)
		try:
			r = self.como(USUARIO_T1, portal.comision_para_tarifa, 1000, abierto.name)
			self.assertEqual((r["mostrar"], r["tarifa"], r["ingreso"]), (True, 1000, flt(1000 - r["comision"], 2)))
		finally:
			self.mostrar_comision(0)
		# the owner's note where the Option A rule is stated: the WhatsApp reply echoes the carrier's own submitted tarifa
		doc = " ".join(portal.comision_para_tarifa.__doc__.split())
		self.assertIn("no carrier-facing page shows the tarifa or the fee while it is hidden", doc)
		self.assertIn("echoes the carrier's own submitted tarifa", doc)
