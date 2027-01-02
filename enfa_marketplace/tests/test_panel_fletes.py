# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2B-2 (instructions-26123102): the Fletes buckets (Option C), the Kanban moves, the
flete detail and its page, the closing UI wiring, and the carries (dates without timezone, R1 / R2, the document cap,
the slug for users with several carriers); the review fixes of instructions-26123103 (F1 the cancelled page, F2 fixed costs
alone are no capture, F3 unsaved cost rows, Option A prices, R2 on ids, the Kanban anchors). Every test rolls back."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from unittest.mock import patch

import frappe
from frappe.utils import add_days, flt, today

from enfa_marketplace import comisiones, gastos
from enfa_marketplace import fletes as modelo
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace import portal
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import conductores as api_conductores
from enfa_marketplace.api import fletes as api_fletes
from enfa_marketplace.api import gastos as api_gastos
from enfa_marketplace.api import transportista as api_transportista
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2
from enfa_marketplace.tests.test_panel_datos import PDF, SLUG_T2, BaseDatos
from enfa_marketplace.tests.test_public_api import SLUG

RUTAS_STOCK_SUPPLIER = ("/rfq", "/supplier-quotations", "/purchase-orders", "/purchase-invoices")
ROTO = "a\ud800b"  # a lone surrogate: a broken JSON escape (R2)


class BaseFletes(BaseDatos):
	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("ENFA Settings", "exigir_conductor", 0)
		frappe.db.set_single_value("ENFA Settings", "exigir_conductor_desde", None)
		frappe.clear_cache(doctype="ENFA Settings")
		self.estados = modelo.estados_operativos()
		self.flete_url = f"/transportista/{SLUG}/flete/"

	# --- helpers -----------------------------------------------------------------------------------------------
	def pagina(self, usuario, ruta):
		"""The in-process render of BaseDatos plus the query string in form_dict (set_request does not parse it; a real
		request has it from frappe.app.init_request)."""
		from urllib.parse import parse_qsl, urlsplit

		from frappe.utils import set_request
		from frappe.website.serve import get_response

		partes = urlsplit(ruta)
		frappe.set_user(usuario)
		frappe.flags.redirect_location = None
		set_request(method="GET", path=ruta)
		frappe.local.form_dict = frappe._dict(parse_qsl(partes.query))
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def html(self, usuario, ruta, status=200):
		"""BaseDatos.html plus the guard of review F1: no template placeholder ever renders (Frappe's Jinja prints
		"{{ no such element: ... }}" for a missing key instead of failing)."""
		html = super().html(usuario, ruta, status)
		self.assertNotIn("no such element", html, ruta)
		return html

	def listas(self, usuario=USUARIO_T1, slug=SLUG):
		return self.como(usuario, api_fletes.fletes, slug)

	def detalle(self, usuario, viaje, **kw):
		return self.como(usuario, api_fletes.flete, viaje, **kw)

	def mover(self, usuario, viaje, destino, **kw):
		frappe.local.response.pop("http_status_code", None)
		try:
			return self.como(usuario, api_fletes.mover_flete, viaje, destino, **kw)
		finally:
			frappe.local.response.pop("http_status_code", None)

	def avanzar_admin(self, viaje, estado):
		doc = frappe.get_doc("Viaje", viaje if isinstance(viaje, str) else viaje.name)
		doc.estado_operativo = estado
		doc.save()
		return frappe.get_doc("Viaje", doc.name)

	def cerrar(self, viaje):
		"""Deliver, add an evidencia and close as the carrier."""
		v = self.entregar(viaje)
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No")
		return frappe.get_doc("Viaje", v.name)

	def exigir(self, activo):
		ajustes = frappe.get_single("ENFA Settings")
		ajustes.exigir_conductor = activo
		ajustes.save()
		frappe.clear_cache(doctype="ENFA Settings")

	def conductor(self, supplier=None, **kw):
		datos = {"doctype": "Driver", "naming_series": "HR-DRI-.YYYY.-", "full_name": "Zz Operador Fletes", "status": "Active",
		         "transporter": supplier or self.t1, "cell_number": "+5215511223355", "license_number": "LIC-ZZ-FLETES",
		         "issuing_date": add_days(today(), -400), "expiry_date": add_days(today(), 365), "custom_rfc": "ZZOF900101AB1",
		         "custom_apto_medico_vence": add_days(today(), 200)}
		datos.update(kw)
		return frappe.get_doc(datos).insert(ignore_permissions=True)

	def bucket_de(self, r, viaje):
		for b in modelo.BUCKETS:
			if any(f["viaje"] == viaje for f in r["buckets"][b]):
				return b
		return None


