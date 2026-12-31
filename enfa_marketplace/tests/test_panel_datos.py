# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier admin workspace, Phase 2B-1 (instructions-26123009): schema, multi-carrier L3 rule, two-level costs and
profitability, closing-flow model and endpoints, carry-overs of Comet's PR #20 review. Every test rolls back."""

import base64
import json

import frappe
from frappe.utils import add_days, flt, getdate, today

from enfa_marketplace import gastos as modelo
from enfa_marketplace import panel_transportista as panel
from enfa_marketplace import portal
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import gastos as api_gastos
from enfa_marketplace.api import portal as api_portal
from enfa_marketplace.api import transportista as api_transportista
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


# ---------------------------------------------------------------- A. schema
class TestEsquema(BaseDatos):
	def test_campos_nuevos_de_viaje(self):
		meta = frappe.get_meta("Viaje")
		for campo, tipo in (("caja", "Data"), ("fecha_carga_hora", "Datetime"), ("fecha_descarga_hora", "Datetime"),
		                    ("gastos", "Table"), ("documentos", "Table"), ("hubo_incidencias", "Select"),
		                    ("incidencia_tipo", "Select"), ("incidencia_rechazo_tipo", "Select"),
		                    ("incidencia_detalle", "Small Text"), ("cerrado_por_transportista_en", "Datetime")):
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
		for campo in ("caja", "fecha_carga_hora", "fecha_descarga_hora", "hubo_incidencias", "incidencia_tipo", "cerrado_por_transportista_en"):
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
		                   ("Documento Viaje", ["tipo", "archivo", "nombre_archivo", "nota", "subido_por", "subido_en"])):
			m = frappe.get_meta(dt)
			self.assertTrue(m.istable, dt)
			self.assertEqual([f.fieldname for f in m.fields], campos, dt)
		self.assertEqual(frappe.get_meta("Gasto Fijo Transportista").get_field("concepto").options.split("\n"), list(modelo.CONCEPTOS_FIJOS))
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
		self.assertEqual([(f.concepto, flt(f.importe_mensual)) for f in guardadas], [("Seguro", 12000.0), ("Salario", 18000.0), ("Permisos", 0.0)])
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
		self.assertEqual((r["ingreso"], r["ingreso_detalle"]["base"]), (flt(20000 - comision, 2), "tarifa − comision_monto"))
		self.assertEqual((r["variable"], r["fijos_mensuales"], r["base_prorrateo"], r["fijo_prorrateado"]), (1200.0, 30000.0, "km", 2000.0))
		self.assertEqual(r["rentabilidad"], flt(20000 - comision - 1200 - 2000, 2))
		# by days once delivered: fecha → fecha_entrega inclusive
		fecha = getdate(viaje.fecha)
		frappe.db.set_value("Viaje", viaje.name, {"fecha_entrega": add_days(fecha, 2), "precio_cliente": 999999, "costo_cotizado": 123456, "precio_cotizado": 654321})
		r = modelo.rentabilidad(viaje.name)
		self.assertEqual((r["dias"], r["base_prorrateo"], r["fijo_prorrateado"]), (3, "dias", 3000.0))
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
		self.assertEqual(modelo.ingreso_transportista(frappe._dict(cotizacion_aceptada="x", tarifa=5000, tier="Reseller", comision_monto=700)), (5000.0, {"base": "tarifa", "tarifa": 5000.0}))
		self.assertEqual(modelo.ingreso_transportista(frappe._dict(cotizacion_aceptada=None, tarifa=None)), (None, {"base": None}))
		self.assertEqual(modelo.prorrateo_fijos(frappe._dict(fecha=None, fecha_entrega=None, distancia_km=0), 3000), (None, None, None))


# ---------------------------------------------------------------- D. closing flow and documents
class TestCierre(BaseDatos):
	def test_subir_y_descargar_documentos(self):
		viaje = self.viaje_t1()
		r = self.subir(USUARIO_T1, viaje.name, nota="foto de entrega")
		self.assertTrue(r["ok"])
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual([(d.tipo, d.nombre_archivo, d.subido_por) for d in doc.documentos], [("Evidencia", "evidencia.pdf", USUARIO_T1)])
		archivo = frappe.get_doc("File", {"file_url": doc.documentos[0].archivo})
		self.assertEqual((archivo.is_private, archivo.attached_to_doctype, archivo.attached_to_name), (1, "Viaje", viaje.name))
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
		self.assertEqual(doc.estado_operativo, "Entregado")
		# closed is final here
		self.assertRaises(frappe.ValidationError, self.como, USUARIO_T1, api_cierre.cerrar_viaje, viaje.name, "No")
		# "No" clears the tree
		otro = self.entregar(self.viaje_t1())
		self.subir(USUARIO_T1, otro.name)
		r = self.como(USUARIO_T1, api_cierre.cerrar_viaje, otro.name, "No", "Rechazo", "Daño", "ignorado")
		self.assertEqual((r["status"], r["incidencia_tipo"], r["incidencia_detalle"]), ("Cerrado", None, None))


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
