# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2B-1 (instructions-26123009): schema, multi-carrier L3 rule, two-level costs and
profitability, closing-flow model and endpoints, carry-overs of Comet's PR #20 review; the fixes of Comet's PR #21
review and the owner's rulings (instructions-26123010: D1–D4, Rulings 2–5) and the N1–N3 fixes with the Ruling 4
extension (instructions-26123011). Every test rolls back."""

import base64
import json
from datetime import datetime

import frappe
from frappe.utils import add_days, flt, getdate, today

from enfa_marketplace import gastos as modelo
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace import portal
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import gastos as api_gastos
from enfa_marketplace.api import portal as api_portal
from enfa_marketplace.api import transportista as api_transportista
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos
from enfa_marketplace.tests.test_operacion import USUARIO_T1, USUARIO_T2, BaseOperacion
from enfa_marketplace.tests.test_public_api import SLUG
from enfa_marketplace.tests.test_verificacion import pdf_bytes

SLUG_T2 = "test-enfa-v5-t2"
CAMPO = portal.CAMPO_MULTI
RUTAS_STOCK_SUPPLIER = ("/rfq", "/supplier-quotations", "/purchase-orders", "/purchase-invoices")
SUPERFICIES = ("/viajes-abiertos", "/mis-viajes", "/portal", "/rfq", "/supplier-quotations", "/purchase-orders", "/purchase-invoices")
PDF = pdf_bytes((61, 61, 61))  # a real, openable PDF: the File layer parses PDFs on insert
XML = b"<?xml version='1.0'?><cfdi:Comprobante xmlns:cfdi='x'/>"


class BaseDatos(BaseOperacion):
	def setUp(self):
		super().setUp()
		frappe.db.set_value("Supplier", self.t2, {"custom_slug": SLUG_T2, "custom_public_enabled": 1})
		self.admin = f"/transportista/{SLUG}/admin"
		self.admin_t2 = f"/transportista/{SLUG_T2}/admin"

	# --- helpers -----------------------------------------------------------------------------------------------
	def pagina(self, usuario, ruta):
		from frappe.utils import set_request
		from frappe.website.serve import get_response

		frappe.set_user(usuario)
		frappe.flags.redirect_location = None
		set_request(method="GET", path=ruta)
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.set_user("Administrator")

	def html(self, usuario, ruta, status=200):
		r = self.pagina(usuario, ruta)
		self.assertEqual(r.status_code, status, (usuario, ruta))
		return r.get_data(as_text=True)

	def como(self, usuario, fn, *args, **kw):
		frappe.set_user(usuario)
		try:
			return fn(*args, **kw)
		finally:
			frappe.set_user("Administrator")

	def fila_portal(self, supplier, user):
		return frappe.db.get_value("Portal User", {"parenttype": "Supplier", "parent": supplier, "user": user}, "name")

	def segunda_fila(self, user=USUARIO_T1, supplier=None):
		"""Give the user a Portal User row on a second Supplier (direct child insert, no Supplier.save)."""
		supplier = supplier or self.t2
		if not self.fila_portal(supplier, user):
			frappe.get_doc(
				{"doctype": "Portal User", "parenttype": "Supplier", "parent": supplier, "parentfield": "portal_users", "user": user}
			).insert(ignore_permissions=True)

	def fijar(self, supplier=None, politica=None, fila=None, user=USUARIO_T1):
		if politica is not None:
			frappe.db.set_value("Supplier", supplier, CAMPO, politica)
		if fila is not None:
			frappe.db.set_value("Portal User", self.fila_portal(supplier, user), CAMPO, fila)

	def viaje_t1(self, **kw):
		"""An awarded trip of t1 (bid from v1), as the shared BaseV5 helper builds it."""
		viaje, _gana, _pierde = self.viaje_aceptado(**kw)
		return viaje

	def entregar(self, viaje):
		doc = frappe.get_doc("Viaje", viaje.name)
		for estado in ("En Transito", "Entregado"):
			doc.status = estado
			doc.save()
		return frappe.get_doc("Viaje", viaje.name)

	def subir(self, usuario, viaje, tipo="Evidencia", nombre="evidencia.pdf", contenido=PDF, **kw):
		return self.como(
			usuario, api_cierre.subir_documento_viaje, viaje, tipo, nombre, base64.b64encode(contenido).decode(), **kw
		)

	def usuario_sistema(self, email, roles):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Datos", "send_welcome_email": 0,
				 "user_type": "System User", "roles": [{"role": r} for r in roles]}
			).insert(ignore_permissions=True)
		return email

	def usuario_web(self, email, roles):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Datos", "send_welcome_email": 0,
				 "user_type": "Website User", "roles": [{"role": r} for r in roles]}
			).insert(ignore_permissions=True)
		return email

	def descargar(self, usuario, viaje, fila, **kw):
		"""(filename, bytes) sent by descargar_documento_viaje, the response cleaned afterwards."""
		frappe.set_user(usuario)
		try:
			api_cierre.descargar_documento_viaje(viaje, fila, **kw)
			r = frappe.local.response
			self.assertEqual(r.type, "download")
			return r.filename, r.filecontent
		finally:
			frappe.set_user("Administrator")
			for k in ("type", "filename", "filecontent", "content_type"):
				frappe.local.response.pop(k, None)

	def mostrar_comision(self, valor):
		frappe.db.set_single_value("Configuracion Plataforma", "mostrar_comision_transportista", valor)
		frappe.clear_document_cache("Configuracion Plataforma", "Configuracion Plataforma")

	def assert400(self, fn, *args, **kw):
		"""The call is refused with DatosInvalidos, the app's HTTP 400 (frappe.ValidationError alone answers 417)."""
		with self.assertRaises(DatosInvalidos) as cm:
			fn(*args, **kw)
		self.assertEqual(cm.exception.http_status_code, 400)
		return cm.exception