# ---------------------------------------------------------------- A. buckets (Option C)
class TestBuckets(BaseFletes):
	def test_mapeo_opcion_c(self):
		e = self.estados
		self.assertEqual(e[0], "Adjudicado")
		self.assertEqual(e[-1], "Entregado")
		self.assertEqual(modelo.estados_en_curso(e), ("En camino a recolección", "En espera de carga", "Cargado", "En camino a destino", "En destino", "Descargando"))
		# the mapping as a function: awarded trips by state, excluded statuses, unawarded trips
		self.assertEqual(modelo.bucket("Asignado", "Adjudicado"), "espera")
		for estado in modelo.estados_en_curso(e):
			self.assertEqual(modelo.bucket("En Transito", estado), "curso", estado)
		self.assertEqual(modelo.bucket("Entregado", "Entregado"), "terminado")
		self.assertEqual(modelo.bucket("Cerrado", "Entregado"), "terminado")
		for status in ("Borrador", "Cancelado"):
			self.assertIsNone(modelo.bucket(status, "Adjudicado"), status)
			self.assertIsNone(modelo.bucket(status, "Cargado"), status)
		self.assertIsNone(modelo.bucket("Abierto", "", adjudicado=False))
		self.assertIsNone(modelo.bucket("Asignado", "Adjudicado", adjudicado=False))
		self.assertEqual((modelo.sub_estado("Entregado", "terminado"), modelo.sub_estado("Cerrado", "terminado"), modelo.sub_estado("Asignado", "espera")), ("cerrar_pendiente", "cerrado", None))
		self.assertEqual(modelo.siguientes("Asignado", "Adjudicado", e), e[1:])
		self.assertEqual(modelo.siguientes("En Transito", "Descargando", e), ["Entregado"])
		self.assertEqual((modelo.siguientes("Entregado", "Entregado", e), modelo.siguientes("Cerrado", "Entregado", e), modelo.siguientes("Cancelado", "Cargado", e)), ([], [], []))
		# real trips of t1 in every state
		espera = self.viaje_t1()
		curso = {estado: self.avanzar_admin(self.viaje_t1(), estado) for estado in modelo.estados_en_curso(e)}
		entregado = self.entregar(self.viaje_t1())
		cerrado = self.cerrar(self.viaje_t1())
		cancelado = self.viaje_t1()
		frappe.db.set_value("Viaje", cancelado.name, "status", "Cancelado")
		abierto = self.crear_viaje()
		borrador = self.crear_viaje(status="Borrador")
		r = self.listas()
		self.assertEqual(self.bucket_de(r, espera.name), "espera")
		for estado, v in curso.items():
			self.assertEqual(self.bucket_de(r, v.name), "curso", estado)
			self.assertEqual(frappe.db.get_value("Viaje", v.name, "status"), "En Transito")
		self.assertEqual((self.bucket_de(r, entregado.name), self.bucket_de(r, cerrado.name)), ("terminado", "terminado"))
		for ajeno in (cancelado.name, abierto.name, borrador.name):
			self.assertIsNone(self.bucket_de(r, ajeno), ajeno)
		self.assertEqual(r["conteos"], {"espera": 1, "curso": 6, "terminado": 2})
		self.assertEqual(len(r["filas"]), 9)
		# Terminado splits: Entregado → cierre pendiente; Cerrado → cerrado
		por_viaje = {f["viaje"]: f for f in r["filas"]}
		self.assertEqual((por_viaje[entregado.name]["sub_estado"], por_viaje[entregado.name]["sub_estado_etiqueta"]), ("cerrar_pendiente", "Cierre pendiente"))
		self.assertEqual((por_viaje[cerrado.name]["sub_estado"], por_viaje[cerrado.name]["final"], por_viaje[cerrado.name]["editable"]), ("cerrado", True, False))
		self.assertEqual((por_viaje[espera.name]["siguientes"], por_viaje[espera.name]["editable"]), (e[1:], True))
		self.assertEqual(por_viaje[curso["Cargado"].name]["siguientes"], e[e.index("Cargado") + 1 :])
		# the unawarded trip stays in Viajes Abiertos
		self.assertIn(abierto.name, [v.name for v in portal.viajes_para_transportista(self.t1)[0]])
		# the rows carry no money
		plano = json.dumps(r, default=str)
		for oculto in ("tarifa", "comision", "precio_cliente", "costo_cotizado", "precio_cotizado"):
			self.assertNotIn(oculto, plano, oculto)
		# the Kanban columns: every state in order, then Cerrado (cards only)
		self.assertEqual([c["estado"] for c in r["columnas"]], e + ["Cerrado"])
		self.assertEqual([c["bucket"] for c in r["columnas"]], ["espera"] + ["curso"] * 6 + ["terminado", "terminado"])
		self.assertEqual([c["destino"] for c in r["columnas"]][-2:], [True, False])
		self.assertEqual((r["estados"], r["en_curso"], r["conductor_exigido"]), (e, list(modelo.estados_en_curso(e)), False))

	def test_propiedad_solo_propios_y_403(self):
		mio = self.viaje_t1()
		otro = self.crear_viaje(destino="Torreón, Coah.")
		self.ofertar(otro.name, self.t2, self.v2, 15000).aceptar()  # t2's trip
		abierto = self.crear_viaje()
		r = self.listas()
		self.assertEqual([f["viaje"] for f in r["filas"]], [mio.name])
		self.assertEqual([f["viaje"] for f in self.listas(USUARIO_T2, SLUG_T2)["filas"]], [otro.name])
		# detail: own 200, another carrier's trip 403, unawarded 403, unknown 404; the lists of another carrier 403
		self.assertEqual(self.detalle(USUARIO_T1, mio.name)["viaje"], mio.name)
		self.assertRaises(frappe.PermissionError, self.detalle, USUARIO_T1, otro.name)
		self.assertRaises(frappe.PermissionError, self.detalle, USUARIO_T1, abierto.name)
		self.assertRaises(frappe.DoesNotExistError, self.detalle, USUARIO_T1, "VIA-0000-99999")
		self.assertRaises(frappe.PermissionError, self.listas, USUARIO_T2, SLUG)
		self.assertRaises(frappe.PermissionError, self.mover, USUARIO_T1, otro.name, "curso")
		self.assertRaises(frappe.PermissionError, self.mover, USUARIO_T2, mio.name, "curso")
		# staff by slug sees the carrier's lists and detail; guest and a user without a carrier are refused
		sm = self.usuario_sistema("zz.fletes.sm@test.enfa", ["System Manager"])
		self.assertEqual([f["viaje"] for f in self.listas(sm, SLUG)["filas"]], [mio.name])
		self.assertEqual(self.detalle(sm, mio.name, slug=SLUG)["viaje"], mio.name)
		self.assertRaises(frappe.DoesNotExistError, self.listas, sm, "no-existe-zz")
		self.assertRaises(frappe.PermissionError, self.listas, "Guest", SLUG)
		suelto = self.usuario_web("zz.fletes.suelto@test.enfa", ["Supplier"])
		self.assertRaises(frappe.PermissionError, self.listas, suelto, SLUG)
		for m in (api_fletes.fletes, api_fletes.flete, api_fletes.mover_flete):
			self.assertNotIn(m, frappe.guest_methods)

	def test_badge_esperando_conductor_y_guardia(self):
		antes = self.viaje_t1()  # awarded before any switch-on
		fila = {f["viaje"]: f for f in self.listas()["filas"]}[antes.name]
		self.assertEqual((fila["esperando_conductor"], fila["badge"], fila["conductor_requerido"], fila["conductor_nombre"]), (True, "Esperando conductor", False, None))
		d = self.detalle(USUARIO_T1, antes.name)
		self.assertEqual((d["esperando_conductor"], d["conductor_requerido"], d["conductor_exigido"], d["operador"]), (True, False, False, {"conductor": None, "nombre": None}))
		self.assertEqual([c["name"] for c in d["conductores"]], [])  # no drivers yet, the selector is empty
		# the switch goes on: trips awarded from now on need a driver; the older one is exempt
		self.exigir(1)
		despues = self.viaje_t1()
		filas = {f["viaje"]: f for f in self.listas()["filas"]}
		self.assertEqual((filas[antes.name]["conductor_requerido"], filas[despues.name]["conductor_requerido"]), (False, True))
		self.assertTrue(self.listas()["conductor_exigido"])
		d = self.detalle(USUARIO_T1, despues.name)
		self.assertEqual((d["conductor_requerido"], d["conductor_exigido"], d["esperando_conductor"]), (True, True, True))
		# a driver clears the badge and the guard; the selector lists the carrier's drivers
		conductor = self.conductor()
		r = self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=despues.name, conductor=conductor.name)
		self.assertTrue(r["ok"])
		fila = {f["viaje"]: f for f in self.listas()["filas"]}[despues.name]
		self.assertEqual((fila["esperando_conductor"], fila["badge"], fila["conductor_requerido"], fila["conductor_nombre"]), (False, None, False, "Zz Operador Fletes"))
		d = self.detalle(USUARIO_T1, despues.name)
		self.assertEqual((d["operador"]["conductor"], d["operador"]["nombre"], [c["name"] for c in d["conductores"]]), (conductor.name, "Zz Operador Fletes", [conductor.name]))
		# the list-side rule agrees with conductores.conductor_requerido
		self.assertEqual(modelo.requiere_conductor(None, "2026-12-31 10:00:00", "2026-12-31 09:00:00"), True)
		self.assertEqual(modelo.requiere_conductor(None, "2026-12-31 08:00:00", "2026-12-31 09:00:00"), False)
		self.assertEqual((modelo.requiere_conductor("X", "2026-12-31 10:00:00", "2026-12-31 09:00:00"), modelo.requiere_conductor(None, None, "2026-12-31 09:00:00"), modelo.requiere_conductor(None, "2026-12-31 10:00:00", None)), (False, False, False))

	def test_filas_sin_estado_operativo_se_colocan_por_status(self):
		"""A trip saved before the operational state existed is placed by its tracking status (TEST has none)."""
		espera = self.viaje_t1()
		curso = self.avanzar_admin(self.viaje_t1(), "Cargado")
		frappe.db.set_value("Viaje", espera.name, "estado_operativo", "", update_modified=False)
		frappe.db.set_value("Viaje", curso.name, "estado_operativo", "", update_modified=False)
		r = self.listas()
		por_viaje = {f["viaje"]: f for f in r["filas"]}
		self.assertEqual((por_viaje[espera.name]["bucket"], por_viaje[espera.name]["estado_operativo"], por_viaje[espera.name]["siguientes"]), ("espera", "Adjudicado", self.estados[1:]))
		self.assertEqual((por_viaje[curso.name]["bucket"], por_viaje[curso.name]["estado_operativo"], por_viaje[curso.name]["siguientes"]), ("curso", "En Transito", self.estados[1:]))
		self.assertEqual(modelo.bucket("Entregado", "", True), "terminado")
		self.assertIsNone(modelo.bucket("Abierto", "", True))


