# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2D (instructions-27010104): the Inicio dashboard (Cotizaciones abiertas, Fletes de hoy,
En curso ahora, Terminados recientes, Rentabilidad gated on captured costs, the PETROIntelligence link with its iframe
behind a flag) and the 2C carries (cancelled-trip quotes out of the count and the list, the WhatsApp filter before the
limit, the green Cotizado badge), plus the review fixes of PR #24 (instructions-27010105: the fuel link instead of the
iframe, the explanation of a captured trip without dates or km, the per-state count over NULL and '' legacy rows, the
one-column layout). Every test rolls back."""

import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, flt, formatdate, getdate, today

from enfa_marketplace import cotizaciones as modelo_cot
from enfa_marketplace import inicio as modelo
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import gastos as api_gastos
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2
from enfa_marketplace.tests.test_panel_cotizaciones import BaseCotizaciones
from enfa_marketplace.tests.test_panel_datos import SLUG_T2
from enfa_marketplace.tests.test_public_api import SLUG

STOCK = ("web-sidebar", "sidebar-item", 'href="/rfq"', 'href="/supplier-quotations"', 'href="/purchase-orders"', 'href="/purchase-invoices"')
BLOQUES = ("inicio-cotizaciones", "inicio-hoy", "inicio-curso", "inicio-terminados", "inicio-rentabilidad", "inicio-combustible")


class BaseInicio(BaseCotizaciones):
	# --- helpers -----------------------------------------------------------------------------------------------
	def inicio(self, supplier=None, user=USUARIO_T1):
		return modelo.resumen(supplier or self.t1, user)

	def seccion_inicio(self, html):
		i = html.index('id="inicio"')
		return html[html.rindex("<section", 0, i) : html.index("</section>", i)]

	def bloque(self, html, id_):
		"""One dashboard block (the element carrying the id) up to the next block or the end of the section."""
		sec = self.seccion_inicio(html)
		i = sec.index(f'id="{id_}"')
		ini = sec.rindex("<", 0, i)
		siguiente = sec.find('class="ws-bloque', i)
		return sec[ini : siguiente if siguiente > 0 else len(sec)]

	def viaje_t2(self, **kw):
		"""An awarded trip of t2 (the shared helper awards t1)."""
		v = self.crear_viaje(**kw)
		self.ofertar(v.name, self.t2, self.v2, 15000).aceptar()
		return frappe.get_doc("Viaje", v.name)

	def en_curso(self, viaje, estado=None):
		return self.avanzar_admin(viaje, estado or self.estados[1])

	def cerrar_con_incidencia(self, viaje):
		v = self.entregar(viaje)
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "Sí", "Faltante de origen")
		return frappe.get_doc("Viaje", v.name)

	def gastos_viaje(self, viaje, filas):
		return self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps(filas))

	def nombres(self, bloque):
		return [f["viaje"] for f in bloque["filas"]]

	def moneda(self, valor):
		return frappe.format_value(valor, {"fieldtype": "Currency"})


# ---------------------------------------------------------------- A. 2C carries in the quotes list
class TestCarriesCotizaciones(BaseInicio):
	def test_cotizaciones_de_viaje_cancelado_fuera_y_whatsapp_antes_del_limite(self):
		recibida = self.cotizacion()
		publicada = self.cotizacion(publicar=True)
		cancelada = self.cotizacion(publicar=True)
		frappe.db.set_value("Viaje", cancelada.viaje, "status", "Cancelado")
		self.assertEqual(frappe.db.get_value("Cotizacion Flete", cancelada.name, "estado"), "Enviada")  # the quote never moves
		r = self.resumen()
		self.assertEqual(([f.cotizacion for f in r["filas"]], r["total"], r["ultima"]["cotizacion"], r["truncado"]), ([publicada.name, recibida.name], 2, publicada.name, False))
		self.assertEqual(modelo_cot.contar(self.t1), 2)
		d = self.inicio()["cotizaciones"]
		self.assertEqual((d["total"], d["ultima"]["cotizacion"], d["ultima"]["canal_etiqueta"], [c["etiqueta"] for c in d["canales"]]), (2, publicada.name, "Plugin", ["Plugin", "Portal"]))
		sec = self.seccion(self.html(USUARIO_T1, self.ruta_admin))
		self.assertNotIn(cancelada.name, sec)
		self.assertIn(publicada.name, sec)
		# WhatsApp rows are filtered before the limit: three newer WhatsApp quotes cannot push the carrier's real row out
		for _i in range(3):
			self.cotizacion(origen_publico="WhatsApp")
		with patch.object(modelo_cot, "MAX_COTIZACIONES", 2):
			lista, truncado = modelo_cot.listar(self.t1)
			self.assertEqual(([f.cotizacion for f in lista], truncado), ([publicada.name, recibida.name], True))  # 2 of 2 real rows, at the limit
			r = self.resumen()
			self.assertEqual((r["total"], len(r["filas"]), r["truncado"]), (2, 2, False))
			with patch.object(modelo_cot, "WHATSAPP_VISIBLE", True):
				frappe.db.set_value("Supplier", self.t1, "custom_plan", "Pro")
				r = self.resumen()
				self.assertEqual((r["total"], len(r["filas"]), r["truncado"], r["filas"][0]["canal"]), (5, 2, True, "WhatsApp"))
				self.assertEqual(self.inicio()["cotizaciones"]["total"], 5)
				frappe.db.set_value("Supplier", self.t1, "custom_plan", "Gratis")
				self.assertEqual((modelo_cot.contar(self.t1), self.inicio()["cotizaciones"]["total"]), (2, 2))
		self.assertEqual([f.cotizacion for f in modelo_cot.filas(self.t1)], [publicada.name, recibida.name])
		# the default limit is the module constant read at call time (a patched constant applies)
		self.assertEqual(modelo_cot.resumen(self.t1)["maximo"], modelo_cot.MAX_COTIZACIONES)

	def test_cotizado_verde_y_pastillas_de_estado_despues_de_sus_reglas_base(self):
		q = self.cotizacion(publicar=True)
		self.cotizar(USUARIO_T1, q.viaje, 12000)
		html = self.html(USUARIO_T1, self.ruta_admin)
		estilos = html[: html.index("</style>")]
		for base_, modificador in ((".ws-badge {", ".ws-badge.ws-badge--ok {"), (".ws-badge {", ".ws-badge.ws-badge--inc {"),
		                           (".ws-estado {", ".ws-estado.ws-estado--cot-enviada {"), (".ws-estado {", ".ws-estado.ws-estado--cot-cotizada {")):
			self.assertIn(modificador, estilos, modificador)
			self.assertLess(estilos.index(base_), estilos.index(modificador), modificador)  # declared after the base rule
		for viejo in ("\n  .ws-badge--ok {", "\n  .ws-estado--cot-enviada {", "\n  .ws-estado--cot-cotizada {"):
			self.assertNotIn(viejo, estilos, viejo)  # the earlier, losing declarations are gone
		self.assertIn('class="ws-badge ws-badge--ok"', self.seccion(html))  # the Cotizado cell keeps its markup
		self.assertIn("#047857", estilos[estilos.index(".ws-badge.ws-badge--ok {") :][:120])  # green


# ---------------------------------------------------------------- B. the dashboard
class TestDashboard(BaseInicio):
	def test_bloques_con_datos_propios(self):
		hoy = getdate(today())
		# the empty states of a carrier without quotes or trips (t2, before it gets any below)
		vacio = self.seccion_inicio(self.html(USUARIO_T2, f"/transportista/{SLUG_T2}/admin"))
		for marca in ("No tienes cotizaciones abiertas", "Hoy no tienes cargas programadas", "No tienes viajes en curso", "Sin viajes terminados", "Sin gastos capturados"):
			self.assertIn(marca, vacio, marca)
		self.assertNotIn("<table", vacio)
		q_abierta = self.cotizacion(publicar=True)
		# En espera: loading today (own capture), trip date today without a capture, tomorrow, and today's trip loading tomorrow
		carga_hoy = self.viaje_t1()
		frappe.db.set_value("Viaje", carga_hoy.name, "fecha_carga_hora", f"{hoy} 09:30:00")
		fecha_hoy = self.viaje_t1(fecha=hoy)
		manana = self.viaje_t1(fecha=add_days(hoy, 1))
		carga_manana = self.viaje_t1(fecha=hoy)
		frappe.db.set_value("Viaje", carga_manana.name, "fecha_carga_hora", f"{add_days(hoy, 1)} 08:00:00")
		# En curso, Terminado with and without incidencia, the other carrier's trips
		curso = self.en_curso(self.viaje_t1(), "Cargado")
		cerrado_inc = self.cerrar_con_incidencia(self.viaje_t1())
		entregado = self.entregar(self.viaje_t1())
		ajeno_hoy = self.viaje_t2(fecha=hoy)
		ajeno_curso = self.avanzar_admin(self.viaje_t2(), self.estados[1])
		frappe.db.set_value("Viaje", entregado.name, {"costo_cotizado": 7777.77, "precio_cotizado": 8888.88})
		r = self.inicio()
		self.assertEqual((r["supplier"], r["hoy"], r["dias_recientes"], r["maximo"]), (self.t1, str(hoy), modelo.DIAS_RECIENTES, modelo.MAX_FILAS))
		self.assertEqual((r["cotizaciones"]["total"], r["cotizaciones"]["ultima"]["cotizacion"]), (1, q_abierta.name))
		h = r["fletes_hoy"]
		self.assertEqual((h["total"], sorted(self.nombres(h)), h["truncado"]), (2, sorted([carga_hoy.name, fecha_hoy.name]), False))
		fila_carga = next(f for f in h["filas"] if f["viaje"] == carga_hoy.name)
		self.assertEqual((fila_carga["carga_txt"], fila_carga["bucket"], fila_carga["badge"]), (f"{formatdate(hoy)} 09:30", "espera", "Esperando conductor"))  # the system date format, no timezone
		self.assertEqual(next(f for f in h["filas"] if f["viaje"] == fecha_hoy.name)["carga_txt"], "")  # an empty date is ""
		for fuera in (manana.name, carga_manana.name, curso.name, entregado.name, ajeno_hoy.name):
			self.assertNotIn(fuera, self.nombres(h), fuera)
		c = r["en_curso"]
		self.assertEqual((c["total"], self.nombres(c), c["por_estado"], c["filas"][0]["estado_operativo"]), (1, [curso.name], [{"estado": "Cargado", "n": 1}], "Cargado"))
		self.assertNotIn(ajeno_curso.name, self.nombres(c))
		t = r["terminados"]
		self.assertEqual((t["total"], t["con_incidencias"], sorted(self.nombres(t)), t["dias"]), (2, 1, sorted([cerrado_inc.name, entregado.name]), 30))
		por = {f["viaje"]: f for f in t["filas"]}
		self.assertEqual((por[cerrado_inc.name]["incidencia"], por[cerrado_inc.name]["incidencia_tipo"], por[cerrado_inc.name]["incidencia_txt"], por[cerrado_inc.name]["sub_estado"]), (True, "Faltante de origen", "Incidencia: Faltante de origen", "cerrado"))
		self.assertEqual((por[entregado.name]["incidencia"], por[entregado.name]["incidencia_txt"], por[entregado.name]["sub_estado"], bool(por[entregado.name]["fin_txt"])), (False, "", "cerrar_pendiente", True))
		self.assertEqual((r["rentabilidad"]["sin_gastos"], r["rentabilidad"]["capturados"], r["rentabilidad"]["filas"], r["rentabilidad"]["rentabilidad"]), (True, 0, [], None))
		self.assertEqual((r["combustible"]["url"], r["combustible"]["sandbox"], r["combustible"]["iframe"], r["combustible"]["referrer"]), (modelo.PETRO_URL, "allow-scripts allow-same-origin", False, "strict-origin-when-cross-origin"))
		# the payload never carries the platform's prices
		carga = json.dumps(r, default=str)
		for ausente in ("precio_cliente", "costo_cotizado", "precio_cotizado", "7777.77", "8888.88", "tarifa", "comision_monto"):
			self.assertNotIn(ausente, carga, ausente)
		# the page: the live Inicio block, its sub-blocks with the right trips, no placeholder left (Gastos is live since 2E)
		respuesta = self.pagina(USUARIO_T1, self.ruta_admin)
		self.assertEqual(respuesta.status_code, 200)
		self.assertNotIn("max-age", respuesta.headers.get("Cache-Control", ""))
		self.assertNotIn("Content-Security-Policy", respuesta.headers)  # nothing blocks the embed on our side
		html = respuesta.get_data(as_text=True)
		self.assertNotIn("no such element", html)
		sec = self.seccion_inicio(html)
		self.assertNotIn("ws-soon", sec)
		self.assertEqual(html.count("Próximamente"), 0)  # no placeholder left since 2E (Gastos is live)
		for id_ in BLOQUES:
			self.assertIn(f'id="{id_}"', sec, id_)
		for marca in ("Fletes de hoy", "En curso ahora", "Terminados recientes", "Rentabilidad", "Combustible", 'href="#cotizaciones"', 'href="#inicio-hoy"', "Sin gastos capturados",
		              q_abierta.custom_folio_publico, 'id="menu-inicio"', "Incidencia: Faltante de origen"):  # the tile shows the quote's folio, as the 2C block does
			self.assertIn(marca, sec if not marca.startswith('id="menu') else html, marca)
		self.assertIn(carga_hoy.name, self.bloque(html, "inicio-hoy"))
		self.assertIn(fecha_hoy.name, self.bloque(html, "inicio-hoy"))
		self.assertNotIn(manana.name, self.bloque(html, "inicio-hoy"))
		self.assertIn(curso.name, self.bloque(html, "inicio-curso"))
		self.assertIn("Cargado", self.bloque(html, "inicio-curso"))
		self.assertIn(cerrado_inc.name, self.bloque(html, "inicio-terminados"))
		self.assertIn(entregado.name, self.bloque(html, "inicio-terminados"))
		for ajeno in (ajeno_hoy.name, ajeno_curso.name):
			self.assertNotIn(ajeno, sec, ajeno)
		for ausente in ("7,777.77", "8,888.88", "7777.77", "8888.88"):
			self.assertNotIn(ausente, sec, ausente)
		self.assertEqual(panel.secciones(), [])
		self.assertEqual(panel.seccion_inicio()["id"], "inicio")
		for ausente in STOCK:
			self.assertNotIn(ausente, html, ausente)
		from enfa_marketplace.www.transportista import admin as pagina_admin

		self.assertEqual(pagina_admin.no_cache, 1)
		# review note d of PR #24: one column of blocks at every width and KPI tiles that never exceed the container
		# (nothing cut at 360 px, no sideways scroll at 1280 px; measured with Chromium, tech spec 22.7)
		estilos = html[: html.index("</style>")]
		for regla in (".ws-bloques { display: grid; grid-template-columns: minmax(0, 1fr);", ".ws-kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(220px, 100%), 1fr));",
		              ".ws-bloque .ws-badge--inc { white-space: normal; }"):
			self.assertIn(regla, estilos, regla)
		self.assertNotIn("minmax(300px, 1fr)", estilos)
		# the other carrier sees only its own trips; staff by slug sees t1's dashboard behind the pill
		sec_t2 = self.seccion_inicio(self.html(USUARIO_T2, f"/transportista/{SLUG_T2}/admin"))
		self.assertIn(ajeno_hoy.name, self.bloque(self.html(USUARIO_T2, f"/transportista/{SLUG_T2}/admin"), "inicio-hoy"))
		for propio in (carga_hoy.name, curso.name, cerrado_inc.name):
			self.assertNotIn(propio, sec_t2, propio)
		staff = self.html("Administrator", self.ruta_admin)
		self.assertIn("Vista de staff", staff)
		self.assertIn(carga_hoy.name, self.bloque(staff, "inicio-hoy"))

	def test_combustible_enlace_por_defecto_e_iframe_tras_autorizacion(self):
		"""Review of PR #24 (item 3): framed, the provider answers 403 to its price requests until it authorises our
		domains (VM3 probe of 2027-01-01: top-level 200 with prices; framed 403 with and without a referrer), so the block
		ships the new-tab link and renders no iframe; the iframe code waits behind PETRO_IFRAME_HABILITADO."""
		self.assertFalse(modelo.PETRO_IFRAME_HABILITADO)
		html = self.html(USUARIO_T1, self.ruta_admin)
		b = self.bloque(html, "inicio-combustible")
		self.assertNotIn("<iframe", html)
		self.assertEqual(html.count("petrointelligence.com"), 1)  # the link, nothing else
		enlace = b[b.index("<a ") : b.index(">", b.index("<a ")) + 1]
		for atributo in ('href="https://petrointelligence.com/api/api_precios.html?consulta=nac"', 'target="_blank"', 'rel="noopener noreferrer"', 'id="inicio-combustible-abrir"'):
			self.assertIn(atributo, enlace, atributo)
		for marca in ("Abrir en PETROIntelligence", "Precio promedio nacional", "Fuente", "pestaña nueva"):
			self.assertIn(marca, b, marca)
		self.assertNotIn("se muestra tal cual", b)
		self.assertEqual((self.inicio()["combustible"]["iframe"], self.inicio()["combustible"]["referrer"]), (False, "strict-origin-when-cross-origin"))
		# the flag on (after the provider's authorisation): one iframe with the exact attributes, our origin as referrer
		with patch.object(modelo, "PETRO_IFRAME_HABILITADO", True):
			self.assertTrue(self.inicio()["combustible"]["iframe"])
			html = self.html(USUARIO_T1, self.ruta_admin)
			b = self.bloque(html, "inicio-combustible")
			self.assertEqual(b.count("<iframe"), 1)
			iframe = b[b.index("<iframe") : b.index(">", b.index("<iframe")) + 1]
			for atributo in ('src="https://petrointelligence.com/api/api_precios.html?consulta=nac"', 'title="Precios de combustible, promedio nacional (PETROIntelligence)"',
			                 'sandbox="allow-scripts allow-same-origin"', 'referrerpolicy="strict-origin-when-cross-origin"', 'loading="lazy"'):
				self.assertIn(atributo, iframe, atributo)
			for ausente in ("no-referrer", "allow-top-navigation", "allow-popups", "allow-forms"):
				self.assertNotIn(ausente, iframe, ausente)
			self.assertIn('rel="noopener noreferrer"', b)  # the link stays under the iframe
			self.assertIn("se muestra tal cual", b)
			self.assertEqual(html.count("petrointelligence.com"), 2)  # the iframe and the link
		# not on the dashboard (owner): the page status / verification badge, the cotizador copy-link block
		sec = self.seccion_inicio(html)
		for ausente in ("Estado de tu página", "verificación", "Verificación", "Copiar enlace", "cotizador", "widget.js"):
			self.assertNotIn(ausente, sec, ausente)

	def test_en_curso_cuenta_por_estado_con_legado_nulo_y_vacio(self):
		"""Review note c of PR #24: legacy En Transito rows carry estado_operativo NULL or '' (mixed); the count per state
		groups them once, in SQL, and adds up to the total."""
		cargado = self.en_curso(self.viaje_t1(), "Cargado")
		nulo, vacio = self.viaje_t1(), self.viaje_t1()
		frappe.db.set_value("Viaje", nulo.name, {"status": "En Transito", "estado_operativo": None}, update_modified=False)
		frappe.db.set_value("Viaje", vacio.name, {"status": "En Transito", "estado_operativo": ""}, update_modified=False)
		self.assertEqual(frappe.db.sql("select count(*) from `tabViaje` where name = %s and estado_operativo is null", (nulo.name,))[0][0], 1)
		self.assertEqual(frappe.db.get_value("Viaje", vacio.name, "estado_operativo"), "")
		c = self.inicio()["en_curso"]
		self.assertEqual((c["total"], sorted(self.nombres(c))), (3, sorted([cargado.name, nulo.name, vacio.name])))
		self.assertEqual(c["por_estado"], [{"estado": "Cargado", "n": 1}, {"estado": "En Transito", "n": 2}])
		self.assertEqual(sum(e["n"] for e in c["por_estado"]), c["total"])
		self.assertEqual({f["viaje"]: f["estado_operativo"] for f in c["filas"]}[nulo.name], "En Transito")  # the rows' own label
		sec = self.seccion_inicio(self.html(USUARIO_T1, self.ruta_admin))
		self.assertIn("Cargado: 1 · En Transito: 2", sec)

	def test_rentabilidad_vacia_y_con_gastos(self):
		v = self.viaje_t1(tarifa=20000)
		comision = flt(v.comision_monto)
		otro = self.viaje_t1(tarifa=18000)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": 30000}]))
		frappe.db.set_value("Viaje", v.name, "fecha_entrega", add_days(getdate(v.fecha), 1))  # 2 days → 2000 of fixed costs
		# fixed costs alone are no capture (F2); a zero-amount row neither (D3)
		self.gastos_viaje(otro, [{"concepto": "Casetas", "importe": 0}])
		r = self.inicio()["rentabilidad"]
		self.assertEqual((r["sin_gastos"], r["capturados"], r["considerados"], r["filas"], r["ingreso"], r["costo"], r["rentabilidad"], r["margen_pct"]), (True, 0, 0, [], None, None, None, None))
		b = self.bloque(self.html(USUARIO_T1, self.ruta_admin), "inicio-rentabilidad")
		self.assertIn("Sin gastos capturados", b)
		self.assertNotIn("$", b)
		# a per-trip row above zero: the figures, on the net (Option A), never precio_cliente
		self.gastos_viaje(v, [{"concepto": "Combustible", "importe": 1200}])
		r = self.inicio()["rentabilidad"]
		ingreso = flt(20000 - comision, 2)
		self.assertEqual((r["sin_gastos"], r["capturados"], r["considerados"], len(r["filas"]), r["truncado"], r["estimado_por_km"]), (False, 1, 1, 1, False, False))
		self.assertEqual((r["ingreso"], r["costo"], r["rentabilidad"], r["margen_pct"]), (ingreso, 3200.0, flt(ingreso - 3200, 2), flt((ingreso - 3200) / ingreso * 100, 1)))
		f = r["filas"][0]
		self.assertEqual((f["viaje"], f["ingreso"], f["costo"], f["rentabilidad"], f["nota_prorrateo"]), (v.name, ingreso, 3200.0, flt(ingreso - 3200, 2), None))
		for ausente in ("tarifa", "comision_monto", "precio_cliente"):
			self.assertNotIn(ausente, f, ausente)
		html = self.html(USUARIO_T1, self.ruta_admin)
		b = self.bloque(html, "inicio-rentabilidad")
		for marca in (self.moneda(ingreso), self.moneda(3200), self.moneda(flt(ingreso - 3200, 2)), v.name, "Ingreso por viaje", "%"):
			self.assertIn(marca, b, marca)
		self.assertNotIn("Sin gastos capturados", b)
		if comision:
			self.assertNotIn(self.moneda(20000), b)  # precio_cliente = tarifa on a Marketplace trip: never shown
		self.assertNotIn(otro.name, b)  # no capture, no row
		# with the fee shown the row carries tarifa and comision too (Option A, on)
		self.mostrar_comision(1)
		try:
			f = self.inicio()["rentabilidad"]["filas"][0]
			self.assertEqual((f["tarifa"], f["comision_monto"], f["ingreso"]), (20000.0, comision, ingreso))
			self.assertIn(self.moneda(20000), self.bloque(self.html(USUARIO_T1, self.ruta_admin), "inicio-rentabilidad"))
		finally:
			self.mostrar_comision(0)
		# review note a of PR #24: a captured trip without dates or km cannot prorate the fixed costs, so it has no
		# rentabilidad; its row and the block say why instead of a bare "—", and the sums skip it
		self.gastos_viaje(otro, [{"concepto": "Casetas", "importe": 300}])
		r = self.inicio()["rentabilidad"]
		self.assertEqual((r["sin_gastos"], r["capturados"], r["considerados"], r["sin_calculo"], r["sin_prorrateo"], len(r["filas"])), (False, 2, 1, 1, 1, 2))
		f_otro = next(f for f in r["filas"] if f["viaje"] == otro.name)
		self.assertEqual((f_otro["rentabilidad"], f_otro["costo"], f_otro["costo_parcial"], f_otro["motivo"], f_otro["motivo_txt"]), (None, 300.0, True, "sin_prorrateo", "sin fechas ni km; no se puede prorratear"))
		f_v = next(f for f in r["filas"] if f["viaje"] == v.name)
		self.assertEqual((f_v["motivo"], f_v["motivo_txt"], f_v["costo_parcial"]), (None, "", False))
		self.assertEqual((r["ingreso"], r["costo"], r["rentabilidad"]), (ingreso, 3200.0, flt(ingreso - 3200, 2)))
		b = self.bloque(self.html(USUARIO_T1, self.ruta_admin), "inicio-rentabilidad")
		for marca in ("sin fechas ni km; no se puede prorratear", "1 viaje(s) con gastos sin fechas ni km", "(sin fijos)", 'id="inicio-rentabilidad-sin-prorrateo"', self.moneda(300)):
			self.assertIn(marca, b, marca)
		# the advice is one the carrier can follow: the unload date-time of the trip page does not feed the proration, the
		# delivery date (set when the trip is marked Entregado) does
		self.assertIn("que se registra al marcar el viaje como Entregado", b)
		self.assertNotIn("en el detalle del flete", b)
		frappe.db.set_value("Viaje", otro.name, {"fecha_carga_hora": f"{otro.fecha} 08:00:00", "fecha_descarga_hora": f"{otro.fecha} 18:00:00"})
		self.assertEqual(self.inicio()["rentabilidad"]["sin_prorrateo"], 1)
		frappe.db.set_value("Viaje", otro.name, "fecha_entrega", otro.fecha)
		self.assertEqual(self.inicio()["rentabilidad"]["sin_prorrateo"], 0)
		frappe.db.set_value("Viaje", otro.name, "fecha_entrega", None)
		# the km fallback is flagged; the cap counts by query and says it truncates
		frappe.db.set_value("Viaje", otro.name, {"distancia_km": 600, "fecha_entrega": None})
		self.gastos_viaje(otro, [{"concepto": "Casetas", "importe": 300}])
		r = self.inicio()["rentabilidad"]
		self.assertEqual((r["capturados"], r["considerados"], r["estimado_por_km"], r["sin_calculo"], r["sin_prorrateo"]), (2, 2, True, 0, 0))
		self.assertNotIn("sin fechas ni km", self.bloque(self.html(USUARIO_T1, self.ruta_admin), "inicio-rentabilidad"))
		with patch.object(modelo, "MAX_RENTABILIDAD", 1):
			r = self.inicio()["rentabilidad"]
			self.assertEqual((r["capturados"], r["considerados"], len(r["filas"]), r["truncado"]), (2, 1, 1, True))
		# a cancelled trip's costs are out (the trip leaves every bucket)
		frappe.db.set_value("Viaje", otro.name, "status", "Cancelado")
		self.assertEqual(self.inicio()["rentabilidad"]["capturados"], 1)