# ---------------------------------------------------------------- A. schema
class TestEsquema(BaseDatos):
	def test_campos_nuevos_de_viaje(self):
		meta = frappe.get_meta("Viaje")
		for campo, tipo in (("caja", "Data"), ("fecha_carga_hora", "Datetime"), ("fecha_descarga_hora", "Datetime"),
		                    ("gastos", "Table"), ("documentos", "Table"), ("hubo_incidencias", "Select"),
		                    ("incidencia_tipo", "Select"), ("incidencia_rechazo_tipo", "Select"),
		                    ("incidencia_detalle", "Small Text"), ("incidencia_comentario", "Small Text"),
		                    ("cerrado_por", "Link"), ("cerrado_por_transportista_en", "Datetime")):
			f = meta.get_field(campo)
			self.assertTrue(f, campo)
			self.assertEqual(f.fieldtype, tipo, campo)
			if tipo != "Table":  # a Table field has no column of its own
				self.assertTrue(frappe.db.has_column("Viaje", campo), campo)
		for tabla in ("Gasto Viaje", "Documento Viaje", "Gasto Fijo Transportista"):
			self.assertTrue(frappe.db.table_exists(tabla), tabla)
		self.assertEqual(meta.get_field("gastos").options, "Gasto Viaje")
		self.assertEqual(meta.get_field("documentos").options, "Documento Viaje")
		self.assertEqual(meta.get_field("incidencia_tipo").options.split("\n")[1:], ["Faltante de origen", "Devolución", "Rechazo", "Otro"])
		self.assertEqual(meta.get_field("incidencia_rechazo_tipo").options.split("\n")[1:], ["Daño", "Código cambiado", "Sobrante", "Otro"])
		# existing trips keep the new fields empty: no backfill, no default
		for campo in ("caja", "fecha_carga_hora", "fecha_descarga_hora", "hubo_incidencias", "cerrado_por_transportista_en"):
			self.assertFalse(meta.get_field(campo).default, campo)
		nuevo = self.crear_viaje()
		for campo in ("caja", "fecha_carga_hora", "fecha_descarga_hora", "hubo_incidencias", "incidencia_tipo", "incidencia_comentario",
		              "cerrado_por", "cerrado_por_transportista_en"):
			self.assertFalse(nuevo.get(campo), campo)  # empty: None, or "" for a Select
		self.assertEqual((nuevo.gastos, nuevo.documentos), ([], []))

	def test_campos_multi_y_gastos_fijos(self):
		sup = frappe.get_meta("Supplier").get_field(CAMPO)
		self.assertEqual((sup.fieldtype, sup.default), ("Check", "0"))
		fila = frappe.get_meta("Portal User").get_field(CAMPO)
		self.assertEqual((fila.fieldtype, fila.options.split("\n")), ("Select", ["", "No", "Sí"]))
		tabla = frappe.get_meta("Supplier").get_field(modelo.CAMPO_FIJOS)
		self.assertEqual((tabla.fieldtype, tabla.options), ("Table", "Gasto Fijo Transportista"))
		for dt, campos in (("Gasto Fijo Transportista", ["concepto", "descripcion", "importe_mensual", "notas"]),
		                   ("Gasto Viaje", ["concepto", "modo", "importe", "notas", "capturado_por", "capturado_en"]),
		                   ("Documento Viaje", ["tipo", "archivo", "archivo_file", "nombre_archivo", "nota", "subido_por", "subido_en"])):
			m = frappe.get_meta(dt)
			self.assertTrue(m.istable, dt)
			self.assertEqual([f.fieldname for f in m.fields], campos, dt)
		# Ruling 5: the Supplier table holds the general concepts; Salario / IMSS base live in Gasto Nomina Transportista
		self.assertEqual(frappe.get_meta("Gasto Fijo Transportista").get_field("concepto").options.split("\n"), list(modelo.CONCEPTOS_FIJOS_GENERALES))
		self.assertEqual(modelo.CONCEPTOS_FIJOS_GENERALES, ("Seguro", "Pagos", "Permisos", "Depreciación", "Otro"))
		nomina = frappe.get_meta(modelo.DOCTYPE_NOMINA)
		self.assertFalse(nomina.istable)
		self.assertTrue(frappe.db.table_exists(modelo.DOCTYPE_NOMINA))
		self.assertEqual([f.fieldname for f in nomina.fields], ["transportista", "concepto", "descripcion", "importe_mensual", "notas"])
		self.assertEqual(nomina.get_field("concepto").options.split("\n"), list(modelo.CONCEPTOS_NOMINA))
		self.assertEqual({(p.role, bool(p.read), bool(p.write)) for p in nomina.permissions}, {("System Manager", True, True)})
		self.assertEqual(frappe.get_meta("Documento Viaje").get_field("archivo_file").options, "File")
		# Ruling 2: km/day fields, inherited row > Supplier > ENFA Settings (default 500)
		self.assertEqual(frappe.get_meta("Supplier").get_field(modelo.CAMPO_KM).fieldtype, "Int")
		self.assertEqual(frappe.get_meta("Portal User").get_field(modelo.CAMPO_KM).fieldtype, "Int")
		km = frappe.get_meta("ENFA Settings").get_field("km_por_dia_default")
		self.assertEqual((km.fieldtype, km.default), ("Int", "500"))
		self.assertEqual(frappe.get_meta("Supplier").get_field("custom_gastos_nomina_nota").fieldtype, "HTML")
		self.assertEqual(frappe.get_meta("Gasto Viaje").get_field("concepto").options.split("\n"), list(modelo.CONCEPTOS_VIAJE))
		self.assertEqual(frappe.get_meta("Gasto Viaje").get_field("modo").options.split("\n"), list(modelo.MODOS))
		# amounts have no default anywhere: never prefilled
		self.assertFalse(frappe.get_meta("Gasto Fijo Transportista").get_field("importe_mensual").default)
		self.assertFalse(frappe.get_meta("Gasto Viaje").get_field("importe").default)

	def test_fechas_operativas_con_carta_porte(self):
		viaje = self.viaje_t1()
		self.assertEqual(modelo.fechas_operativas(viaje), {"carga": None, "descarga": None, "fuente": None})
		frappe.get_doc(
			{"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": viaje.name,
			 "carga_fecha": "2026-12-20", "carga_hora": "08:30:00", "descarga_fecha": "2026-12-21", "descarga_hora": "17:15:00"}
		).insert()
		f = modelo.fechas_operativas(viaje.name)
		self.assertEqual((str(f["carga"]), str(f["descarga"]), f["fuente"]), ("2026-12-20 08:30:00", "2026-12-21 17:15:00", "carta_porte"))
		frappe.db.set_value("Viaje", viaje.name, "fecha_carga_hora", "2026-12-20 09:00:00")
		f = modelo.fechas_operativas(viaje.name)
		self.assertEqual((str(f["carga"]), str(f["descarga"]), f["fuente"]), ("2026-12-20 09:00:00", "2026-12-21 17:15:00", "viaje"))


# ---------------------------------------------------------------- B. multi-carrier (L3 hybrid)
class TestMultiTransportista(BaseDatos):
	def test_un_transportista_sin_cambios(self):
		self.assertEqual(self.pagina(USUARIO_T1, self.admin).status_code, 200)
		self.assertEqual(self.pagina(USUARIO_T1, f"/transportista/{SLUG}/operacion").status_code, 200)
		self.assertEqual(self.pagina(USUARIO_T1, "/viajes-abiertos").status_code, 200)
		self.assertEqual(portal.get_party("Supplier", USUARIO_T1), self.t1)
		self.assertEqual(portal.partes_del_usuario("Supplier", USUARIO_T1), [self.t1])
		self.assertEqual(self.como(USUARIO_T1, api_portal.supplier_del_usuario), self.t1)

	def test_dos_filas_apagadas_403_en_todas_partes(self):
		self.segunda_fila()
		self.assertEqual(sorted(portal.partes_del_usuario("Supplier", USUARIO_T1)), sorted([self.t1, self.t2]))
		mensaje = portal.MENSAJE_MULTI["Supplier"]
		with self.assertRaises(portal.ParteAmbigua) as cm:
			self.como(USUARIO_T1, api_portal.supplier_del_usuario, SLUG)
		self.assertIn("más de un transportista", str(cm.exception))
		self.assertRaises(portal.ParteAmbigua, self.como, USUARIO_T1, api_portal.supplier_del_usuario)  # no slug
		self.assertRaises(portal.ParteAmbigua, self.como, USUARIO_T1, portal.require_party, "Supplier")
		for ruta in (self.admin, self.admin_t2, f"/transportista/{SLUG}/operacion", "/viajes-abiertos"):
			r = self.pagina(USUARIO_T1, ruta)
			self.assertEqual(r.status_code, 403, ruta)
			self.assertIn(mensaje, r.get_data(as_text=True), ruta)
		# the trip API answers 403 with the reason; the bid web form refuses too (its insert skips the DocType
		# permission check, as Frappe's web form does, so the controller's party check is what answers)
		viaje = self.viaje_t1()
		abierto = self.crear_viaje()
		frappe.set_user(USUARIO_T1)
		try:
			r = api_transportista.actualizar_estado_operativo(viaje.name, "En camino a recolección")
			self.assertEqual((r["error"], frappe.local.response.http_status_code), ("multi_transportista", 403))
			self.assertIn("más de un transportista", r["mensaje"])
			frappe.flags.in_web_form = True
			try:
				with self.assertRaises(portal.ParteAmbigua):
					frappe.get_doc(
						{"doctype": "Cotizacion Transportista", "viaje": abierto.name, "vehiculo": self.v1, "tarifa": 1000}
					).insert(ignore_permissions=True)
			finally:
				frappe.flags.in_web_form = False
		finally:
			frappe.local.response.http_status_code = None
			frappe.set_user("Administrator")

	def test_cliente_con_dos_filas_403_en_mis_viajes(self):
		cliente2 = self.crear_cliente("_Test ENFA v5 Cliente 2")
		user = self.usuario_web("zz.datos.cli2@test.enfa", ["Customer"])
		for cli in (self.cliente, cliente2):
			frappe.get_doc({"doctype": "Portal User", "parenttype": "Customer", "parent": cli, "parentfield": "portal_users", "user": user}).insert(ignore_permissions=True)
		r = self.pagina(user, "/mis-viajes")
		self.assertEqual(r.status_code, 403)
		self.assertIn("más de un cliente", r.get_data(as_text=True))

	def test_herencia_del_transportista(self):
		self.segunda_fila()
		self.fijar(self.t1, politica=1)  # t1 allows multi-carrier users; its row stays empty (inherits)
		self.assertTrue(portal.multi_permitido(self.t1, USUARIO_T1))
		self.assertFalse(portal.multi_permitido(self.t2, USUARIO_T1))
		self.assertEqual(self.como(USUARIO_T1, api_portal.supplier_del_usuario, SLUG), self.t1)
		self.assertEqual(self.pagina(USUARIO_T1, self.admin).status_code, 200)
		self.assertEqual(self.pagina(USUARIO_T1, self.admin_t2).status_code, 403)
		self.assertRaises(portal.ParteAmbigua, self.como, USUARIO_T1, api_portal.supplier_del_usuario, SLUG_T2)
		# without a slug the user is still ambiguous
		self.assertRaises(portal.ParteAmbigua, self.como, USUARIO_T1, api_portal.supplier_del_usuario)

	def test_la_fila_anula_la_politica(self):
		self.segunda_fila()
		self.fijar(self.t1, politica=0, fila="Sí")  # Supplier off, row on → allowed
		self.fijar(self.t2, politica=1, fila="No")  # Supplier on, row off → denied
		self.assertTrue(portal.multi_permitido(self.t1, USUARIO_T1))
		self.assertFalse(portal.multi_permitido(self.t2, USUARIO_T1))
		self.assertEqual(self.pagina(USUARIO_T1, self.admin).status_code, 200)
		self.assertEqual(self.pagina(USUARIO_T1, self.admin_t2).status_code, 403)
		self.assertEqual(self.como(USUARIO_T1, api_portal.supplier_del_usuario, SLUG), self.t1)
		# the per-trip endpoints accept the slug to disambiguate
		viaje = self.viaje_t1()
		r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name, slug=SLUG)
		self.assertEqual(r["viaje"], viaje.name)
		self.assertRaises(portal.ParteAmbigua, self.como, USUARIO_T1, api_gastos.gastos_viaje, viaje.name)

	def test_staff_invitado_y_otro_transportista(self):
		sm = self.usuario_sistema("zz.datos.sm@test.enfa", ["System Manager"])
		self.assertEqual(self.pagina(sm, self.admin).status_code, 200)
		self.assertEqual(self.pagina(sm, self.admin_t2).status_code, 200)
		self.assertEqual(self.pagina(sm, "/transportista/no-existe-zz/admin").status_code, 404)
		self.assertEqual(self.pagina("Administrator", self.admin).status_code, 200)
		self.assertEqual(self.pagina("Guest", self.admin).status_code, 302)
		self.assertEqual(self.pagina(USUARIO_T2, self.admin).status_code, 403)
		r = self.pagina(USUARIO_T2, self.admin)
		self.assertIn("pertenece a otro transportista", r.get_data(as_text=True))

	def test_rol_supplier_sin_fila_403(self):
		suelto = self.usuario_web("zz.datos.suelto@test.enfa", ["Supplier"])
		r = self.pagina(suelto, self.admin)
		self.assertEqual(r.status_code, 403)
		self.assertIn("no está vinculado a un transportista", r.get_data(as_text=True))
		self.assertFalse(panel.es_transportista(suelto))