# ---------------------------------------------------------------- B. Kanban moves
class TestKanban(BaseFletes):
	def test_avanza_hacia_adelante_y_nombra_el_primer_estado_en_curso(self):
		v = self.viaje_t1()
		r = self.mover(USUARIO_T1, v.name, "curso", nota="Salió a recolección")
		self.assertEqual((r["ok"], r["estado_operativo"], r["bucket"], r["status"], r["sub_estado"]), (True, "En camino a recolección", "curso", "En Transito", None))
		doc = frappe.get_doc("Viaje", v.name)
		self.assertEqual((doc.estado_operativo, doc.status), ("En camino a recolección", "En Transito"))
		fila = doc.bitacora_operativa[-1]
		self.assertEqual((fila.estado_anterior, fila.estado_nuevo, fila.nota, fila.origen, fila.usuario), ("Adjudicado", "En camino a recolección", "Salió a recolección", "Panel del transportista", USUARIO_T1))
		# a later state by name (steps may be skipped); the same state is a no-op without a log row
		n = len(doc.bitacora_operativa)
		r = self.mover(USUARIO_T1, v.name, "En destino")
		self.assertEqual((r["ok"], r["estado_operativo"], r["siguientes"]), (True, "En destino", ["Descargando", "Entregado"]))
		r = self.mover(USUARIO_T1, v.name, "En destino")
		self.assertEqual((r["ok"], r["estado_operativo"]), (True, "En destino"))
		self.assertEqual(len(frappe.get_doc("Viaje", v.name).bitacora_operativa), n + 1)
		# a bucket drop onto "espera" from Adjudicado is the same state: a no-op too
		w = self.viaje_t1()
		self.assertEqual(self.mover(USUARIO_T1, w.name, "espera")["estado_operativo"], "Adjudicado")
		self.assertEqual(modelo.estado_destino("curso", self.estados), "En camino a recolección")
		self.assertEqual(modelo.estado_destino("terminado", self.estados), "Entregado")
		self.assertEqual(modelo.estado_destino("Cargado", self.estados), "Cargado")

	def test_terminado_pone_entregado_con_cierre_pendiente_nunca_cerrado(self):
		v = self.viaje_t1()
		r = self.mover(USUARIO_T1, v.name, "terminado")
		self.assertEqual((r["ok"], r["estado_operativo"], r["status"], r["bucket"], r["sub_estado"], r["cerrable"], r["evidencias"]), (True, "Entregado", "Entregado", "terminado", "cerrar_pendiente", False, 0))
		doc = frappe.get_doc("Viaje", v.name)
		self.assertEqual((doc.status, bool(doc.fecha_entrega), doc.fecha_cierre, doc.cerrado_por), ("Entregado", True, None, None))
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["entregado"], d["cerrable"], d["final"], d["editable"], d["siguientes"]), (True, False, False, True, []))
		self.subir(USUARIO_T1, v.name)
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["cerrable"], d["evidencias"], d["status"]), (True, 1, "Entregado"))  # still not Cerrado: the closing flow decides
		# a drop onto Entregado by name from the middle of the lifecycle
		w = self.avanzar_admin(self.viaje_t1(), "Cargado")
		r = self.mover(USUARIO_T1, w.name, "Entregado")
		self.assertEqual((r["status"], r["sub_estado"]), ("Entregado", "cerrar_pendiente"))

	def test_cerrado_solo_por_el_flujo_de_cierre_y_finales_no_se_mueven(self):
		v = self.entregar(self.viaje_t1())
		for destino in ("Cerrado", "cerrado"):
			r = self.mover(USUARIO_T1, v.name, destino)
			self.assertEqual(r["error"], "cierre_requerido", destino)
			self.assertIn("cierra el viaje desde su detalle", r["mensaje"])
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "status"), "Entregado")
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No")
		r = self.mover(USUARIO_T1, v.name, "Entregado")
		self.assertEqual((r["error"], r["status"]), ("viaje_final", "Cerrado"))
		self.assertIn("ya no se mueve", r["mensaje"])
		c = self.viaje_t1()
		frappe.db.set_value("Viaje", c.name, "status", "Cancelado")
		r = self.mover(USUARIO_T1, c.name, "curso")
		self.assertEqual((r["error"], r["status"]), ("viaje_final", "Cancelado"))
		self.assertEqual(frappe.db.get_value("Viaje", c.name, "estado_operativo"), "Adjudicado")

	def test_retroceso_bloqueado_con_pista_de_correccion(self):
		v = self.avanzar_admin(self.viaje_t1(), "Cargado")
		for atras in ("Adjudicado", "En camino a recolección", "espera", "curso"):
			r = self.mover(USUARIO_T1, v.name, atras)
			self.assertEqual((r["error"], r["estado_actual"]), ("transicion_invalida", "Cargado"), atras)
			self.assertIn("Solicitud Corrección Estado Viaje", r["mensaje"])
			self.assertEqual((r["correccion"]["doctype"], r["correccion"]["puede_solicitar"]), ("Solicitud Correccion Estado Viaje", False))
			self.assertIn(v.name, r["correccion"]["url"])
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Cargado")
		# an unknown state, and crafted input
		r = self.mover(USUARIO_T1, v.name, "Volando")
		self.assertEqual((r["error"], r["estado"]), ("estado_invalido", "Volando"))
		self.assertIn("debe ser texto", str(self.assert400(self.mover, USUARIO_T1, v.name, 5)))
		self.assertIn("debe ser texto", str(self.assert400(self.mover, USUARIO_T1, v.name, "Entregado", nota=["x"])))
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Cargado")
		# a Transportista Admin of the carrier gets the Desk link
		admin = self.usuario_sistema("zz.fletes.tadmin@test.enfa", ["Transportista Admin"])
		frappe.db.set_value("User", admin, "custom_transportista", self.t1)
		frappe.set_user(admin)
		try:
			self.assertTrue(api_fletes.correccion(v.name)["puede_solicitar"])
		finally:
			frappe.set_user("Administrator")

	def test_guardia_conductor_requerido_con_interruptor(self):
		self.exigir(1)
		v = self.viaje_t1()  # awarded after the switch-on
		r = self.mover(USUARIO_T1, v.name, "curso")
		self.assertEqual((r["error"], r["viaje"]), ("conductor_requerido", v.name))
		self.assertIn("Asigna un conductor", r["mensaje"])
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Adjudicado")
		r = self.mover(USUARIO_T1, v.name, "Entregado")  # skipping steps is blocked the same way
		self.assertEqual(r["error"], "conductor_requerido")
		conductor = self.conductor()
		self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=v.name, conductor=conductor.name)
		r = self.mover(USUARIO_T1, v.name, "curso")
		self.assertEqual((r["ok"], r["estado_operativo"], r["avisos"]), (True, "En camino a recolección", []))
		# with the switch off a trip without a driver moves on, with the warning (review F4)
		self.exigir(0)
		w = self.viaje_t1()
		r = self.mover(USUARIO_T1, w.name, "curso")
		self.assertEqual((r["ok"], r["estado_operativo"]), (True, "En camino a recolección"))
		self.assertEqual([a["codigo"] for a in r["avisos"]], ["sin_conductor"])
		self.assertEqual(frappe.get_doc("Viaje", w.name).status, "En Transito")

	def test_slug_en_movimientos_para_usuarios_con_varios_transportistas(self):
		v = self.viaje_t1()
		self.segunda_fila()  # USUARIO_T1 now has rows on t1 and t2
		self.fijar(self.t1, politica=1)  # t1 allows multi-carrier users; t2 does not
		# the Kanban move, the trip API and the older buttons: 403 without a slug, fine with the carrier's slug
		self.assertRaises(portal.ParteAmbigua, self.mover, USUARIO_T1, v.name, "curso")  # viaje_propio → supplier_del_usuario() → ambiguous
		r = self.mover(USUARIO_T1, v.name, "curso", slug=SLUG)
		self.assertEqual((r["ok"], r["estado_operativo"]), (True, "En camino a recolección"))
		w = self.viaje_t1()  # created as Administrator: the carrier user holds no Viaje create
		frappe.set_user(USUARIO_T1)
		try:
			r = api_transportista.actualizar_estado_operativo(v.name, "Cargado")
			self.assertEqual((r["error"], frappe.local.response.http_status_code), ("multi_transportista", 403))
			frappe.local.response.pop("http_status_code", None)
			r = api_transportista.actualizar_estado_operativo(v.name, "Cargado", slug=SLUG)
			self.assertEqual((r["ok"], r["estado_operativo"], r["status"]), (True, "Cargado", "En Transito"))
			r = api_transportista.actualizar_estado_operativo(v.name, "En destino", slug=SLUG_T2)  # t2's slug is not allowed for this user
			self.assertEqual((r["error"], frappe.local.response.http_status_code), ("multi_transportista", 403))
			frappe.local.response.pop("http_status_code", None)
			self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Cargado")
			self.assertRaises(portal.ParteAmbigua, portal.actualizar_estado_viaje, w.name, "En Transito")
			self.assertEqual(portal.actualizar_estado_viaje(w.name, "En Transito", slug=SLUG), "En Transito")
		finally:
			frappe.local.response.pop("http_status_code", None)
			frappe.set_user("Administrator")
		# the slug of another carrier the user has no row on → 403, not a move
		self.assertRaises(frappe.PermissionError, self.mover, USUARIO_T2, v.name, "En destino", slug=SLUG)
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Cargado")


