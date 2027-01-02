# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2E (instructions-27010108): the Gastos page /transportista/<slug>/gastos (access, the
fixed-costs form that never prefills, the trips with their capture state), the live Gastos block and menu entry of /admin
(no placeholder left), the read-only rule on closed trips as the page meets it, the 4a button of Cotizaciones Abiertas and
the page script under node (tests/gastos_arnes.js); the review fixes of PR #25 (instructions-27010201: the staff correction paths
on a closed trip proven, the save whose repaint fails). Every test rolls back."""

import json
import os
import re
import tempfile
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, flt, now_datetime

from enfa_marketplace import gastos as modelo_gastos
from enfa_marketplace import inicio as modelo_inicio
from enfa_marketplace import panel_gastos as modelo
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import gastos as api_gastos
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2
from enfa_marketplace.tests.test_panel_cotizaciones import STOCK, BaseCotizaciones
from enfa_marketplace.tests.test_panel_datos import SLUG_T2
from enfa_marketplace.tests.test_public_api import SLUG

MARCA_SCRIPT = "// Gastos (Phase 2E"
MARCA_SCRIPT_COTIZACIONES = "// Cotizaciones Abiertas (Phase 2C"
CONCEPTOS = ("Seguro", "Pagos", "Permisos", "Depreciación", "Salario", "IMSS base", "Otro")


class BaseGastos(BaseCotizaciones):
	def setUp(self):
		super().setUp()
		self.ruta_gastos = f"/transportista/{SLUG}/gastos"

	# --- helpers -----------------------------------------------------------------------------------------------
	def fijos(self, filas, usuario=USUARIO_T1, slug=SLUG):
		return self.como(usuario, api_gastos.guardar_gastos_fijos, slug, json.dumps(filas))

	def gastos_viaje(self, viaje, filas, usuario=USUARIO_T1):
		return self.como(usuario, api_gastos.guardar_gastos_viaje, viaje, json.dumps(filas))

	def tarjeta(self, html, id_):
		"""The <section> that carries the id (the Gastos block of /admin, or a card of the Gastos page)."""
		ini = html.rindex("<section", 0, html.index(f'id="{id_}"'))
		return html[ini : html.index("</section>", ini)]

	def menu_de(self, html):
		return html[html.index('id="ws-menu"') : html.index("</nav>")]

	def moneda(self, valor):
		return frappe.format_value(valor, {"fieldtype": "Currency"})

	def viaje_t2(self, **kw):
		v = self.crear_viaje(**kw)
		self.ofertar(v.name, self.t2, self.v2, 15000).aceptar()
		return frappe.get_doc("Viaje", v.name)


# ---------------------------------------------------------------- A. the page
class TestPaginaGastos(BaseGastos):
	def test_acceso_formulario_vacio_sin_prefill_y_bloque_en_admin(self):
		from enfa_marketplace.www.transportista import gastos as pagina

		self.assertEqual(pagina.no_cache, 1)
		reglas = {(r["from_route"], r["to_route"]) for r in frappe.get_hooks("website_route_rules")}
		self.assertIn(("/transportista/<slug>/gastos", "transportista/gastos"), reglas)
		# access: guest 302 to login, another carrier 403 (both ways), an unknown slug 404 for staff and 403 for a carrier, staff by slug
		r = self.pagina("Guest", self.ruta_gastos)
		self.assertEqual(r.status_code, 302)
		self.assertIn("%2Fgastos", r.headers["Location"])
		self.assertEqual(self.pagina(USUARIO_T2, self.ruta_gastos).status_code, 403)
		self.assertEqual(self.pagina(USUARIO_T1, f"/transportista/{SLUG_T2}/gastos").status_code, 403)
		self.assertEqual(self.pagina("Administrator", "/transportista/no-existe-zz/gastos").status_code, 404)
		self.assertEqual(self.pagina(USUARIO_T1, "/transportista/no-existe-zz/gastos").status_code, 403)
		self.assertIn("Vista de staff", self.html("Administrator", self.ruta_gastos))
		# the carrier's own page: the shell, the three cards, the script, no stock sidebar or rows, no cache header, no km/day
		r = self.pagina(USUARIO_T1, self.ruta_gastos)
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("max-age", r.headers.get("Cache-Control", ""))
		html = r.get_data(as_text=True)
		self.assertNotIn("no such element", html)
		for marca in ('id="gastos-fijos"', 'id="gf-tabla"', 'id="gf-add"', 'id="gf-guardar"', 'id="gf-sucios"', 'id="gf-total"', 'id="gastos-viajes"', 'id="gastos-rentabilidad"', 'id="gastos-ver-inicio"',
		              "Costos fijos mensuales", "Gastos por viaje", "Aún no tienes viajes adjudicados", "nunca se rellenan solos", "estimado por km; faltan fechas", "Salario e IMSS base",
		              'id="menu-gastos"', f'href="/transportista/{SLUG}/admin#inicio"', f'href="/transportista/{SLUG}/admin#fletes-espera"', f'href="/transportista/{SLUG}/admin#inicio-rentabilidad"',
		              MARCA_SCRIPT, "enfa_marketplace.api.gastos.guardar_gastos_fijos", "enfa_marketplace.api.gastos.gastos_fijos", 'href="/logout"', "Cerrar sesión", self.moneda(0)):
			self.assertIn(marca, html, marca)
		for ausente in STOCK + ("Próximamente", "ws-soon", "km por día", "km_por_dia", "Vista de staff", "precio_cliente", "costo_cotizado", "precio_cotizado", "Powered by", "petrointelligence"):
			self.assertNotIn(ausente, html, ausente)
		menu = self.menu_de(html)
		self.assertIn('ws-item ws-item--activo" id="menu-gastos"', menu)
		self.assertNotIn('ws-item--activo" id="menu-inicio"', menu)
		# the payload: the seven concepts in order, every amount empty (never prefilled), none saved, the payroll ones flagged
		d = modelo.resumen(self.t1, SLUG)
		self.assertEqual([f["concepto"] for f in d["fijos"]["filas"]], list(CONCEPTOS))
		self.assertTrue(all(f["importe_mensual"] == "" and not f["guardada"] for f in d["fijos"]["filas"]))
		self.assertEqual([f["concepto"] for f in d["fijos"]["filas"] if f["nomina"]], ["Salario", "IMSS base"])
		self.assertEqual((d["fijos"]["n_capturados"], d["fijos"]["n_conceptos"], d["fijos"]["sin_fijos"], d["fijos"]["total_mensual"], d["fijos"]["conceptos_capturados"]), (0, 7, True, 0.0, []))
		self.assertEqual((d["viajes"]["total"], d["viajes"]["capturados"], d["viajes"]["sin_capturar"], d["viajes"]["filas"], d["viajes"]["truncado"], d["viajes"]["maximo"]), (0, 0, 0, [], False, modelo.MAX_VIAJES))
		self.assertEqual((d["url"], d["catalogo"]["conceptos_fijos"], d["nota_km"]), (self.ruta_gastos, list(CONCEPTOS), modelo_gastos.NOTA_KM))
		self.assertNotIn("km_por_dia", json.dumps(d))
		self.assertIn('id="gf-tabla"></table>', html)  # the rows render in the browser from the payload: the server sends an empty table
		self.assertNotRegex(html, r'value="[0-9]')  # nothing prefilled anywhere on the page
		# /admin: the Gastos block is live (no placeholder anywhere), with the counts and the link; the menu entry opens the page
		admin = self.html(USUARIO_T1, self.ruta_admin)
		bloque = self.tarjeta(admin, "gastos")
		for marca in ("Costos fijos: sin capturar.", "Viajes: sin viajes adjudicados todavía.", f'href="{self.ruta_gastos}"', 'id="gastos-abrir"', "Abrir Gastos"):
			self.assertIn(marca, bloque, marca)
		self.assertEqual((admin.count("Próximamente"), admin.count("ws-soon"), panel.secciones()), (0, 0, []))
		self.assertIn(f'href="{self.ruta_gastos}"', self.menu_de(admin))
		self.assertIn('ws-item ws-item--activo" id="menu-inicio"', self.menu_de(admin))
		self.assertEqual((panel.menu(SLUG)[3]["href"], panel.menu(SLUG)[0]["href"], panel.menu(SLUG)[0]["activo"], panel.menu(SLUG)[3]["activo"]), (self.ruta_gastos, "#inicio", True, False))
		m = panel.menu(SLUG, pagina="gastos")
		self.assertEqual((m[0]["href"], m[0]["activo"], m[3]["activo"], m[2]["hijos"][0]["href"], m[2]["hijos"][3]["href"]), (f"/transportista/{SLUG}/admin#inicio", False, True, f"/transportista/{SLUG}/admin#fletes-espera", "/viajes-abiertos"))
		self.assertEqual(panel.menu(SLUG, con_slug=True, pagina="gastos")[2]["hijos"][3]["href"], f"/viajes-abiertos?slug={SLUG}")
		# the staff view and the other carrier's empty page
		self.assertIn("Vista de staff", self.html("Administrator", self.ruta_gastos))
		self.assertTrue(all(f["importe_mensual"] == "" for f in modelo.resumen(self.t2, SLUG_T2)["fijos"]["filas"]))

	def test_costos_fijos_guardados_se_muestran_y_el_resto_sigue_vacio(self):
		# another carrier cannot save on this slug (the 2B-1 endpoint rule), nothing written
		self.assertRaises(frappe.PermissionError, self.fijos, [{"concepto": "Seguro", "importe_mensual": 1}], USUARIO_T2)
		self.assertEqual(modelo_gastos.filas_fijas(self.t1), [])
		r = self.fijos([{"concepto": "Seguro", "importe_mensual": 30000, "descripcion": "Flotilla"}, {"concepto": "Salario", "importe_mensual": 12000}, {"concepto": "Otro", "notas": "pendiente"}])
		self.assertEqual((r["ok"], r["filas"], r["total_mensual"]), (True, 3, 42000.0))
		self.assertEqual(frappe.db.count(modelo_gastos.DOCTYPE_NOMINA, {"transportista": self.t1}), 1)  # Ruling 5: the payroll row apart
		self.assertEqual(frappe.db.count("Gasto Fijo Transportista", {"parent": self.t1, "parentfield": modelo_gastos.CAMPO_FIJOS}), 2)
		d = modelo.resumen(self.t1, SLUG)["fijos"]
		por = {f["concepto"]: f for f in d["filas"]}
		self.assertEqual(len(d["filas"]), 7)
		self.assertEqual((por["Seguro"]["importe_mensual"], por["Seguro"]["descripcion"], por["Seguro"]["guardada"], por["Seguro"]["nomina"]), (30000.0, "Flotilla", True, False))
		self.assertEqual((por["Salario"]["importe_mensual"], por["Salario"]["guardada"], por["Salario"]["nomina"]), (12000.0, True, True))
		self.assertEqual((por["Otro"]["importe_mensual"], por["Otro"]["notas"], por["Otro"]["guardada"]), ("", "pendiente", True))  # a saved row without an amount stays empty
		for c in ("Pagos", "Permisos", "Depreciación", "IMSS base"):
			self.assertEqual((por[c]["importe_mensual"], por[c]["guardada"]), ("", False), c)
		self.assertEqual((d["n_capturados"], d["conceptos_capturados"], d["total_mensual"], d["sin_fijos"]), (2, ["Seguro", "Salario"], 42000.0, False))
		html = self.html(USUARIO_T1, self.ruta_gastos)
		self.assertIn(self.moneda(42000), self.tarjeta(html, "gastos-fijos"))
		self.assertRegex(html, r'"importe_mensual":\s*30000\.0')
		self.assertRegex(html, r'"importe_mensual":\s*""')
		self.assertIn("Flotilla", html)
		# the admin block counts the captured concepts
		bloque = self.tarjeta(self.html(USUARIO_T1, self.ruta_admin), "gastos")
		self.assertIn("Costos fijos: 2 de 7 conceptos capturados", bloque)
		self.assertIn(self.moneda(42000), bloque)
		# staff reads by slug; two rows of one concept stay two rows; an explicit empty list clears everything (D2)
		self.assertEqual(self.como("Administrator", api_gastos.gastos_fijos, SLUG)["total_mensual"], 42000.0)
		self.fijos([{"concepto": "Pagos", "importe_mensual": 100}, {"concepto": "Pagos", "importe_mensual": 200}])
		filas = modelo.resumen(self.t1, SLUG)["fijos"]["filas"]
		self.assertEqual([(f["concepto"], f["importe_mensual"]) for f in filas if f["concepto"] == "Pagos"], [("Pagos", 100.0), ("Pagos", 200.0)])
		self.assertEqual((len(filas), frappe.db.count(modelo_gastos.DOCTYPE_NOMINA, {"transportista": self.t1})), (8, 0))
		self.fijos([])
		self.assertEqual((modelo.resumen_fijos(self.t1)["n_capturados"], len(modelo.filas_formulario(self.t1))), (0, 7))

	def test_viajes_con_su_estado_de_captura_y_solo_lectura_en_cerrado(self):
		sin = self.viaje_t1()
		con = self.viaje_t1(tarifa=18000)
		frappe.db.set_value("Viaje", con.name, {"precio_cliente": 777777, "costo_cotizado": 123456, "precio_cotizado": 654321})
		self.gastos_viaje(con.name, [{"concepto": "Combustible", "importe": 1200}, {"concepto": "Casetas", "importe": 300}])
		cerrado = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, cerrado.name)
		self.gastos_viaje(cerrado.name, [{"concepto": "Viáticos", "importe": 400}])
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, cerrado.name, "No")
		cancelado = self.viaje_t1()
		frappe.db.set_value("Viaje", cancelado.name, "status", "Cancelado")
		ajeno = self.viaje_t2(destino="Torreón, Coah.")
		d = modelo.resumen(self.t1, SLUG)
		v = d["viajes"]
		self.assertEqual((v["total"], v["capturados"], v["sin_capturar"], v["truncado"]), (3, 2, 1, False))
		por = {f["viaje"]: f for f in v["filas"]}
		self.assertEqual(sorted(por), sorted([sin.name, con.name, cerrado.name]))
		self.assertEqual((por[sin.name]["capturado"], por[sin.name]["gastos_viaje"], por[sin.name]["editable"], por[sin.name]["bucket"], por[sin.name]["filas_gastos"]), (False, None, True, "espera", 0))
		self.assertEqual((por[con.name]["capturado"], por[con.name]["gastos_viaje"], por[con.name]["filas_gastos"], por[con.name]["origen"]), (True, 1500.0, 2, "Saltillo, Coah."))
		self.assertEqual((por[cerrado.name]["capturado"], por[cerrado.name]["gastos_viaje"], por[cerrado.name]["editable"], por[cerrado.name]["status"], por[cerrado.name]["sub_estado_etiqueta"]), (True, 400.0, False, "Cerrado", "Cerrado"))
		plano = json.dumps(d, default=str)
		for oculto in ("777777", "123456", "654321", "precio_cliente", "costo_cotizado", "precio_cotizado", '"tarifa"', "comision_monto", ajeno.name, cancelado.name):
			self.assertNotIn(oculto, plano, oculto)
		html = self.html(USUARIO_T1, self.ruta_gastos)
		tarjeta = self.tarjeta(html, "gastos-viajes")
		for marca in (sin.name, con.name, cerrado.name, "Sin capturar", "Capturar gastos", "Ver gastos", self.moneda(1500), self.moneda(400), f'href="{self.flete_url}{sin.name}#fd-costo"', "Solo lectura", "Cerrado", "2 / 3"):
			self.assertIn(marca, tarjeta, marca)
		for ausente in (cancelado.name, ajeno.name, "777,777", "654,321", "123,456", "Aún no tienes viajes"):
			self.assertNotIn(ausente, tarjeta, ausente)
		self.assertEqual((tarjeta.count("<tr data-viaje="), tarjeta.count("Sin capturar"), tarjeta.count("Capturar gastos"), tarjeta.count("Ver gastos")), (3, 1, 1, 2))
		# the admin block agrees; the other carrier sees only its own trip
		self.assertIn("Viajes: 2 con gastos capturados · 1 sin capturar.", self.tarjeta(self.html(USUARIO_T1, self.ruta_admin), "gastos"))
		v2 = modelo.resumen(self.t2, SLUG_T2)["viajes"]
		self.assertEqual(([f["viaje"] for f in v2["filas"]], v2["total"], v2["capturados"]), ([ajeno.name], 1, 0))
		# Ruling 4 as the page meets it: the closed trip takes no per-trip write, its documents download, the fixed form still saves
		self.assertIn("Viaje cerrado — no se pueden modificar gastos", str(self.assert400(self.gastos_viaje, cerrado.name, [{"concepto": "Casetas", "importe": 1}])))
		documentos = self.detalle(USUARIO_T1, cerrado.name)["documentos"]
		self.assertEqual(self.descargar(USUARIO_T1, cerrado.name, documentos[0]["name"])[0], "evidencia.pdf")
		self.assertEqual(self.fijos([{"concepto": "Seguro", "importe_mensual": 30000}])["total_mensual"], 30000.0)
		self.assertEqual(frappe.db.get_value("Viaje", cerrado.name, "status"), "Cerrado")
		# staff corrections on the closed trip (23.4, PR #25 review): through the endpoint with the slug (an Info comment on the
		# timeline) and through the Desk (System Manager saves the Viaje with its cost rows); the status and the closing stamps stay,
		# the carrier still reads only
		cerrado_por, fecha_cierre = frappe.db.get_value("Viaje", cerrado.name, ["cerrado_por", "fecha_cierre"])
		notas = lambda: frappe.db.count("Comment", {"reference_doctype": "Viaje", "reference_name": cerrado.name, "comment_type": "Info"})
		antes = notas()
		r = self.como("Administrator", api_gastos.guardar_gastos_viaje, cerrado.name, json.dumps([{"concepto": "Viáticos", "importe": 450}]), SLUG)
		self.assertEqual((r["ok"], r["filas"], notas()), (True, 1, antes + 1))
		doc = frappe.get_doc("Viaje", cerrado.name)
		self.assertEqual((doc.status, flt(doc.gastos[0].importe)), ("Cerrado", 450.0))
		doc.gastos[0].importe = 475
		doc.save()  # the Desk way, as Administrator: no endpoint, no ignore_permissions
		doc = frappe.get_doc("Viaje", cerrado.name)
		self.assertEqual((doc.status, flt(doc.gastos[0].importe), doc.cerrado_por, str(doc.fecha_cierre), modelo_gastos.variable_viaje(doc)), ("Cerrado", 475.0, cerrado_por, str(fecha_cierre), 475.0))
		self.assertEqual({f["viaje"]: f["gastos_viaje"] for f in modelo.resumen(self.t1, SLUG)["viajes"]["filas"]}[cerrado.name], 475.0)
		self.assertIn("Viaje cerrado — no se pueden modificar gastos", str(self.assert400(self.gastos_viaje, cerrado.name, [{"concepto": "Casetas", "importe": 1}])))
		# Rentabilidad stays wired where it was: Inicio counts the two captured trips, the detail shows Costo from the rows
		r = modelo_inicio.resumen(self.t1, USUARIO_T1)["rentabilidad"]
		self.assertEqual((r["sin_gastos"], r["capturados"]), (False, 2))
		d_con = self.detalle(USUARIO_T1, con.name)
		self.assertEqual((d_con["costo"]["sin_gastos"], d_con["costo"]["variable"]), (False, 1500.0))
		# the cap counts by query and says it truncates
		with patch.object(modelo, "MAX_VIAJES", 2):
			v = modelo.resumen(self.t1, SLUG)["viajes"]
			self.assertEqual((v["total"], len(v["filas"]), v["truncado"], v["maximo"]), (3, 2, True, 2))


# ---------------------------------------------------------------- B. carries
class TestCarriesGastos(BaseGastos):
	def test_4a_boton_modificar_cotizacion_enviada(self):
		q = self.cotizacion(publicar=True)
		self.cotizar(USUARIO_T1, q.viaje, 12000)
		vencida = self.cotizacion(publicar=True)
		self.cotizar(USUARIO_T1, vencida.viaje, 11000)
		frappe.db.set_value("Viaje", vencida.viaje, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		sin_oferta = self.cotizacion(publicar=True)
		html = self.html(USUARIO_T1, self.ruta_admin)
		sec = self.seccion(html)
		self.assertEqual((sec.count("data-modificar="), sec.count("Modificar cotización enviada"), sec.count('class="ws-badge ws-badge--ok"'), sec.count("data-cotizar=")), (1, 1, 2, 1))
		self.assertIn(f'data-modificar="{q.viaje}"', sec)
		self.assertNotIn(f'data-modificar="{vencida.viaje}"', sec)  # the deadline passed: the bid stands but cannot change
		self.assertIn(f'data-cotizar="{sin_oferta.viaje}"', sec)
		self.assertIn('id="cotizar-modo"', sec)
		script = self.script_de(html, MARCA_SCRIPT_COTIZACIONES)
		for marca in ("button[data-modificar]", "Actualizar cotización", "clearTimeout(cierre)", "apertura === envio", "apertura !== envio"):  # 4b keyed on the form opening (PR #25 review)
			self.assertIn(marca, script, marca)
		# the row action uses the same endpoint, which updates the carrier's own open bid (never a second one)
		antes = frappe.db.count("Cotizacion Transportista")
		r = self.cotizar(USUARIO_T1, q.viaje, 12500)
		self.assertEqual((r["actualizada"], r["fila"]["accion"], r["fila"]["viaje_abierto"], frappe.db.count("Cotizacion Transportista")), (True, "cotizado", True, antes))


# ---------------------------------------------------------------- C. the page script at runtime (node)
class TestScriptGastos(BaseGastos):
	def test_script_de_gastos_en_node(self):
		node = self.node()
		if not node:
			self.skipTest("node is not on PATH")
		self.fijos([{"concepto": "Seguro", "importe_mensual": 30000}])
		html = self.html(USUARIO_T1, self.ruta_gastos)
		entrada = {"ids": sorted(set(re.findall(r'\bid="([^"]+)"', html))), "ocultos": sorted(set(re.findall(r'<[^>]*\bid="([^"]+)"[^>]*\shidden[\s>]', html))), "datos": modelo.resumen(self.t1, SLUG)}
		arnes = os.path.join(os.path.dirname(__file__), "gastos_arnes.js")
		with tempfile.TemporaryDirectory() as carpeta:
			script = os.path.join(carpeta, "pagina.js")
			with open(script, "w") as f:
				f.write(self.script_de(html, MARCA_SCRIPT))
			s = self.correr(node, arnes, script, entrada)
		GUARDAR, LEER = "enfa_marketplace.api.gastos.guardar_gastos_fijos", "enfa_marketplace.api.gastos.gastos_fijos"
		# the seven concepts, only the saved Seguro with an amount, nothing else prefilled, clean
		i = s["inicio"]
		self.assertEqual((i["filas"], i["con_importe"], i["tiene_30000"], i["sucio_visible"], i["llamadas"], i["servidor"]), (7, 1, True, False, [], [["Seguro", 30000]]))
		self.assertEqual((s["tras_teclear"]["sucio_visible"], s["tras_teclear"]["llamadas"], s["tras_teclear"]["con_importe"]), (True, [], 1))  # typing marks, no call, no repaint
		# the save sends only the rows with content (the amounts as text), repaints from the server and clears the mark
		g = s["tras_guardar"]
		self.assertEqual((g["llamadas"], g["enviadas"], g["servidor"]), ([GUARDAR, LEER], [["Seguro", "30000"], ["Pagos", "1500"]], [["Seguro", 30000], ["Pagos", 1500]]))
		self.assertEqual((g["filas"], g["con_importe"], g["tiene_1500"], g["sucio_visible"]), (7, 2, True, False))
		self.assertIn("31,500", g["total"])
		self.assertIn("Costos fijos guardados", g["resultado"])
		# an edit undone by hand clears the mark
		self.assertEqual((s["editado"]["sucio_visible"], s["deshecho"]["sucio_visible"]), (True, False))
		# an amount typed while the save ran: the server holds the sent 31000, the table keeps 32000 and the mark stays
		e = s["editado_durante_guardado"]
		self.assertEqual((e["servidor"], e["tiene_32000"], e["sucio_visible"]), ([["Seguro", 31000], ["Pagos", 1500]], True, True))
		self.assertIn("posteriores sin guardar", e["resultado"])
		self.assertEqual((s["reguardado"]["servidor"], s["reguardado"]["sucio_visible"]), ([["Seguro", 32000], ["Pagos", 1500]], False))
		# the Seguro row removed and saved: the server drops it and the concept comes back as an empty row
		self.assertEqual((s["quitada"]["filas"], s["quitada"]["sucio_visible"]), (6, True))
		q = s["quitada_guardada"]
		self.assertEqual((q["enviadas"], q["servidor"], q["filas"], q["con_importe"], q["sucio_visible"]), ([["Pagos", "1500"]], [["Pagos", 1500]], 7, 1, False))
		# a row added then removed again: the table is as saved
		self.assertEqual((s["agregada"]["filas"], s["agregada"]["sucio_visible"], s["agregada_quitada"]["filas"], s["agregada_quitada"]["sucio_visible"]), (8, True, 7, False))
		# the save worked but the repaint failed (PR #25 review): the message reports the save and the failed repaint, never a failed
		# save; the server holds the sent rows and the mark stays clear; the next save repaints as usual
		f = s["guardado_sin_refresco"]
		self.assertEqual((f["llamadas"], f["servidor"], f["sucio_visible"], f["msg"]), ([GUARDAR, LEER], [["Pagos", 1700]], False, ""))
		self.assertIn("Costos fijos guardados; la tabla no se pudo actualizar", f["resultado"])
		self.assertNotIn("No se pudieron guardar", f["resultado"])
		t = s["tras_refresco_fallido"]
		self.assertEqual((t["llamadas"], t["servidor"], t["sucio_visible"], t["con_importe"], t["tiene_1700"]), ([GUARDAR, LEER], [["Pagos", 1700]], False, 1, True))
		self.assertIn("Costos fijos guardados.", t["resultado"])