# ---------------------------------------------------------------- C. costs and profitability
class TestGastos(BaseDatos):
	def test_gastos_fijos_propios(self):
		r = self.como(USUARIO_T1, api_gastos.gastos_fijos, SLUG)
		self.assertEqual((r["supplier"], r["filas"], r["total_mensual"]), (self.t1, [], 0.0))  # never prefilled
		self.assertEqual(r["conceptos_fijos"], list(modelo.CONCEPTOS_FIJOS))
		filas = [{"concepto": "Seguro", "importe_mensual": 12000}, {"concepto": "Salario", "descripcion": "Operador", "importe_mensual": 18000},
		         {"concepto": "Permisos"}]  # an amount may stay empty
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps(filas))
		self.assertEqual((g["ok"], g["filas"], g["total_mensual"]), (True, 3, 30000.0))
		self.assertEqual(modelo.fijos_mensuales(self.t1), 30000.0)
		guardadas = frappe.get_doc("Supplier", self.t1).get(modelo.CAMPO_FIJOS)
		self.assertEqual([(f.concepto, flt(f.importe_mensual)) for f in guardadas], [("Seguro", 12000.0), ("Permisos", 0.0)])  # Ruling 5: no salary here
		self.assertEqual([(n.concepto, flt(n.importe_mensual)) for n in frappe.get_all(modelo.DOCTYPE_NOMINA, filters={"transportista": self.t1}, fields=["concepto", "importe_mensual"])], [("Salario", 18000.0)])
		r = self.como(USUARIO_T1, api_gastos.gastos_fijos, SLUG)
		self.assertEqual([(f["concepto"], flt(f["importe_mensual"])) for f in r["filas"]], [("Seguro", 12000.0), ("Permisos", 0.0), ("Salario", 18000.0)])  # one list for the carrier
		# another carrier's slug → 403; the staff by slug may read
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_gastos.gastos_fijos, SLUG)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_gastos.guardar_gastos_fijos, SLUG, json.dumps(filas))
		self.assertEqual(self.como("Administrator", api_gastos.gastos_fijos, SLUG)["total_mensual"], 30000.0)
		# invalid rows save nothing
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Yate"}]))
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": -1}]))
		self.assertEqual(modelo.fijos_mensuales(self.t1), 30000.0)
		self.assertNotIn(api_gastos.guardar_gastos_fijos, frappe.guest_methods)

	def test_gastos_del_viaje_propio(self):
		viaje = self.viaje_t1()
		r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name)
		self.assertEqual((r["filas"], r["rentabilidad"]["rentabilidad"], r["rentabilidad"]["capturado"]), ([], None, False))
		filas = [{"concepto": "Combustible", "modo": "Exacto", "importe": 800}, {"concepto": "Casetas", "importe": 400},
		         {"concepto": "Comidas", "modo": "Conservador"}]
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps(filas), caja="CAJA-77", fecha_carga_hora="2026-12-20 08:00:00")
		self.assertEqual((g["ok"], g["filas"]), (True, 3))
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual([(x.concepto, x.modo, flt(x.importe)) for x in doc.gastos], [("Combustible", "Exacto", 800.0), ("Casetas", "Realista", 400.0), ("Comidas", "Conservador", 0.0)])
		self.assertEqual(doc.gastos[0].capturado_por, USUARIO_T1)
		self.assertEqual((doc.caja, str(doc.fecha_carga_hora)), ("CAJA-77", "2026-12-20 08:00:00"))
		self.assertEqual(modelo.variable_viaje(doc), 1200.0)
		# other carrier → 403; unknown trip → 404; invalid mode / concept → nothing saved
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_gastos.gastos_viaje, viaje.name)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps(filas))
		self.assertRaises(frappe.DoesNotExistError, self.como, USUARIO_T1, api_gastos.gastos_viaje, "VIA-0000-99999")
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps([{"concepto": "Combustible", "modo": "Optimista"}]))
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps([{"concepto": "Peaje"}]))
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).gastos), 3)
		# an unawarded trip belongs to nobody
		abierto = self.crear_viaje()
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T1, api_gastos.gastos_viaje, abierto.name)

	def test_rentabilidad_formula(self):
		viaje = self.viaje_t1(tarifa=20000)
		self.assertEqual(viaje.tier, "Marketplace")
		comision = flt(viaje.comision_monto)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": 30000}]))
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps([{"concepto": "Combustible", "importe": 1200}]))
		# km fallback while the trip is not delivered: fecha_entrega is empty
		frappe.db.set_value("Viaje", viaje.name, "distancia_km", 1000)
		r = modelo.rentabilidad(viaje.name)
		self.assertEqual((r["ingreso"], r["ingreso_detalle"]["base"], r["ingreso_etiqueta"]), (flt(20000 - comision, 2), "ingreso", "Ingreso por viaje"))
		self.assertNotIn("tarifa", r["ingreso_detalle"])  # D1: the fee stays hidden while mostrar_comision_transportista is off
		self.assertEqual((r["variable"], r["fijos_mensuales"], r["base_prorrateo"], r["fijo_prorrateado"]), (1200.0, 30000.0, "km", 2000.0))
		self.assertEqual((r["km_por_dia"], r["km_por_dia_fuente"], r["nota_prorrateo"]), (500, "plataforma", modelo.NOTA_KM))
		self.assertEqual(r["rentabilidad"], flt(20000 - comision - 1200 - 2000, 2))
		# by days once delivered: fecha → fecha_entrega inclusive
		fecha = getdate(viaje.fecha)
		frappe.db.set_value("Viaje", viaje.name, {"fecha_entrega": add_days(fecha, 2), "precio_cliente": 999999, "costo_cotizado": 123456, "precio_cotizado": 654321})
		r = modelo.rentabilidad(viaje.name)
		self.assertEqual((r["dias"], r["base_prorrateo"], r["fijo_prorrateado"], r["nota_prorrateo"]), (3, "dias", 3000.0, None))
		self.assertEqual(r["rentabilidad"], flt(20000 - comision - 1200 - 3000, 2))
		plano = json.dumps(r, default=str)
		for ajeno in ("999999", "123456", "654321", "precio_cliente", "costo_cotizado"):
			self.assertNotIn(ajeno, plano, ajeno)  # customer price and platform baselines never leak
		# nothing captured → no figure; no fixed costs → prorated 0 but still a figure once variable exists
		otro = self.viaje_t1()
		self.assertIsNone(modelo.rentabilidad(otro.name)["rentabilidad"])
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([]))
		r = modelo.rentabilidad(viaje.name)
		self.assertEqual((r["fijos_mensuales"], r["fijo_prorrateado"], r["rentabilidad"]), (0.0, 0.0, flt(20000 - comision - 1200, 2)))
		# Reseller trip: revenue is the plain tarifa
		reseller = frappe._dict(cotizacion_aceptada="x", tarifa=5000, tier="Reseller", comision_monto=700)
		self.assertEqual(modelo.ingreso_transportista(reseller, mostrar_comision=False), (5000.0, {"etiqueta": "Ingreso por viaje", "mostrar_comision": False, "base": "ingreso"}))
		self.assertEqual(modelo.ingreso_transportista(reseller, mostrar_comision=True), (5000.0, {"etiqueta": "Ingreso por viaje", "mostrar_comision": True, "base": "tarifa", "tarifa": 5000.0, "comision_monto": 0.0}))
		self.assertEqual(modelo.ingreso_transportista(frappe._dict(cotizacion_aceptada=None, tarifa=None), mostrar_comision=False), (None, {"etiqueta": "Ingreso por viaje", "mostrar_comision": False, "base": None}))
		self.assertEqual(modelo.prorrateo_fijos(frappe._dict(fecha=None, fecha_entrega=None, distancia_km=0), 3000), (None, None, None, None))


	def test_d1_comision_oculta_salvo_bandera(self):
		"""Ruling 1 / D1: off (default), the carrier gets only the net "Ingreso por viaje"; on, tarifa + comision_monto + ingreso."""
		viaje = self.viaje_t1(tarifa=20000)
		comision = flt(viaje.comision_monto)
		self.assertTrue(comision > 0)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps([{"concepto": "Combustible", "importe": 1200}]))
		frappe.db.set_value("Viaje", viaje.name, "precio_cliente", 777777)
		try:
			self.mostrar_comision(0)
			r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name)
			plano = json.dumps(r, default=str)
			for oculto in ('"tarifa"', "comision_monto", "777777", "precio_cliente"):
				self.assertNotIn(oculto, plano, oculto)
			rent = r["rentabilidad"]
			self.assertEqual((rent["ingreso"], rent["ingreso_detalle"]["base"], rent["ingreso_detalle"]["etiqueta"], rent["ingreso_detalle"]["mostrar_comision"]),
			                 (flt(20000 - comision, 2), "ingreso", "Ingreso por viaje", False))
			self.assertEqual(rent["rentabilidad"], flt(20000 - comision - 1200, 2))  # profitability on the net
			g = self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, caja="C-1")
			self.assertNotIn('"tarifa"', json.dumps(g, default=str))
			self.mostrar_comision(1)
			r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name)
			det = r["rentabilidad"]["ingreso_detalle"]
			self.assertEqual((det["base"], det["tarifa"], det["comision_monto"], det["mostrar_comision"]), ("tarifa − comision_monto", 20000.0, comision, True))
			self.assertEqual((r["rentabilidad"]["ingreso"], r["rentabilidad"]["rentabilidad"]), (flt(20000 - comision, 2), flt(20000 - comision - 1200, 2)))
			self.assertNotIn("777777", json.dumps(r, default=str))  # precio_cliente never, flag or no flag
		finally:
			self.mostrar_comision(0)

	def test_d2_filas_omitidas_no_tocan_y_lista_vacia_borra(self):
		viaje = self.viaje_t1()
		filas = [{"concepto": "Combustible", "importe": 800}, {"concepto": "Casetas", "importe": 400}]
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps(filas))
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, caja="CAJA-1")  # filas omitted
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, "", caja="CAJA-2")  # empty text = omitted
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual(([(g.concepto, flt(g.importe)) for g in doc.gastos], doc.caja), ([("Combustible", 800.0), ("Casetas", 400.0)], "CAJA-2"))
		self.assertEqual(self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, "[]")["filas"], 0)  # explicit [] clears
		self.assertEqual(frappe.get_doc("Viaje", viaje.name).gastos, [])
		# fixed costs, both stores
		fijas = [{"concepto": "Seguro", "importe_mensual": 12000}, {"concepto": "Salario", "importe_mensual": 18000}]
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps(fijas))
		self.assertEqual(modelo.fijos_mensuales(self.t1), 30000.0)
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=600)  # filas omitted: km only
		self.assertEqual((g["filas"], g["total_mensual"], g["km_por_dia"]), (2, 30000.0, 600))
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, "")
		self.assertEqual((g["filas"], modelo.fijos_mensuales(self.t1)), (2, 30000.0))
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, "[]")
		self.assertEqual((g["filas"], g["total_mensual"], modelo.fijos_mensuales(self.t1)), (0, 0.0, 0.0))
		self.assertEqual(frappe.db.count(modelo.DOCTYPE_NOMINA, {"transportista": self.t1}), 0)
		self.assertEqual(frappe.get_doc("Supplier", self.t1).get(modelo.CAMPO_FIJOS), [])
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, modelo.CAMPO_KM), 600)  # untouched by the row saves

	def test_d3_importes_invalidos_y_filas_vacias(self):
		viaje = self.viaje_t1(tarifa=20000)

		def guardar(filas, **kw):
			return self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, filas, **kw)

		# blank and zero amounts are stored as 0 (NOT NULL column) and count as nothing: no figure yet
		g = guardar(json.dumps([{"concepto": "Casetas"}, {"concepto": "Comidas", "importe": ""}, {"concepto": "Llantas", "importe": 0}]))
		self.assertEqual((g["filas"], g["rentabilidad"]["capturado"], g["rentabilidad"]["rentabilidad"]), (3, False, None))
		self.assertEqual([flt(x.importe) for x in frappe.get_doc("Viaje", viaje.name).gastos], [0.0, 0.0, 0.0])
		self.assertFalse(modelo.rentabilidad(viaje.name)["capturado"])
		# a positive amount is a capture
		g = guardar(json.dumps([{"concepto": "Casetas", "importe": "350.50"}]))
		self.assertEqual((g["rentabilidad"]["capturado"], g["rentabilidad"]["variable"]), (True, 350.5))
		self.assertIsNotNone(g["rentabilidad"]["rentabilidad"])
		# refused with a 400: text, separators, NaN, exponents, oversized, negative, booleans
		for malo in ("abc", "12,5", "NaN", "1e5", "$100"):
			e = self.assert400(guardar, json.dumps([{"concepto": "Casetas", "importe": malo}]))
			self.assertIn("no es un número válido", str(e))
		self.assert400(guardar, '[{"concepto": "Casetas", "importe": NaN}]')
		self.assert400(guardar, '[{"concepto": "Casetas", "importe": Infinity}]')
		self.assert400(guardar, json.dumps([{"concepto": "Casetas", "importe": 10 ** 12}]))
		self.assert400(guardar, json.dumps([{"concepto": "Casetas", "importe": -5}]))
		self.assert400(guardar, json.dumps([{"concepto": "Casetas", "importe": True}]))
		# malformed JSON, not a list, invalid dates, unload before load
		self.assertIn("JSON", str(self.assert400(guardar, "[{")))
		self.assert400(guardar, json.dumps({"concepto": "Casetas"}))
		self.assert400(guardar, None, fecha_carga_hora="garbage")
		self.assert400(guardar, None, fecha_descarga_hora="2026-13-45 99:00:00")
		self.assert400(guardar, None, fecha_carga_hora="2026-12-20 10:00:00", fecha_descarga_hora="2026-12-20 09:00:00")
		# nothing of the above was saved
		self.assertEqual([(x.concepto, flt(x.importe)) for x in frappe.get_doc("Viaje", viaje.name).gastos], [("Casetas", 350.5)])
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "fecha_carga_hora"))
		# fixed costs follow the same rule
		self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": "mil"}]))
		self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, "{bad")
		self.assertEqual(modelo.fijos_mensuales(self.t1), 0.0)

	def test_regla2_km_por_dia_herencia_y_nota(self):
		viaje = self.viaje_t1(tarifa=20000)
		comision = flt(viaje.comision_monto)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "importe_mensual": 30000}]))
		frappe.db.set_value("Viaje", viaje.name, "distancia_km", 1000)
		frappe.db.set_single_value("ENFA Settings", "km_por_dia_default", 0)
		self.assertEqual(modelo.km_por_dia(self.t1, USUARIO_T1), {"valor": 500, "fuente": "plataforma"})  # empty setting = 500
		r = modelo.rentabilidad(viaje.name, user=USUARIO_T1)
		self.assertEqual((r["base_prorrateo"], r["fijo_prorrateado"], r["km_por_dia"], r["km_por_dia_fuente"], r["nota_prorrateo"]),
		                 ("km", 2000.0, 500, "plataforma", "estimado por km; faltan fechas"))
		frappe.db.set_single_value("ENFA Settings", "km_por_dia_default", 400)
		self.assertEqual(modelo.km_por_dia(self.t1, USUARIO_T1), {"valor": 400, "fuente": "plataforma"})
		self.assertEqual(modelo.rentabilidad(viaje.name, user=USUARIO_T1)["fijo_prorrateado"], 2500.0)  # 30000 / 30 × 1000 / 400
		# the Supplier's own value, set by the carrier from its panel
		g = self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia="600")
		self.assertEqual((g["km_por_dia"], g["km_por_dia_fuente"]), (600, "transportista"))
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, modelo.CAMPO_KM), 600)
		self.assertEqual(modelo.rentabilidad(viaje.name, user=USUARIO_T1)["fijo_prorrateado"], flt(30000 / 30 * 1000 / 600, 2))
		# the user's row on the Supplier wins
		frappe.db.set_value("Portal User", self.fila_portal(self.t1, USUARIO_T1), modelo.CAMPO_KM, 250)
		self.assertEqual(modelo.km_por_dia(self.t1, USUARIO_T1), {"valor": 250, "fuente": "fila"})
		r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name)["rentabilidad"]
		self.assertEqual((r["km_por_dia"], r["km_por_dia_fuente"], r["fijo_prorrateado"]), (250, "fila", 4000.0))
		# F2 (instructions-26123103): fixed costs alone are no capture, so no figure yet; a per-trip row above zero brings it,
		# with the fixed costs prorated by the inherited km/day
		self.assertIsNone(r["rentabilidad"])
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, json.dumps([{"concepto": "Casetas", "importe": 100}]))
		r = self.como(USUARIO_T1, api_gastos.gastos_viaje, viaje.name)["rentabilidad"]
		self.assertEqual((r["capturado"], r["fijo_prorrateado"], r["rentabilidad"]), (True, 4000.0, flt(20000 - comision - 4000 - 100, 2)))
		# another user of the Supplier without a row value inherits the Supplier
		self.assertEqual(modelo.km_por_dia(self.t1, "Administrator"), {"valor": 600, "fuente": "transportista"})
		self.assertEqual(self.como("Administrator", api_gastos.gastos_fijos, SLUG)["km_por_dia_fuente"], "transportista")
		# 0 or empty inherit again; invalid values 400
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=0)
		self.assertEqual(modelo.km_por_dia(self.t1, "Administrator"), {"valor": 400, "fuente": "plataforma"})
		for malo in ("abc", "-5", 99999, "1.5"):
			self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=malo)
		# the km fallback applies only without dates: with fecha_entrega the days rule applies and no note is given
		frappe.db.set_value("Viaje", viaje.name, "fecha_entrega", add_days(getdate(viaje.fecha), 1))
		r = modelo.rentabilidad(viaje.name, user=USUARIO_T1)
		self.assertEqual((r["base_prorrateo"], r["dias"], r["fijo_prorrateado"], r["nota_prorrateo"]), ("dias", 2, 2000.0, None))

	def test_regla5_nomina_fuera_del_alcance_de_operaciones(self):
		ops = self.usuario_sistema("zz.datos.ops@test.enfa", ["Operaciones"])
		sm = self.usuario_sistema("zz.datos.sm3@test.enfa", ["System Manager"])
		filas = [{"concepto": "Seguro", "importe_mensual": 12000}, {"concepto": "Salario", "descripcion": "Operador", "importe_mensual": 18000},
		         {"concepto": "IMSS base", "importe_mensual": 2000}]
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps(filas))
		self.assertEqual([(f.concepto, flt(f.importe_mensual)) for f in frappe.get_doc("Supplier", self.t1).get(modelo.CAMPO_FIJOS)], [("Seguro", 12000.0)])
		nomina = frappe.get_all(modelo.DOCTYPE_NOMINA, filters={"transportista": self.t1}, fields=["name", "concepto", "importe_mensual"], order_by="creation asc, name asc")
		self.assertEqual([(n.concepto, flt(n.importe_mensual)) for n in nomina], [("Salario", 18000.0), ("IMSS base", 2000.0)])
		# Operaciones reads the Supplier and its general fixed costs, never the payroll
		frappe.set_user(ops)
		try:
			self.assertTrue(frappe.has_permission("Supplier", "read"))
			self.assertFalse(frappe.has_permission("Supplier", "write"))
			generales = frappe.get_list("Gasto Fijo Transportista", parent_doctype="Supplier", filters={"parenttype": "Supplier", "parent": self.t1}, fields=["concepto", "importe_mensual"])
			self.assertEqual([(g.concepto, flt(g.importe_mensual)) for g in generales], [("Seguro", 12000.0)])
			self.assertFalse(frappe.has_permission(modelo.DOCTYPE_NOMINA, "read"))
			self.assertRaises(frappe.PermissionError, frappe.get_list, modelo.DOCTYPE_NOMINA, filters={"transportista": self.t1}, fields=["importe_mensual"])
			self.assertFalse(frappe.get_doc(modelo.DOCTYPE_NOMINA, nomina[0].name).has_permission("read"))
			self.assertRaises(frappe.PermissionError, frappe.get_doc(modelo.DOCTYPE_NOMINA, nomina[0].name).check_permission, "read")
			self.assertRaises(frappe.PermissionError, api_gastos.gastos_fijos, SLUG)  # no Portal User row and not System Manager
		finally:
			frappe.set_user("Administrator")
		# System Manager: all; the carrier: its own, as one list; the other carrier: nothing
		frappe.set_user(sm)
		try:
			self.assertTrue(frappe.has_permission(modelo.DOCTYPE_NOMINA, "read"))
			self.assertEqual(len(frappe.get_list(modelo.DOCTYPE_NOMINA, filters={"transportista": self.t1}, fields=["importe_mensual"])), 2)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.como(sm, api_gastos.gastos_fijos, SLUG)["total_mensual"], 32000.0)
		r = self.como(USUARIO_T1, api_gastos.gastos_fijos, SLUG)
		self.assertEqual(([(f["concepto"], flt(f["importe_mensual"])) for f in r["filas"]], r["total_mensual"]),
		                 ([("Seguro", 12000.0), ("Salario", 18000.0), ("IMSS base", 2000.0)], 32000.0))
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_gastos.gastos_fijos, SLUG)
		self.assertFalse(frappe.has_permission(modelo.DOCTYPE_NOMINA, "read", user=USUARIO_T1))
		# saving again updates the payroll documents in place: same names, new amounts
		self.como(USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps(filas[:2] + [{"concepto": "IMSS base", "importe_mensual": 2500}]))
		despues = frappe.get_all(modelo.DOCTYPE_NOMINA, filters={"transportista": self.t1}, fields=["name", "importe_mensual"], order_by="creation asc, name asc")
		self.assertEqual(([d.name for d in despues], [flt(d.importe_mensual) for d in despues]), ([n.name for n in nomina], [18000.0, 2500.0]))
		self.assertEqual(modelo.fijos_mensuales(self.t1), 32500.0)


	def test_n2_km_por_dia_negativo_400(self):
		"""N2: below 0 → 400 (so do decimals, booleans, text and values above 5000); 0 or empty inherit; 1–5000 set."""
		for malo in (-5, "-5", -1, 5001, "5001", 2.5, "2.5", True, "abc", "9" * 50):
			self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=malo)
		self.assertIn("negativos", str(self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, km_por_dia=-5)))
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, modelo.CAMPO_KM), 0)  # nothing saved
		self.assertEqual((modelo.km_por_dia_valido(0), modelo.km_por_dia_valido("0"), modelo.km_por_dia_valido("")), (None, None, None))
		self.assertEqual((modelo.km_por_dia_valido(1), modelo.km_por_dia_valido("5000")), (1, 5000))
		self.assertRaises(DatosInvalidos, modelo.km_por_dia_valido, -1)

	def test_n3_entrada_malformada_400_y_nada_guardado(self):
		"""N3: crafted input answers 400, never 500: numbers or objects in text fields, huge integers, date-times with a
		timezone, non-text ids."""
		viaje = self.viaje_t1()

		def guardar(filas, **kw):
			return self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, viaje.name, filas, **kw)

		for fila in ({"concepto": 5}, {"concepto": "Casetas", "notas": 7}, {"concepto": "Casetas", "modo": 1}, {"concepto": ["Casetas"]},
		             {"concepto": "Casetas", "notas": {"a": 1}}, {"concepto": True}):
			self.assertIn("debe ser texto", str(self.assert400(guardar, json.dumps([fila]))), fila)
		self.assertIn("debe ser texto", str(self.assert400(guardar, None, caja=123)))
		self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_fijos, SLUG, json.dumps([{"concepto": "Seguro", "descripcion": 9}]))
		# huge integers: too large for a float, and beyond Python's own int-parsing limit (a JSON error)
		self.assertIn("no es un número válido", str(self.assert400(guardar, '[{"concepto": "Casetas", "importe": 1' + "0" * 400 + "}]")))
		self.assertIn("JSON", str(self.assert400(guardar, '[{"concepto": "Casetas", "importe": 1' + "0" * 5000 + "}]")))
		self.assert400(guardar, json.dumps([{"concepto": "Casetas", "importe": "1" + "0" * 60}]))
		# a date-time with a timezone (what JS toISOString() sends) is refused; the naive local form is taken, T or space
		for con_zona in ("2026-12-20T10:00:00Z", "2026-12-20T10:00:00+05:00", "2026-12-20 10:00:00-06:00"):
			self.assertIn("sin zona horaria", str(self.assert400(guardar, None, fecha_carga_hora=con_zona)), con_zona)
		self.assert400(guardar, None, fecha_descarga_hora=20261220)
		self.assert400(guardar, None, fecha_descarga_hora="2026-12-20 10:00:00." + "0" * 40)  # over 40 characters
		guardar(None, fecha_descarga_hora="  2026-12-20 10:00:00  ")  # surrounding spaces are harmless
		self.assertEqual(frappe.get_doc("Viaje", viaje.name).gastos, [])
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "fecha_carga_hora"))
		guardar(None, fecha_carga_hora="2026-12-20T10:00:00", fecha_descarga_hora="2026-12-21 08:30:00")
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, ["fecha_carga_hora", "fecha_descarga_hora"]),
		                 (datetime(2026, 12, 20, 10, 0), datetime(2026, 12, 21, 8, 30)))
		# a non-text slug or trip id is a wrong id (403 / 404), never a 500
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T1, api_gastos.gastos_fijos, 12345)
		self.assertRaises(frappe.DoesNotExistError, self.como, "Administrator", api_gastos.gastos_fijos, 12345)
		self.assertRaises(frappe.DoesNotExistError, self.como, USUARIO_T1, api_gastos.gastos_viaje, 12345)