# ---------------------------------------------------------------- C. flete detail
class TestDetalle(BaseFletes):
	def test_costo_es_gastos_e_ingreso_es_el_neto(self):
		v = self.viaje_t1(tarifa=20000)
		comision = flt(v.comision_monto)
		self.assertTrue(comision > 0)
		frappe.db.set_value("Viaje", v.name, {"precio_cliente": 777777, "costo_cotizado": 123456, "precio_cotizado": 654321, "distancia_km": 1000})
		try:
			self.mostrar_comision(0)
			d = self.detalle(USUARIO_T1, v.name)
			self.assertEqual((d["costo"]["sin_gastos"], d["costo"]["total"], d["rentabilidad"]), (True, None, None))  # the empty state, never a fake number
			self.assertEqual((d["ingreso"]["etiqueta"], d["ingreso"]["monto"], d["ingreso"]["mostrar_comision"], d["ingreso"]["base"]), ("Ingreso por viaje", flt(20000 - comision, 2), False, "ingreso"))
			plano = json.dumps(d, default=str)
			for oculto in ('"tarifa"', "comision_monto", "777777", "123456", "654321", "precio_cliente", "costo_cotizado", "precio_cotizado"):
				self.assertNotIn(oculto, plano, oculto)
			# F2 (Comet, PR #22): fixed costs alone are not a capture, even when they could be prorated (km 1000 here): Costo
			# keeps "Sin gastos capturados" and Rentabilidad stays empty until a per-trip row above zero exists
			self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": 30000}]))
			d = self.detalle(USUARIO_T1, v.name)
			self.assertEqual((d["costo"]["sin_gastos"], d["costo"]["total"], d["costo"]["fijo_prorrateado"], d["rentabilidad"]), (True, None, 2000.0, None))
			self.assertFalse(gastos.rentabilidad(v.name)["capturado"])
			self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Combustible", "importe": 0}, {"concepto": "Casetas"}]))  # blank and zero rows: still nothing (D3)
			self.assertTrue(self.detalle(USUARIO_T1, v.name)["costo"]["sin_gastos"])
			# costs captured: Costo = variable + prorated fixed (by km while undelivered)
			self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Combustible", "importe": 1200}, {"concepto": "Casetas", "importe": 300}]))
			d = self.detalle(USUARIO_T1, v.name)
			c = d["costo"]
			self.assertEqual((c["sin_gastos"], c["variable"], c["fijo_prorrateado"], c["base_prorrateo"], c["total"], c["nota_prorrateo"]), (False, 1500.0, 2000.0, "km", 3500.0, "estimado por km; faltan fechas"))
			self.assertEqual(d["rentabilidad"], flt(20000 - comision - 3500, 2))
			self.assertEqual([(g["concepto"], flt(g["importe"])) for g in d["gastos"]], [("Combustible", 1200.0), ("Casetas", 300.0)])
			self.assertEqual(d["catalogo"]["conceptos_viaje"][0], "Llantas")
			# the fee shown: tarifa and comision_monto appear next to the net
			self.mostrar_comision(1)
			d = self.detalle(USUARIO_T1, v.name)
			self.assertEqual((d["ingreso"]["mostrar_comision"], d["ingreso"]["tarifa"], d["ingreso"]["comision_monto"], d["ingreso"]["monto"]), (True, 20000.0, comision, flt(20000 - comision, 2)))
			self.assertNotIn("777777", json.dumps(d, default=str))  # precio_cliente never, flag or no flag
		finally:
			self.mostrar_comision(0)
		# a Reseller trip: the net is the plain tarifa
		self.assertEqual(modelo.ingreso({"ingreso": 5000.0, "ingreso_etiqueta": "Ingreso por viaje", "ingreso_detalle": {"etiqueta": "Ingreso por viaje", "mostrar_comision": False, "base": "ingreso"}}), {"etiqueta": "Ingreso por viaje", "monto": 5000.0, "mostrar_comision": False, "base": "ingreso"})
		# per-trip rows captured but the fixed costs not prorateable (no dates, no km): total is the variable part, with its note
		self.assertEqual(modelo.costo({"capturado": True, "variable": 100.0, "fijo_prorrateado": None})["total"], 100.0)
		self.assertEqual(modelo.costo({"capturado": False, "variable": 0.0})["total"], None)
		# F2 on a trip without dates or km: fixed costs only → "Sin gastos capturados" on the page too; a 500 row → Costo = 500
		w = self.viaje_t1()
		frappe.db.set_value("Viaje", w.name, "distancia_km", 0)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": 30000}]))
		d = self.detalle(USUARIO_T1, w.name)
		self.assertEqual((d["costo"]["sin_gastos"], d["costo"]["total"], d["costo"]["fijo_prorrateado"], d["rentabilidad"]), (True, None, None, None))

		def costo_en_pagina(viaje):
			html = self.html(USUARIO_T1, self.flete_url + viaje)
			return html.split('id="fd-costo-total"')[1].split("</b>")[0].split(">", 1)[1].strip()

		self.assertEqual(costo_en_pagina(w.name), "Sin gastos capturados")
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, w.name, json.dumps([{"concepto": "Combustible", "importe": 500}]))
		d = self.detalle(USUARIO_T1, w.name)
		self.assertEqual((d["costo"]["sin_gastos"], d["costo"]["total"], d["costo"]["variable"], d["costo"]["fijo_prorrateado"]), (False, 500.0, 500.0, None))
		self.assertEqual(costo_en_pagina(w.name), frappe.format_value(500, {"fieldtype": "Currency"}))

	def test_operador_tracto_caja_y_fechas_con_carta_porte(self):
		v = self.viaje_t1()
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["operador"], d["tracto"], d["caja"], d["fechas"]), ({"conductor": None, "nombre": None}, self.v1, None, {"carga": None, "descarga": None, "fuente": None, "carga_propia": None, "descarga_propia": None}))
		frappe.get_doc(
			{"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": v.name,
			 "carga_fecha": "2026-12-20", "carga_hora": "08:30:00", "descarga_fecha": "2026-12-21", "descarga_hora": "17:15:00"}
		).insert()
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual(d["fechas"], {"carga": "2026-12-20 08:30", "descarga": "2026-12-21 17:15", "fuente": "carta_porte", "carga_propia": None, "descarga_propia": None})
		# the carrier saves caja and its own load time (without timezone); the unload time still comes from the carta
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, caja="CAJA-9", fecha_carga_hora="2026-12-20 09:00:00")
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["caja"], d["fechas"]["carga"], d["fechas"]["carga_propia"], d["fechas"]["descarga"], d["fechas"]["fuente"]), ("CAJA-9", "2026-12-20 09:00", "2026-12-20 09:00", "2026-12-21 17:15", "viaje"))
		# an empty string clears the own date (never 0000-00-00): the carta's time shows again
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, fecha_carga_hora="")
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["fechas"]["carga"], d["fechas"]["carga_propia"], d["fechas"]["fuente"]), ("2026-12-20 08:30", None, "carta_porte"))
		# Operador: own driver assigned from the selector data
		conductor = self.conductor()
		self.assertEqual([c["name"] for c in self.detalle(USUARIO_T1, v.name)["conductores"]], [conductor.name])
		self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=v.name, conductor=conductor.name)
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual(d["operador"], {"conductor": conductor.name, "nombre": "Zz Operador Fletes"})
		# another carrier's driver never appears in the selector
		self.conductor(supplier=self.t2, full_name="Zz Operador Ajeno", license_number="LIC-ZZ-AJENO")
		self.assertEqual([c["full_name"] for c in self.detalle(USUARIO_T1, v.name)["conductores"]], ["Zz Operador Fletes"])

	def test_documentos_subida_descarga_y_factura_sin_efecto_financiero(self):
		v = self.viaje_t1()
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["documentos"], d["documentos_tipos"], d["documentos_maximo"], d["documentos_max_mb"]), ([], ["Evidencia", "Factura", "Otro"], 30, 5))
		self.assertEqual(d["documentos_extensiones"]["Factura"], [".pdf", ".xml"])
		antes = frappe.db.get_value("Viaje", v.name, "estado_financiero_transportista")
		self.subir(USUARIO_T1, v.name, nota="foto de entrega")
		self.subir(USUARIO_T1, v.name, tipo="Factura", nombre="factura.xml", contenido=b"<?xml version='1.0'?><cfdi:Comprobante xmlns:cfdi='x'/>")
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual([(x["tipo"], x["nombre_archivo"], x["nota"]) for x in d["documentos"]], [("Evidencia", "evidencia.pdf", "foto de entrega"), ("Factura", "factura.xml", None)])
		self.assertTrue(all(isinstance(x["subido_en"], str) for x in d["documentos"]))
		self.assertNotIn("/private/files", json.dumps(d, default=str))  # no URL: downloads go by row
		self.assertEqual((frappe.db.get_value("Viaje", v.name, "estado_financiero_transportista"), frappe.db.count("Purchase Invoice", {"custom_viaje": v.name})), (antes, 0))
		nombre, contenido = self.descargar(USUARIO_T1, v.name, d["documentos"][0]["name"])
		self.assertEqual((nombre, contenido), ("evidencia.pdf", PDF))
		self.assertRaises(frappe.PermissionError, self.descargar, USUARIO_T2, v.name, d["documentos"][0]["name"])
		self.assertEqual((d["evidencias"], d["cerrable"]), (1, False))  # not delivered yet

	def test_solo_lectura_en_cerrado_y_cancelado(self):
		v = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, v.name)
		self.conductor()
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 400}]))
		r = self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "Sí", "Rechazo", "Daño", "Caja golpeada", "Entrega a las 9")
		self.assertEqual(r["status"], "Cerrado")
		d = self.detalle(USUARIO_T1, v.name)
		self.assertEqual((d["status"], d["final"], d["editable"], d["cerrable"], d["bucket"], d["sub_estado"], d["siguientes"]), ("Cerrado", True, False, False, "terminado", "cerrado", []))
		self.assertEqual(d["conductores"], [])  # the Operador selector is gone
		self.assertEqual(d["cierre"], {"hubo_incidencias": "Sí", "incidencia_tipo": "Rechazo", "incidencia_rechazo_tipo": "Daño", "incidencia_detalle": "Caja golpeada",
		                               "incidencia_comentario": "Entrega a las 9", "fecha_cierre": today(), "cerrado_por_transportista": True, "cerrado_por_staff": False})
		self.assertEqual(len(d["documentos"]), 1)
		# writes 400 with the message, reads and downloads open
		self.assertIn("Viaje cerrado — no se pueden modificar gastos", str(self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 1}]))))
		self.assertIn("no se pueden agregar documentos", str(self.assert400(self.subir, USUARIO_T1, v.name)))
		self.assertEqual(self.descargar(USUARIO_T1, v.name, d["documentos"][0]["name"])[1], PDF)
		self.assertEqual(self.mover(USUARIO_T1, v.name, "Entregado")["error"], "viaje_final")
		# a staff close shows as such
		s = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, s.name)
		sm = self.usuario_sistema("zz.fletes.sm2@test.enfa", ["System Manager"])
		self.como(sm, api_cierre.cerrar_viaje, s.name, "No", slug=SLUG)
		d = self.detalle(USUARIO_T1, s.name)
		self.assertEqual((d["cierre"]["cerrado_por_transportista"], d["cierre"]["cerrado_por_staff"]), (False, True))
		# cancelled: final, read-only, in no bucket
		c = self.viaje_t1()
		frappe.db.set_value("Viaje", c.name, "status", "Cancelado")
		d = self.detalle(USUARIO_T1, c.name)
		self.assertEqual((d["status"], d["final"], d["editable"], d["bucket"], d["conductores"], d["siguientes"]), ("Cancelado", True, False, None, [], []))
		self.assertIsNone(self.bucket_de(self.listas(), c.name))
		# F1 (Comet, PR #22): the row of a cancelled trip exists without a bucket, so the page has its Origen, Destino and Fecha
		self.assertEqual((d["origen"], d["destino"], d["fecha_txt"], d["bucket_etiqueta"], d["sub_estado"], d["badge"]), ("Saltillo, Coah.", "Monterrey, NL", frappe.utils.formatdate(c.fecha), None, None, None))
		fila = modelo.clasificar(frappe._dict(name="X", status="Cancelado", estado_operativo="Adjudicado", cotizacion_aceptada="C", origen="A", destino="B", fecha="2026-12-01"), self.estados, sin_bucket=True)
		self.assertEqual((fila["bucket"], fila["bucket_etiqueta"], fila["origen"], fila["fecha_txt"], fila["final"], fila["editable"], fila["siguientes"]), (None, None, "A", frappe.utils.formatdate("2026-12-01"), True, False, []))
		self.assertIsNone(modelo.clasificar(frappe._dict(name="X", status="Cancelado", estado_operativo="Adjudicado", cotizacion_aceptada="C"), self.estados))