# ---------------------------------------------------------------- D. closing flow and documents
class TestCierre(BaseDatos):
	def test_subir_y_descargar_documentos(self):
		viaje = self.viaje_t1()
		r = self.subir(USUARIO_T1, viaje.name, nota="foto de entrega")
		self.assertTrue(r["ok"])
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual([(d.tipo, d.nombre_archivo, d.subido_por) for d in doc.documentos], [("Evidencia", "evidencia.pdf", USUARIO_T1)])
		archivo = frappe.get_doc("File", doc.documentos[0].archivo_file)  # D4: the row links its exact File
		self.assertEqual((archivo.is_private, archivo.attached_to_doctype, archivo.attached_to_name, archivo.file_url), (1, "Viaje", viaje.name, doc.documentos[0].archivo))
		# download own, another carrier refused, unknown row 404
		frappe.set_user(USUARIO_T1)
		try:
			api_cierre.descargar_documento_viaje(viaje.name, doc.documentos[0].name)
			self.assertEqual((frappe.local.response.type, frappe.local.response.filename, frappe.local.response.filecontent), ("download", "evidencia.pdf", PDF))
		finally:
			frappe.set_user("Administrator")
			for k in ("type", "filename", "filecontent", "content_type"):
				frappe.local.response.pop(k, None)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_cierre.descargar_documento_viaje, viaje.name, doc.documentos[0].name)
		self.assertRaises(frappe.DoesNotExistError, self.como, USUARIO_T1, api_cierre.descargar_documento_viaje, viaje.name, "no-existe")
		self.assertRaises(frappe.PermissionError, self.subir, USUARIO_T2, viaje.name)
		lista = self.como(USUARIO_T1, api_cierre.documentos_viaje, viaje.name)
		self.assertEqual(len(lista["documentos"]), 1)
		self.assertNotIn("/private/files", json.dumps(lista, default=str))  # no URL leaves the endpoint
		# bad extension, empty content, wrong type, damaged PDF, bytes that are not what the name says, broken XML
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, nombre="virus.exe")
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, contenido=b"")
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, tipo="Contrato")
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, contenido=b"%PDF-1.4\ntrailer<<>>\n%%EOF\n")
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, nombre="foto.png", contenido=PDF)
		self.assertRaises(frappe.ValidationError, self.subir, USUARIO_T1, viaje.name, tipo="Factura", nombre="f.xml", contenido=b"<cfdi")
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).documentos), 1)
		for m in (api_cierre.subir_documento_viaje, api_cierre.descargar_documento_viaje, api_cierre.cerrar_viaje):
			self.assertNotIn(m, frappe.guest_methods)

	def test_factura_es_solo_un_archivo(self):
		viaje = self.viaje_t1()
		antes = frappe.db.get_value("Viaje", viaje.name, "estado_financiero_transportista")
		r = self.subir(USUARIO_T1, viaje.name, tipo="Factura", nombre="factura.xml", contenido=XML)
		self.assertEqual(r["estado_financiero_transportista"], antes)
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "estado_financiero_transportista"), "Pendiente de liquidación")
		self.assertEqual(frappe.db.count("Purchase Invoice", {"custom_viaje": viaje.name}), 0)

	def test_file_api_sigue_cerrada_al_transportista(self):
		from frappe.handler import check_write_permission

		viaje = self.viaje_t1()
		self.assertFalse(frappe.has_permission("Viaje", "write", user=USUARIO_T1))
		frappe.set_user(USUARIO_T1)
		try:
			with self.assertRaises(frappe.PermissionError):
				check_write_permission("Viaje", viaje.name)
			# tripwire for the ticket in spec 16.7 (older than PR #21): Frappe lets a signed-in user insert a File through
			# the Document API as its owner, attached to a document it cannot write. When this assertion starts failing the
			# gap is closed: update 19.4 and 16.7.
			colado = frappe.get_doc({"doctype": "File", "file_name": "colado.pdf", "is_private": 1, "content": PDF,
			                         "attached_to_doctype": "Viaje", "attached_to_name": viaje.name}).insert()
			self.assertEqual(colado.owner, USUARIO_T1)
		finally:
			frappe.set_user("Administrator")

	def test_cerrar_exige_evidencia_e_incidencias(self):
		viaje = self.viaje_t1()
		# not delivered yet
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No")
		viaje = self.entregar(viaje)
		self.assertEqual(viaje.status, "Entregado")
		# no evidencia yet
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No")
		self.subir(USUARIO_T1, viaje.name, tipo="Factura", nombre="f.pdf")  # a factura is not an evidencia
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No")
		self.subir(USUARIO_T1, viaje.name)
		# the incidencias tree
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "")
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí")
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí", "Rechazo")
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí", "Otro")
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí", "Rechazo", "Otro")
		# another carrier never closes it
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, api_cierre.cerrar_viaje, viaje.name, "No")
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Entregado")
		r = self.como(USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí", "Rechazo", "Daño", "Caja golpeada en la esquina")
		self.assertEqual((r["status"], r["incidencia_tipo"], r["incidencia_rechazo_tipo"]), ("Cerrado", "Rechazo", "Daño"))
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual((doc.status, doc.hubo_incidencias, doc.incidencia_detalle), ("Cerrado", "Sí", "Caja golpeada en la esquina"))
		self.assertTrue(doc.fecha_cierre and doc.cerrado_por_transportista_en)
		self.assertEqual(doc.cerrado_por, USUARIO_T1)
		self.assertEqual(doc.estado_operativo, "Entregado")
		# closed is final here
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No")
		# "No" clears the tree
		otro = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, otro.name)
		r = self.como(USUARIO_T1, api_cierre.cerrar_viaje, otro.name, "No", "Rechazo", "Daño", "ignorado")
		self.assertEqual((r["status"], r["incidencia_tipo"], r["incidencia_detalle"]), ("Cerrado", None, None))


	def test_d4_nombres_hostiles_y_enlace_exacto_al_file(self):
		viaje, otro = self.viaje_t1(), self.viaje_t1()
		casos = {
			"../../etc/<b>passwd</b>.PDF": "passwd.pdf",
			"<img src=x onerror=alert(1)>.pdf": "documento.pdf",
			"a/b\\c%d?e#f.pdf": "c_d_e_f.pdf",
			"  evidencia 'final' & \"más\"  .pdf": "evidencia final más.pdf",
			("x" * 200) + ".pdf": ("x" * 136) + ".pdf",
		}
		for enviado, esperado in casos.items():
			r = self.subir(USUARIO_T1, viaje.name, nombre=enviado)
			self.assertEqual(r["documento"]["nombre_archivo"], esperado, enviado)
		self.assertEqual(api_cierre.nombre_seguro("sin_extension"), "")
		self.assert400(self.subir, USUARIO_T1, viaje.name, nombre="<script>alert(1)</script>")  # nothing usable is left
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual(len(doc.documentos), 5)
		for d in doc.documentos:
			archivo = frappe.get_doc("File", d.archivo_file)
			self.assertEqual((archivo.attached_to_doctype, archivo.attached_to_name, archivo.file_url), ("Viaje", viaje.name, d.archivo))
			for malo in ("<", ">", "/", "\\", "&", '"', "'"):
				self.assertNotIn(malo, d.nombre_archivo)
		# the same bytes five times on one trip: five rows, five File records (Frappe shares one disk file), all download
		self.assertEqual(len({d.archivo_file for d in doc.documentos}), 5)
		for d in doc.documentos:
			self.assertEqual(self.descargar(USUARIO_T1, viaje.name, d.name), (d.nombre_archivo, PDF))
		# the same bytes on another trip, and the same name with other bytes: each row reaches its own File
		otro_pdf = pdf_bytes((7, 7, 7))
		self.assertNotEqual(otro_pdf, PDF)
		self.subir(USUARIO_T1, otro.name, nombre="passwd.pdf")
		self.subir(USUARIO_T1, otro.name, nombre="passwd.pdf", contenido=otro_pdf)
		filas_otro = frappe.get_doc("Viaje", otro.name).documentos
		self.assertEqual([self.descargar(USUARIO_T1, otro.name, d.name)[1] for d in filas_otro], [PDF, otro_pdf])
		self.assertEqual(self.descargar(USUARIO_T1, viaje.name, doc.documentos[0].name)[1], PDF)
		self.assertNotEqual(frappe.db.get_value("File", filas_otro[0].archivo_file, "file_url"), frappe.db.get_value("File", filas_otro[1].archivo_file, "file_url"))
		# a row of one trip never serves another trip's document
		self.assertRaises(frappe.DoesNotExistError, self.como, USUARIO_T1, api_cierre.descargar_documento_viaje, otro.name, doc.documentos[0].name)

	def test_regla3_detalle_solo_para_otro_y_comentario_opcional(self):
		def listo():
			v = self.entregar(self.viaje_t1())
			self.subir(USUARIO_T1, v.name)
			return v

		def cerrar(v, *args, **kw):
			return self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, *args, **kw)

		v = listo()
		self.assertIn("obligatorio para «Otro»", str(self.assert400(cerrar, v, "Sí", "Otro")))
		self.assert400(cerrar, v, "Sí", "Rechazo", "Otro")
		self.assert400(cerrar, v, "Sí", "Rechazo", "Otro", "", "un comentario no sustituye al detalle")
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "status"), "Entregado")
		# a standard type closes without any text; the comment is kept when given
		r = cerrar(v, "Sí", "Faltante de origen", incidencia_comentario="Faltaron 2 tarimas en origen")
		self.assertEqual((r["status"], r["incidencia_tipo"], r["incidencia_detalle"], r["incidencia_comentario"]),
		                 ("Cerrado", "Faltante de origen", None, "Faltaron 2 tarimas en origen"))
		self.assertEqual(frappe.db.get_value("Viaje", v.name, ["incidencia_detalle", "incidencia_comentario"], as_dict=True),
		                 {"incidencia_detalle": None, "incidencia_comentario": "Faltaron 2 tarimas en origen"})
		v = listo()
		r = cerrar(v, "Sí", "Rechazo", "Daño")  # a standard rejection type, no text at all
		self.assertEqual((r["status"], r["incidencia_rechazo_tipo"], r["incidencia_detalle"], r["incidencia_comentario"]), ("Cerrado", "Daño", None, None))
		v = listo()
		r = cerrar(v, "Sí", "Otro", None, "Se cambió la ruta a petición del cliente", "Con comentario")
		self.assertEqual((r["incidencia_detalle"], r["incidencia_comentario"]), ("Se cambió la ruta a petición del cliente", "Con comentario"))
		v = listo()
		r = cerrar(v, "No", incidencia_comentario="Todo en orden, entrega a las 9:00")  # the comment is always available
		self.assertEqual((r["hubo_incidencias"], r["incidencia_tipo"], r["incidencia_comentario"]), ("No", None, "Todo en orden, entrega a las 9:00"))
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "incidencia_comentario"), "Todo en orden, entrega a las 9:00")

	def test_regla4_cerrado_solo_lectura_para_el_transportista_y_cierre_de_staff(self):
		sm = self.usuario_sistema("zz.datos.sm4@test.enfa", ["System Manager"])
		v = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 400}]))
		r = self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No")
		self.assertEqual((r["cerrado_por"], bool(r["cerrado_por_transportista_en"])), (USUARIO_T1, True))
		fila = frappe.get_doc("Viaje", v.name).documentos[0].name
		# the carrier only reads and downloads now
		e = self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 999}]))
		self.assertIn("Viaje cerrado — no se pueden modificar gastos", str(e))
		self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, v.name, caja="X")
		self.assertIn("no se pueden agregar documentos", str(self.assert400(self.subir, USUARIO_T1, v.name)))
		self.assert400(self.como, USUARIO_T1, api_cierre.cerrar_viaje, v.name, "Sí", "Otro", None, "ya cerrado")
		g = self.como(USUARIO_T1, api_gastos.gastos_viaje, v.name)
		self.assertEqual((g["editable"], g["status"], [flt(x["importe"]) for x in g["filas"]]), (False, "Cerrado", [400.0]))
		self.assertFalse(self.como(USUARIO_T1, api_cierre.documentos_viaje, v.name)["editable"])
		self.assertEqual(self.descargar(USUARIO_T1, v.name, fila)[1], PDF)
		doc = frappe.get_doc("Viaje", v.name)
		self.assertEqual((doc.hubo_incidencias, flt(doc.gastos[0].importe), len(doc.documentos)), ("No", 400.0, 1))
		# staff may still correct, with a trail: a Version row (Viaje tracks changes) and a timeline note
		g = self.como(sm, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 450}]), slug=SLUG)
		self.assertEqual((g["filas"], flt(frappe.get_doc("Viaje", v.name).gastos[0].importe)), (1, 450.0))
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Viaje", "reference_name": v.name, "comment_type": "Info", "content": ["like", "%después del cierre por staff%"]}))
		self.assertTrue(frappe.get_meta("Viaje").track_changes)  # the Version diff; Document.save skips Version rows while frappe.in_test
		# a cancelled trip is final for the carrier too
		c = self.viaje_t1()
		frappe.db.set_value("Viaje", c.name, "status", "Cancelado")
		e = self.assert400(self.como, USUARIO_T1, api_gastos.guardar_gastos_viaje, c.name, json.dumps([{"concepto": "Casetas", "importe": 1}]))
		self.assertIn("Viaje cancelado — no se pueden modificar gastos", str(e))
		self.assert400(self.subir, USUARIO_T1, c.name)
		# a staff close from the panel is not a carrier close
		s = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, s.name)
		r = self.como(sm, api_cierre.cerrar_viaje, s.name, "No", slug=SLUG)
		doc = frappe.get_doc("Viaje", s.name)
		self.assertEqual((r["status"], r["cerrado_por"], r["cerrado_por_transportista_en"], doc.cerrado_por, doc.cerrado_por_transportista_en),
		                 ("Cerrado", sm, None, sm, None))
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Viaje", "reference_name": s.name, "comment_type": "Info", "content": ["like", "%no cuenta como cierre del transportista%"]}))
		# a Desk close records the closer and no carrier stamp; reopening clears the three
		d = self.entregar(self.viaje_t1())
		doc = frappe.get_doc("Viaje", d.name)
		doc.status = "Cerrado"
		doc.save()
		doc = frappe.get_doc("Viaje", d.name)
		self.assertEqual((doc.cerrado_por, doc.cerrado_por_transportista_en, bool(doc.fecha_cierre)), ("Administrator", None, True))
		doc.status = "Entregado"
		doc.save()
		doc = frappe.get_doc("Viaje", d.name)
		self.assertEqual((doc.cerrado_por, doc.cerrado_por_transportista_en, doc.fecha_cierre), (None, None, None))


	def test_n1_cerrado_por_solo_en_la_transicion(self):
		"""N1: cerrado_por is written on the closing transition only; a later save of a closed trip never fills it."""
		sm = self.usuario_sistema("zz.datos.sm5@test.enfa", ["System Manager"])
		v = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No")
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "cerrado_por"), USUARIO_T1)
		# a trip closed before the field existed: empty; a staff correction and a Desk save must leave it empty
		frappe.db.set_value("Viaje", v.name, {"cerrado_por": None, "cerrado_por_transportista_en": None})
		self.como(sm, api_gastos.guardar_gastos_viaje, v.name, json.dumps([{"concepto": "Casetas", "importe": 10}]), slug=SLUG)
		self.assertFalse(frappe.db.get_value("Viaje", v.name, "cerrado_por"))
		doc = frappe.get_doc("Viaje", v.name)
		doc.comentario = "nota del Desk"
		doc.save()
		self.assertEqual(frappe.db.get_value("Viaje", v.name, ["status", "cerrado_por", "cerrado_por_transportista_en"]), ("Cerrado", None, None))
		# a later save keeps the original closer; a new close still records its closer
		otro = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, otro.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, otro.name, "No")
		self.como(sm, api_gastos.guardar_gastos_viaje, otro.name, json.dumps([{"concepto": "Casetas", "importe": 10}]), slug=SLUG)
		self.assertEqual(frappe.db.get_value("Viaje", otro.name, "cerrado_por"), USUARIO_T1)
		d = self.entregar(self.viaje_t1())
		doc = frappe.get_doc("Viaje", d.name)
		doc.status = "Cerrado"
		doc.save()
		self.assertEqual(frappe.db.get_value("Viaje", d.name, "cerrado_por"), "Administrator")

	def test_n3_cierre_entrada_malformada_400_y_nombres_largos_por_bytes(self):
		viaje = self.entregar(self.viaje_t1())
		# non-text parameters never reach the File layer or the tree
		self.assertIn("debe ser texto", str(self.assert400(self.subir, USUARIO_T1, viaje.name, tipo=5)))
		self.assertIn("debe ser texto", str(self.assert400(self.subir, USUARIO_T1, viaje.name, nota=5)))
		self.assertIn("debe ser texto", str(self.assert400(self.subir, USUARIO_T1, viaje.name, nombre=12345)))
		self.assert400(self.como, USUARIO_T1, api_cierre.subir_documento_viaje, viaje.name, "Evidencia", "e.pdf", 12345)
		self.assertEqual(frappe.get_doc("Viaje", viaje.name).documentos, [])
		# long accented and emoji names: cut by bytes (200) and characters (140), stored, downloadable, no 500 from the disk
		for largo in ("ñ" * 140 + ".pdf", "🚚" * 100 + ".PDF", "é" * 300 + ".pdf"):
			r = self.subir(USUARIO_T1, viaje.name, nombre=largo)
			nombre = r["documento"]["nombre_archivo"]
			self.assertTrue(len(nombre) <= 140 and len(nombre.encode("utf-8")) <= 200 and nombre.endswith(".pdf"), nombre)
			self.assertEqual(self.descargar(USUARIO_T1, viaje.name, r["documento"]["name"]), (nombre, PDF))
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).documentos), 3)
		# the closing tree refuses non-text values too, and the trip stays Entregado
		self.assertIn("debe ser texto", str(self.assert400(self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, 1)))
		self.assert400(self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "Sí", 2)
		self.assert400(self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No", None, None, None, ["x"])
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Entregado")

	def test_regla4_ext_cambio_de_conductor_bloqueado_en_cerrado_y_cancelado(self):
		from enfa_marketplace.api import conductores as api_conductores

		conductor = frappe.get_doc(
			{"doctype": "Driver", "naming_series": "HR-DRI-.YYYY.-", "full_name": "Zz Conductor Datos", "status": "Active",
			 "transporter": self.t1, "cell_number": "+5215511223344", "license_number": "LIC-ZZ-DATOS",
			 "issuing_date": add_days(today(), -400), "expiry_date": add_days(today(), 365), "custom_rfc": "ZZCD900101AB1",
			 "custom_apto_medico_vence": add_days(today(), 200)}
		).insert(ignore_permissions=True)

		def asignar(viaje, quien):
			return self.como(USUARIO_T1, api_conductores.asignar_conductor, slug=SLUG, viaje=viaje, conductor=quien)

		def bloqueado(viaje, quien):
			# the drivers API raises its own DatosInvalidos (api/conductores.py), also an HTTP 400
			with self.assertRaises(api_conductores.DatosInvalidos) as cm:
				asignar(viaje, quien)
			self.assertEqual(cm.exception.http_status_code, 400)
			return str(cm.exception)

		# an open awarded trip: allowed
		v = self.viaje_t1()
		r = asignar(v.name, conductor.name)
		self.assertEqual((r["ok"], r["conductor"]), (True, conductor.name))
		# a closed trip: blocked, the driver stays (Ruling 4 extension)
		v = self.entregar(v)
		self.subir(USUARIO_T1, v.name)
		self.como(USUARIO_T1, api_cierre.cerrar_viaje, v.name, "No")
		self.assertIn("cerrado", bloqueado(v.name, ""))
		self.assertEqual(frappe.db.get_value("Viaje", v.name, "conductor"), conductor.name)
		# a cancelled trip: blocked as before
		c = self.viaje_t1()
		frappe.db.set_value("Viaje", c.name, "status", "Cancelado")
		self.assertIn("cancelado", bloqueado(c.name, conductor.name))
		self.assertFalse(frappe.db.get_value("Viaje", c.name, "conductor"))


# ---------------------------------------------------------------- E. carry-overs of Comet's PR #20 review
class TestCarryOvers(BaseDatos):
	def test_sin_main_anidado_sin_barra_ni_pie_con_salida_y_enlaces(self):
		html = self.html(USUARIO_T1, self.admin)
		self.assertEqual(html.count("<main"), 1)  # only Frappe's own <main class="container">
		self.assertIn('class="ws-main"', html)
		self.assertNotIn("<main class=\"ws-main\"", html)
		self.assertNotIn('class="navbar', html)
		self.assertNotIn("Powered by", html)
		self.assertNotIn("web-footer", html)
		self.assertIn('href="/logout"', html)
		self.assertIn("Cerrar sesión", html)
		# links to the workspace: /operacion header and the pruned stock sidebar
		self.assertIn(f'href="/transportista/{SLUG}/admin"', self.html(USUARIO_T1, f"/transportista/{SLUG}/operacion"))
		html = self.html(USUARIO_T1, "/viajes-abiertos")
		self.assertIn(f'href="/transportista/{SLUG}/admin"', html)
		self.assertIn("Mi panel", html)
		for ruta in RUTAS_STOCK_SUPPLIER:
			self.assertNotIn(f'href="{ruta}"', html, ruta)
		# stock pages keep their bar and footer
		self.assertIn('class="navbar', html)
		self.assertIn("web-footer", html)
		# a customer sees no workspace link and keeps the stock page as it is
		cliente = self.usuario_web("zz.datos.cliente@test.enfa", ["Customer"])
		frappe.get_doc({"doctype": "Portal User", "parenttype": "Customer", "parent": self.cliente, "parentfield": "portal_users", "user": cliente}).insert(ignore_permissions=True)
		html = self.html(cliente, "/mis-viajes")
		self.assertNotIn("Mi panel", html)
		self.assertNotIn("/admin\"", html)
		self.assertIn('class="navbar', html)

	def test_filas_stock_para_staff_en_las_siete_superficies(self):
		for ruta in SUPERFICIES:
			html = self.html("Administrator", ruta)
			for s in RUTAS_STOCK_SUPPLIER:
				self.assertIn(f'href="{s}"', html, (ruta, s))
			self.assertNotIn("Mi panel", html, ruta)

	def test_system_manager_real_y_rol_suelto(self):
		sm = self.usuario_sistema("zz.datos.sm2@test.enfa", ["System Manager"])
		self.assertEqual(self.pagina(sm, self.admin).status_code, 200)
		self.assertIn("Vista de staff", self.html(sm, self.admin))
		self.assertEqual(self.pagina(sm, self.admin_t2).status_code, 200)
		self.assertEqual(self.pagina(sm, "/transportista/zz-nadie/admin").status_code, 404)
		suelto = self.usuario_web("zz.datos.suelto2@test.enfa", ["Supplier"])
		self.assertEqual(self.pagina(suelto, self.admin).status_code, 403)
		html = self.html(suelto, "/viajes-abiertos")
		self.assertNotIn("Mi panel", html)  # no Portal User row: no carrier, nothing pruned for it either