# ---------------------------------------------------------------- D. pages
class TestPaginas(BaseFletes):
	def test_admin_muestra_listas_kanban_y_sigue_sin_filas_stock(self):
		from enfa_marketplace.www.transportista import admin

		espera = self.viaje_t1()
		entregado = self.entregar(self.viaje_t1())
		otro = self.crear_viaje(destino="Torreón, Coah.")
		self.ofertar(otro.name, self.t2, self.v2, 15000).aceptar()
		self.assertEqual(admin.no_cache, 1)
		r = self.pagina(USUARIO_T1, self.admin)
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("max-age=300", r.headers.get("Cache-Control", ""))
		html = r.get_data(as_text=True)
		# the rows sit in their bucket's section, each linked to its detail page
		espera_html = html.split('id="fletes-espera"')[1].split('id="fletes-curso"')[0]
		terminado_html = html.split('id="fletes-terminado"')[1].split('id="kanban"')[0]
		self.assertIn(espera.name, espera_html)
		self.assertIn("Esperando conductor", espera_html)
		self.assertIn(entregado.name, terminado_html)
		self.assertIn("Cierre pendiente", terminado_html)
		self.assertNotIn(entregado.name, espera_html)
		self.assertIn(f'href="{self.flete_url}{espera.name}"', html)
		self.assertNotIn(otro.name, html)  # another carrier's trip never renders
		for marca in ('id="kanban"', 'id="kb-board"', 'id="kb-vista"', 'data-vista="kanban"', "enfa_marketplace.api.fletes.mover_flete", 'id="gastos"', 'id="gastos-abrir"', 'id="menu-fletes"',
		              'data-bucket="${esc(col.bucket)}"', "hashchange", "kb-col--foco", 'a[href^="#fletes-"]', 'href="#fletes-curso"'):
			self.assertIn(marca, html, marca)
		self.assertNotIn("web-sidebar", html)
		for ruta in RUTAS_STOCK_SUPPLIER:
			self.assertNotIn(f'href="{ruta}"', html, ruta)
		# no money on the lists
		for oculto in ("precio_cliente", "comision_monto", '"tarifa"'):
			self.assertNotIn(oculto, html, oculto)
		# the empty state when a bucket has nothing
		self.assertIn("No tienes viajes en curso.", html)
		# the staff view renders the same lists
		self.assertIn(espera.name, self.html("Administrator", self.admin))

	def test_pagina_flete_acceso_y_contenido(self):
		from enfa_marketplace.www.transportista import flete

		self.assertEqual(flete.no_cache, 1)
		reglas = {(r["from_route"], r["to_route"]) for r in frappe.get_hooks("website_route_rules")}
		self.assertIn(("/transportista/<slug>/flete/<viaje>", "transportista/flete"), reglas)
		v = self.viaje_t1()
		ruta = self.flete_url + v.name
		r = self.pagina("Guest", ruta)
		self.assertEqual(r.status_code, 302)
		self.assertIn("%2Fflete%2F", r.headers["Location"])
		r = self.pagina(USUARIO_T1, ruta)
		self.assertEqual(r.status_code, 200)
		self.assertNotIn("max-age=300", r.headers.get("Cache-Control", ""))
		html = r.get_data(as_text=True)
		for marca in (v.name, "Saltillo, Coah.", "Monterrey, NL", 'id="fd-datos"', 'id="fd-conductor"', 'id="fd-asignar"', 'id="fd-caja"', 'id="fd-carga"', 'id="fd-descarga"',
		              'id="fd-siguiente"', 'id="fd-avanzar"', 'id="fd-gastos"', 'id="fd-guardar-gastos"', 'id="fd-doc-file"', 'id="fd-subir"', "Sin gastos capturados",
		              "Ingreso por viaje", "El cierre se habilita cuando el viaje está Entregado.", "Esperando conductor", "Volver al panel", 'href="/logout"',
		              "enfa_marketplace.api.fletes.mover_flete", "enfa_marketplace.api.cierre.subir_documento_viaje", "enfa_marketplace.api.gastos.guardar_gastos_viaje", self.v1):
			self.assertIn(marca, html, marca)
		for ausente in ("web-sidebar", "sidebar-item", "Powered by", 'id="fd-solo-lectura"', 'id="fd-cierre-form"', "precio_cliente", "costo_cotizado", "toISOString("):
			self.assertNotIn(ausente, html, ausente)
		for ruta_stock in RUTAS_STOCK_SUPPLIER:
			self.assertNotIn(f'href="{ruta_stock}"', html, ruta_stock)
		# the fee stays hidden while the flag is off: neither the tarifa nor the commission amount renders
		tarifa_txt = frappe.format_value(flt(v.tarifa), {"fieldtype": "Currency"})
		comision_txt = frappe.format_value(flt(v.comision_monto), {"fieldtype": "Currency"})
		self.assertNotIn(tarifa_txt, html)
		self.assertNotIn(comision_txt, html)
		try:
			self.mostrar_comision(1)
			html = self.html(USUARIO_T1, ruta)
			self.assertIn(tarifa_txt, html)
			self.assertIn(comision_txt, html)
		finally:
			self.mostrar_comision(0)
		# access: another carrier 403, an unawarded trip 403, an unknown trip 404, staff by slug 200, staff with an unknown slug 404
		self.assertEqual(self.pagina(USUARIO_T2, ruta).status_code, 403)
		self.assertEqual(self.pagina(USUARIO_T1, self.flete_url + self.crear_viaje().name).status_code, 403)
		self.assertEqual(self.pagina(USUARIO_T1, self.flete_url + "VIA-0000-99999").status_code, 404)
		self.assertEqual(self.pagina("Administrator", ruta).status_code, 200)
		self.assertIn("Vista de staff", self.html("Administrator", ruta))
		self.assertEqual(self.pagina("Administrator", f"/transportista/no-existe-zz/flete/{v.name}").status_code, 404)
		self.assertEqual(self.pagina(USUARIO_T1, f"/transportista/{SLUG_T2}/flete/{v.name}").status_code, 403)

	def test_pagina_flete_entregado_y_cerrado(self):
		v = self.entregar(self.viaje_t1())
		ruta = self.flete_url + v.name
		html = self.html(USUARIO_T1, ruta)
		for marca in ('id="fd-cierre-form"', 'id="fd-cerrar" disabled', "Sube al menos una evidencia de entrega antes de cerrar el viaje.", "Cierre pendiente",
		              "Entregado: cierra el viaje en «Incidencias y cierre».", "enfa_marketplace.api.cierre.cerrar_viaje", 'id="fd-inc-tipo"', 'id="fd-inc-rechazo"', 'id="fd-inc-detalle"', 'id="fd-inc-comentario"'):
			self.assertIn(marca, html, marca)
		self.assertNotIn('id="fd-siguiente"', html)  # Entregado is the last state: nothing to advance to
		self.subir(USUARIO_T1, v.name)
		html = self.html(USUARIO_T1, ruta)
		self.assertNotIn('id="fd-cerrar" disabled', html)
		self.assertIn("Evidencias de entrega subidas: 1.", html)
		self.assertIn("Descargar", html)  # the download link of the uploaded row (rendered by the page script from the payload)
		# closed: read-only markers, no selector, no upload, the closing summary, downloads still offered
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "Sí", "Faltante de origen", None, None, "Faltaron 2 tarimas")
		html = self.html(USUARIO_T1, ruta)
		for marca in ('id="fd-solo-lectura"', 'id="fd-cierre-resumen"', "Faltante de origen", "Faltaron 2 tarimas", "el transportista, desde el panel", "Solo lectura: puedes descargar los documentos",
		              "Gastos en solo lectura", "enfa_marketplace.api.cierre.descargar_documento_viaje"):
			self.assertIn(marca, html, marca)
		for ausente in ('id="fd-conductor"', 'id="fd-doc-file"', 'id="fd-cierre-form"', 'id="fd-guardar-gastos"', 'id="fd-caja"', 'id="fd-avanzar"'):
			self.assertNotIn(ausente, html, ausente)
		# cancelled: read-only too, the driver selector hidden (Ruling 4 extension in the UI)
		c = self.viaje_t1()
		frappe.db.set_value("Viaje", c.name, "status", "Cancelado")
		html = self.html(USUARIO_T1, self.flete_url + c.name)
		self.assertIn("Viaje cancelado: sin cierre.", html)
		for ausente in ('id="fd-conductor"', 'id="fd-doc-file"', 'id="fd-avanzar"'):
			self.assertNotIn(ausente, html, ausente)
		# F1 (Comet, PR #22): Origen, Destino and Fecha render as text on the cancelled page, not as template placeholders
		datos_html = html.split('id="fd-datos"')[1].split('id="fd-estado-card"')[0]
		for marca in ("Saltillo, Coah.", "Monterrey, NL", frappe.utils.formatdate(c.fecha)):
			self.assertIn(marca, datos_html, marca)
		for marca in ('id="fd-solo-lectura"', "fd-pill--cancelado", "Viaje cancelado: solo lectura."):
			self.assertIn(marca, html, marca)
		self.assertNotIn("no such element", html)
		self.assertNotIn("{{", datos_html)

	def test_menu_lleva_slug_para_varios_transportistas_y_staff(self):
		html = self.html(USUARIO_T1, self.admin)
		self.assertIn('href="/viajes-abiertos"', html)  # a single carrier: unchanged
		self.assertNotIn("viajes-abiertos?slug=", html)
		self.segunda_fila()
		self.fijar(self.t1, politica=1)
		html = self.html(USUARIO_T1, self.admin)
		self.assertIn(f'href="/viajes-abiertos?slug={SLUG}"', html)
		self.assertIn(f'href="/viajes-abiertos?slug={SLUG}"', self.html("Administrator", self.admin))
		self.assertEqual(panel.menu(SLUG)[2]["hijos"][3]["href"], "/viajes-abiertos")
		self.assertEqual(panel.menu(SLUG, con_slug=True)[2]["hijos"][3]["href"], f"/viajes-abiertos?slug={SLUG}")


# ---------------------------------------------------------------- E. carries (Comet, owner)
class TestCarries(BaseFletes):
	def test_r1_fechas_cero_400(self):
		v = self.viaje_t1()
		for mala in ("0000-00-00", "0001-01-01", "0000-00-00 00:00:00", "0001-01-01T00:00:00"):
			e = self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, None, fecha_carga_hora=mala)
			self.assertIn("no es válida", str(e), mala)
			self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, None, fecha_descarga_hora=mala)
		self.assertFalse(frappe.db.get_value("Viaje", v.name, "fecha_carga_hora"))
		# the empty string is the way to clear a date; a naive local date-time is taken
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, None, fecha_carga_hora="2026-12-20 10:00:00")
		self.assertTrue(frappe.db.get_value("Viaje", v.name, "fecha_carga_hora"))
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, None, fecha_carga_hora="")
		self.assertFalse(frappe.db.get_value("Viaje", v.name, "fecha_carga_hora"))
		self.assertIsNone(frappe.utils.get_datetime("0000-00-00"))  # the Frappe behaviour R1 guards against

	def test_r2_unicode_roto_400_en_texto_importe_fecha_y_archivo(self):
		v = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, v.name)  # one evidencia, so the close reaches the incidencias tree

		def guardar(filas, **kw):
			return self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, filas, **kw)

		casos = (
			lambda: guardar(json.dumps([{"concepto": "Casetas", "notas": ROTO}])),
			lambda: guardar(json.dumps([{"concepto": ROTO}])),
			lambda: guardar(json.dumps([{"concepto": "Casetas", "importe": ROTO}])),
			lambda: guardar(None, caja=ROTO),
			lambda: guardar(None, fecha_carga_hora=ROTO),
			lambda: self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "descripcion": ROTO}])),
			lambda: self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=ROTO),
			lambda: self.subir(USUARIO_T1, v.name, nombre=ROTO + ".pdf"),
			lambda: self.subir(USUARIO_T1, v.name, nota=ROTO),
			lambda: self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No", incidencia_comentario=ROTO),
			lambda: self.mover(USUARIO_T1, v.name, ROTO),
			lambda: self.mover(USUARIO_T1, v.name, "Entregado", nota=ROTO),
		)
		for i, caso in enumerate(casos):
			e = self.assert400(caso)
			str(e).encode("utf-8")  # the message itself is clean: it never echoes the broken text
			self.assertIn("no válid", str(e), i)
		doc = frappe.get_doc("Viaje", v.name)
		self.assertEqual((doc.gastos, len(doc.documentos), doc.caja, doc.status, doc.incidencia_comentario), ([], 1, None, "Entregado", None))
		self.assertRaises(DatosInvalidos, modelo_texto_roto)

	def test_tope_de_documentos_por_viaje(self):
		v = self.viaje_t1()
		self.assertEqual(api_cierre.MAX_DOCUMENTOS, 30)
		self.assertEqual(self.como(USUARIO_T1, api_cierre.documentos_viaje, v.name)["maximo"], 30)
		with patch.object(api_cierre, "MAX_DOCUMENTOS", 3):
			for i in range(3):
				self.subir(USUARIO_T1, v.name, nombre=f"evidencia-{i}.pdf")
			e = self.assert400(self.subir, USUARIO_T1, v.name, nombre="una-mas.pdf")
			self.assertIn("máximo de 3 documentos", str(e))
			self.assertEqual(self.como(USUARIO_T1, api_cierre.documentos_viaje, v.name)["maximo"], 3)
		self.assertEqual(len(frappe.get_doc("Viaje", v.name).documentos), 3)
		self.subir(USUARIO_T1, v.name, nombre="cuarta.pdf")  # the real cap is 30
		self.assertEqual(len(frappe.get_doc("Viaje", v.name).documentos), 4)

	def test_viajes_abiertos_y_opciones_de_cotizacion_con_varios_transportistas(self):
		abierto = self.crear_viaje()
		self.segunda_fila()
		self.fijar(self.t1, politica=1)  # t1 allowed, t2 not
		# the stock page: 403 without a slug, the allowed carrier's slug 200, the other carrier's slug 403
		self.assertEqual(self.pagina(USUARIO_T1, "/viajes-abiertos").status_code, 403)
		r = self.pagina(USUARIO_T1, f"/viajes-abiertos?slug={SLUG}")
		self.assertEqual(r.status_code, 200)
		html = r.get_data(as_text=True)
		self.assertIn(abierto.name, html)
		self.assertIn(f"&slug={SLUG}", html)  # the bid links carry the slug
		self.assertEqual(self.pagina(USUARIO_T1, f"/viajes-abiertos?slug={SLUG_T2}").status_code, 403)
		self.assertEqual(self.pagina(USUARIO_T2, f"/viajes-abiertos?slug={SLUG}").status_code, 403)
		self.assertEqual(self.pagina("Administrator", f"/viajes-abiertos?slug={SLUG}").status_code, 200)
		# the bid form's option endpoints: the open trips need no carrier; the vehicles of every allowed carrier, labelled
		frappe.set_user(USUARIO_T1)
		try:
			self.assertIn(abierto.name, [o["value"] for o in portal.viajes_abiertos_options()])
			self.assertIn(abierto.name, [o["value"] for o in portal.viajes_abiertos_options(slug=SLUG)])
			self.assertRaises(portal.ParteAmbigua, portal.viajes_abiertos_options, slug=SLUG_T2)
			self.assertEqual([o["value"] for o in portal.mis_vehiculos_options()], [self.v1])  # only t1 is allowed
			self.assertEqual([o["value"] for o in portal.mis_vehiculos_options(slug=SLUG)], [self.v1])
			self.assertRaises(portal.ParteAmbigua, portal.mis_vehiculos_options, slug=SLUG_T2)
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name, slug=SLUG), {"mostrar": False})
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name, vehiculo=self.v1), {"mostrar": False})
			# the fee hidden: {"mostrar": False} without resolving the carrier (Option A, instructions-26123103; flag-on cases in
			# test_opcion_a_precios_al_transportista_en_viajes_abiertos_y_en_la_vista_previa)
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name), {"mostrar": False})
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name, vehiculo=self.v2), {"mostrar": False})
			self.assertEqual(sorted(portal.transportistas_permitidos()), [self.t1])
		finally:
			frappe.set_user("Administrator")
		# both allowed: both carriers' vehicles, labelled with the carrier
		self.fijar(self.t2, politica=1)
		frappe.set_user(USUARIO_T1)
		try:
			opciones = portal.mis_vehiculos_options()
			self.assertEqual(sorted(o["value"] for o in opciones), sorted([self.v1, self.v2]))
			self.assertTrue(all(" · " in o["label"] and o["label"].count(" · ") == 2 for o in opciones))
			self.assertEqual(sorted(portal.transportistas_permitidos()), sorted([self.t1, self.t2]))
		finally:
			frappe.set_user("Administrator")
		# a single-carrier user: unchanged labels
		frappe.set_user(USUARIO_T2)
		try:
			self.assertEqual([o["value"] for o in portal.mis_vehiculos_options()], [self.v2])
			self.assertTrue(all(o["label"].count(" · ") == 1 for o in portal.mis_vehiculos_options()))
		finally:
			frappe.set_user("Administrator")

	def test_cotizacion_de_usuario_con_varios_transportistas_se_coloca_por_vehiculo(self):
		abierto = self.crear_viaje()
		self.segunda_fila()
		self.fijar(self.t1, politica=1)  # t1 allowed, t2 not

		def ofertar(vehiculo, usuario=USUARIO_T1):
			frappe.set_user(usuario)
			frappe.flags.in_web_form = True
			try:
				return frappe.get_doc({"doctype": "Cotizacion Transportista", "viaje": abierto.name, "vehiculo": vehiculo, "tarifa": 1000}).insert(ignore_permissions=True)
			finally:
				frappe.flags.in_web_form = False
				frappe.set_user("Administrator")

		cot = ofertar(self.v1)
		self.assertEqual(cot.transportista, self.t1)  # the vehicle names the carrier
		self.assertRaises(portal.ParteAmbigua, ofertar, self.v2)  # t2 is not allowed for this user
		self.assertRaises(frappe.LinkValidationError, ofertar, "ZZ-NO-EXISTE")  # Frappe's link check runs first
		self.assertRaises(portal.ParteAmbigua, portal.transportista_por_vehiculo, "ZZ-NO-EXISTE", USUARIO_T1)
		# the single-carrier user keeps its carrier whatever vehicle it sends (the vehicle check then rejects a foreign one)
		self.assertEqual(ofertar(self.v2, USUARIO_T2).transportista, self.t2)
		self.assertRaises(frappe.ValidationError, ofertar, self.v1, USUARIO_T2)
		# a user without a carrier is refused as before
		suelto = self.usuario_web("zz.fletes.suelto2@test.enfa", ["Supplier"])
		with self.assertRaises(frappe.PermissionError) as cm:
			ofertar(self.v1, suelto)
		self.assertIn("no está vinculado", str(cm.exception))
		self.assertEqual(portal.transportista_por_vehiculo(self.v2, USUARIO_T2), self.t2)

	def test_opcion_a_precios_al_transportista_en_viajes_abiertos_y_en_la_vista_previa(self):
		"""Option A (owner, instructions-26123103): while the fee is hidden every carrier-facing price is the net "Ingreso
		por viaje"; shown, tarifa + fee + ingreso. /viajes-abiertos used to print the gross tarifa next to the detail's net,
		and the bid form's fee preview answered 403 to a user with several carriers."""
		v = self.viaje_t1(tarifa=20000)  # awarded: "Mis viajes asignados"
		abierto = self.crear_viaje(destino="Torreón, Coah.")
		cot = self.ofertar(abierto.name, self.t1, self.v1, 12000)  # pending bid: the "Cotizado" pill and "Mis cotizaciones"
		comision, comision_cot = flt(v.comision_monto), flt(cot.comision_estimada)
		self.assertTrue(comision > 0 and comision_cot > 0)

		def moneda(x):
			return frappe.format_value(x, {"fieldtype": "Currency"})

		try:
			self.mostrar_comision(0)
			html = self.html(USUARIO_T1, "/viajes-abiertos")
			for marca in (v.name, abierto.name, "Ingreso por viaje", moneda(flt(20000 - comision, 2)), moneda(flt(12000 - comision_cot, 2)), "Cotizado"):
				self.assertIn(marca, html, marca)
			for oculto in (moneda(20000), moneda(12000), moneda(comision), moneda(comision_cot), ">Tarifa<", "Comisión plataforma", ">Neto<", "precio_cliente", "Su tarifa"):
				self.assertNotIn(oculto, html, oculto)
			self.mostrar_comision(1)
			html = self.html(USUARIO_T1, "/viajes-abiertos")
			for marca in (">Tarifa<", "Comisión plataforma", "Ingreso por viaje", moneda(20000), moneda(12000), moneda(comision), moneda(comision_cot), moneda(flt(20000 - comision, 2))):
				self.assertIn(marca, html, marca)
			self.assertNotIn("precio_cliente", html)
		finally:
			self.mostrar_comision(0)
		# the bid form's fee preview for a user with several carriers: no 403 while the fee is hidden; shown, the fee of each
		# allowed carrier when nothing says which one acts; tarifa + comision + ingreso in the answer
		self.segunda_fila()
		self.fijar(self.t1, politica=1)  # t1 allowed, t2 not
		frappe.set_user(USUARIO_T1)
		try:
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name), {"mostrar": False})
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name, vehiculo=self.v2), {"mostrar": False})  # off: the carrier is not even resolved
			self.mostrar_comision(1)
			porcentaje = comisiones.porcentaje_comision_viaje(abierto.name, self.t1)
			esperado = comisiones.monto_comision(1000, porcentaje)
			self.assertTrue(esperado > 0)
			r = portal.comision_para_tarifa(1000, abierto.name, slug=SLUG)
			self.assertEqual((r["mostrar"], r["modelo"], r["porcentaje"], r["comision"], r["tarifa"], r["ingreso"], r["neto"]), (True, "Marketplace", porcentaje, esperado, 1000.0, flt(1000 - esperado, 2), flt(1000 - esperado, 2)))
			self.assertNotIn("por_transportista", r)
			r = portal.comision_para_tarifa(1000, abierto.name)  # only t1 allowed: one carrier, no list
			self.assertEqual((r["comision"], r.get("por_transportista")), (esperado, None))
			self.assertRaises(portal.ParteAmbigua, portal.comision_para_tarifa, 1000, abierto.name, vehiculo=self.v2)  # t2 is not allowed for this user
			self.assertRaises(portal.ParteAmbigua, portal.comision_para_tarifa, 1000, abierto.name, slug=SLUG_T2)
			self.fijar(self.t2, politica=1)
			r = portal.comision_para_tarifa(1000, abierto.name)  # both allowed, nothing says which: the fee of each, the largest on top
			self.assertEqual(sorted(o["slug"] for o in r["por_transportista"]), sorted([SLUG, SLUG_T2]))
			self.assertEqual((r["comision"], r["ingreso"]), (max(o["comision"] for o in r["por_transportista"]), flt(1000 - r["comision"], 2)))
			self.assertEqual(r["aproximado"], len({o["porcentaje"] for o in r["por_transportista"]}) > 1)
			self.assertEqual(portal.comision_para_tarifa(1000, abierto.name, vehiculo=self.v2)["comision"], comisiones.monto_comision(1000, comisiones.porcentaje_comision_viaje(abierto.name, self.t2)))
		finally:
			frappe.set_user("Administrator")
			self.mostrar_comision(0)

	def test_r2_unicode_roto_400_en_ids_slug_y_conductores(self):
		"""R2 extended (instructions-26123103): a lone surrogate in a trip id, a state, a nota, a slug, a vehicle, a driver
		id or the driver form is a 400 everywhere, never a 500 in MariaDB or in the JSON encoder of a message."""
		v = self.viaje_t1()
		conductor = self.conductor()
		n_conductores = frappe.db.count("Driver")
		casos = (
			lambda: self.como(USUARIO_T1, api_transportista.actualizar_estado_operativo, ROTO, "Cargado"),
			lambda: self.como(USUARIO_T1, api_transportista.actualizar_estado_operativo, v.name, ROTO),
			lambda: self.como(USUARIO_T1, api_transportista.actualizar_estado_operativo, v.name, "Cargado", nota=ROTO),
			lambda: self.como(USUARIO_T1, api_transportista.actualizar_estado_operativo, v.name, "Cargado", slug=ROTO),
			lambda: self.como(USUARIO_T1, portal.actualizar_estado_viaje, ROTO, "En Transito"),
			lambda: self.como(USUARIO_T1, portal.actualizar_estado_viaje, v.name, ROTO),
			lambda: self.como(USUARIO_T1, portal.actualizar_estado_viaje, v.name, "En Transito", slug=ROTO),
			lambda: self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=ROTO, conductor=conductor.name),
			lambda: self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=v.name, conductor=ROTO),
			lambda: self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=ROTO, viaje=v.name, conductor=conductor.name),
			lambda: self.como(USUARIO_T1, api_conductores.listar_conductores, ROTO),
			lambda: self.como(USUARIO_T1, api_conductores.guardar_conductor, SLUG, json.dumps({"full_name": ROTO})),
			lambda: self.como(USUARIO_T1, api_conductores.guardar_conductor, SLUG, json.dumps({"name": ROTO, "full_name": "Zz"})),
			lambda: self.como(USUARIO_T1, api_conductores.guardar_conductor, SLUG, json.dumps({"full_name": "Zz Roto", "categorias": [{"clase": ROTO}]})),
			lambda: self.como(USUARIO_T1, api_conductores.guardar_conductor, SLUG, json.dumps({"full_name": "Zz Roto", "license_number": ROTO})),
			lambda: self.listas(USUARIO_T1, ROTO),
			lambda: self.detalle(USUARIO_T1, ROTO),
			lambda: self.detalle(USUARIO_T1, v.name, slug=ROTO),
			lambda: self.mover(USUARIO_T1, ROTO, "curso"),
			lambda: self.mover(USUARIO_T1, v.name, "curso", slug=ROTO),
			lambda: self.como(USUARIO_T1, api_gastos.gastos_viaje, ROTO),
			lambda: self.como(USUARIO_T1, api_gastos.gastos_fijos, ROTO),
			lambda: self.como(USUARIO_T1, api_cierre.documentos_viaje, ROTO),
			lambda: self.como(USUARIO_T1, api_cierre.cerrar_viaje, ROTO, "No"),
			lambda: self.como(USUARIO_T1, portal.viajes_abiertos_options, slug=ROTO),
			lambda: self.como(USUARIO_T1, portal.mis_vehiculos_options, slug=ROTO),
			lambda: portal.transportista_por_vehiculo(ROTO, USUARIO_T1),
		)
		for i, caso in enumerate(casos):
			e = self.assert400(caso)
			str(e).encode("utf-8")  # the message itself is clean: it never echoes the broken text
			self.assertIn("no válid", str(e), i)
		self.assertEqual((frappe.db.get_value("Viaje", v.name, ["estado_operativo", "status", "conductor"]), frappe.db.count("Driver")), (("Adjudicado", "Asignado", None), n_conductores))
		# the fee preview reads the slug only while the fee is shown (off, it answers {"mostrar": False} to everyone)
		try:
			self.mostrar_comision(1)
			self.assert400(self.como, USUARIO_T1, portal.comision_para_tarifa, 1000, v.name, slug=ROTO)
		finally:
			self.mostrar_comision(0)


# ---------------------------------------------------------------- F. the page scripts at runtime (node)
class TestScripts(BaseFletes):
	"""The inline scripts run under node: a syntax check of both pages and the F3 scenario of the detail page replayed with
	a minimal DOM (tests/flete_arnes.js): an unsaved cost row survives "Guardar datos"; Asignar and Avanzar ask before
	reloading; the 2C carries a–c of instructions-27010101: a new row removed again clears the mark, an amount typed while the
	save runs survives, Caja typed but not saved makes Asignar ask; the 2E carries 6 / 7 of instructions-27010108 (Caja typed
	while "Guardar datos" runs keeps its mark, undoing by hand clears it). Skipped when node is not on PATH."""

	def setUp(self):
		super().setUp()
		self.node = shutil.which("node")
		if not self.node:
			self.skipTest("node is not on PATH")

	def script_de(self, html, marca):
		"""The inline <script> that holds `marca` (the page's own script, not Frappe's)."""
		inicio = html.rindex("<script>", 0, html.index(marca)) + len("<script>")
		return html[inicio : html.index("</script>", inicio)]

	def test_sintaxis_de_los_scripts(self):
		v = self.viaje_t1()
		for ruta, marca in ((self.admin, "// Fletes Kanban (Phase 2B-2"), (self.flete_url + v.name, "// Flete detail (Phase 2B-2")):
			with tempfile.TemporaryDirectory() as carpeta:
				archivo = os.path.join(carpeta, "pagina.js")
				with open(archivo, "w") as f:
					f.write(self.script_de(self.html(USUARIO_T1, ruta), marca))
				r = subprocess.run([self.node, "--check", archivo], capture_output=True, text=True, timeout=60)
			self.assertEqual(r.returncode, 0, (ruta, r.stderr))

	def test_f3_gastos_sin_guardar_sobreviven_a_guardar_datos_y_las_acciones_avisan(self):
		v = self.viaje_t1()
		html = self.html(USUARIO_T1, self.flete_url + v.name)
		entrada = {"ids": sorted(set(re.findall(r'\bid="([^"]+)"', html))), "ocultos": sorted(set(re.findall(r'<[^>]*\bid="([^"]+)"[^>]*\shidden[\s>]', html))),
		           "datos": self.detalle(USUARIO_T1, v.name)}
		arnes = os.path.join(os.path.dirname(__file__), "flete_arnes.js")
		with tempfile.TemporaryDirectory() as carpeta:
			script, datos = os.path.join(carpeta, "pagina.js"), os.path.join(carpeta, "entrada.json")
			with open(script, "w") as f:
				f.write(self.script_de(html, "// Flete detail (Phase 2B-2"))
			with open(datos, "w") as f:
				json.dump(entrada, f, default=str)
			r = subprocess.run([self.node, arnes, script, datos], capture_output=True, text=True, timeout=60)
		self.assertEqual(r.returncode, 0, r.stderr)
		s = json.loads(r.stdout)
		GUARDAR, FLETE = "enfa_marketplace.api.gastos.guardar_gastos_viaje", "enfa_marketplace.api.fletes.flete"
		self.assertEqual((s["inicio"]["sucio_visible"], s["inicio"]["tabla_tiene_500"]), (False, False))
		self.assertEqual((s["tras_teclear"]["llamadas"], s["tras_teclear"]["sucio_visible"]), ([], True), s)  # typing marks the table dirty, no call, no repaint
		# "Guardar datos": caja and the dates travel (local, no Z; the empty date as ""), never the rows; the typed row survives
		t = s["tras_datos"]
		self.assertEqual(t["llamadas"], [GUARDAR, FLETE])
		self.assertEqual((t["args_guardar"]["caja"], t["args_guardar"]["fecha_carga_hora"], t["args_guardar"]["fecha_descarga_hora"], t["args_guardar"]["slug"]), ("CAJA-1", "2026-12-20 10:00:00", "", SLUG))
		self.assertNotIn("filas", t["args_guardar"])
		self.assertEqual((t["tabla_tiene_500"], t["sucio_visible"], t["recargas"]), (True, True, 0), s)
		self.assertIn("siguen sin guardar", t["msg_datos"])
		# Avanzar and Asignar with the unsaved row: the carrier is asked; "cancel" stops the action, "ok" runs it (and reloads)
		a = s["avanzar_cancelado"]
		self.assertEqual((a["llamadas"], a["recargas"], a["confirmaciones"]), ([], 0, 1))
		self.assertIn("Guardar gastos", a["msg_estado"])
		a = s["asignar_cancelado"]
		self.assertEqual((a["llamadas"], a["recargas"], a["confirmaciones"]), ([], 0, 2))
		self.assertIn("Guardar gastos", a["msg_operador"])
		a = s["asignar_aceptado"]
		self.assertEqual((a["llamadas"], a["recargas"], a["confirmaciones"], a["tabla_tiene_500"]), (["enfa_marketplace.api.conductores.asignar_conductor"], 1, 3, True))
		# "Guardar gastos": the row reaches the server, the mark clears and the table repaints from the server
		g = s["tras_guardar_gastos"]
		self.assertEqual(g["llamadas"], [GUARDAR, FLETE])
		self.assertEqual([(f["concepto"], f["importe"]) for f in json.loads(g["filas_enviadas"])], [("Llantas", "500")])
		self.assertEqual([(f["concepto"], f["importe"]) for f in g["servidor"]], [("Llantas", 500)])
		self.assertEqual((g["tabla_tiene_500"], g["sucio_visible"]), (True, False))
		# a clean table: Avanzar runs without asking
		a = s["avanzar_limpio"]
		self.assertEqual((a["llamadas"], a["confirmaciones"], a["recargas"]), (["enfa_marketplace.api.fletes.mover_flete"], 3, 2))
		# 2C carries (instructions-27010101). (c) a new row added and removed again leaves the table as saved: the mark clears
		self.assertEqual((s["fila_nueva"]["sucio_visible"], s["fila_nueva_quitada"]["sucio_visible"], s["fila_nueva_quitada"]["tabla_tiene_500"]), (True, False, True))
		# (a) an amount typed while "Guardar gastos" ran survives: the server holds the sent 550, the table keeps 600 and the mark stays
		e = s["editado_durante_guardado"]
		self.assertEqual([(f["concepto"], f["importe"]) for f in json.loads(e["filas_enviadas"])], [("Llantas", "550")])
		self.assertEqual(([(f["concepto"], f["importe"]) for f in e["servidor"]], e["tabla_tiene_600"], e["sucio_visible"]), ([("Llantas", 550)], True, True))
		self.assertIn("posteriores sin guardar", e["msg_costo"])
		r = s["reguardado"]
		self.assertEqual(([(f["concepto"], f["importe"]) for f in r["servidor"]], r["sucio_visible"]), ([("Llantas", 600)], False))
		# (b) Caja typed but not saved: Asignar asks first; "Guardar datos" clears the mark and Asignar then runs
		self.assertEqual((s["caja_tecleada"]["datos_sucio_visible"], s["caja_tecleada"]["sucio_visible"]), (True, False))
		a = s["asignar_con_caja_sucia"]
		self.assertEqual((a["llamadas"], a["confirmaciones"] - s["caja_tecleada"]["confirmaciones"]), ([], 1))
		self.assertIn("Guardar datos", a["msg_operador"])
		g = s["caja_guardada"]
		self.assertEqual((g["caja_servidor"], g["datos_sucio_visible"], g["llamadas"]), ("CAJA-2", False, [GUARDAR, FLETE]))
		a = s["asignar_tras_guardar"]
		self.assertEqual((a["llamadas"], a["confirmaciones"]), (["enfa_marketplace.api.conductores.asignar_conductor"], g["confirmaciones"]))
		# 2E carries (instructions-27010108). (6) Caja typed while "Guardar datos" ran: the server holds the sent value, the input keeps
		# the later one and the mark stays; (7) undoing by hand clears the mark, typing again sets it
		c = s["caja_editada_durante_guardado"]
		self.assertEqual((c["caja_servidor"], c["caja_input"], c["datos_sucio_visible"]), ("CAJA-3", "CAJA-4", True))
		self.assertIn("posteriores sin guardar", c["msg_datos"])
		self.assertEqual((s["caja_deshecha"]["datos_sucio_visible"], s["caja_retecleada"]["datos_sucio_visible"]), (False, True))


def modelo_texto_roto():
	from enfa_marketplace import gastos

	return gastos.texto(ROTO, 10)
