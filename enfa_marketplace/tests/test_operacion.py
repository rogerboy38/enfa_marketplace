# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier operation onboarding /transportista/<slug>/operacion and the carrier-page prefill / folio on Solicitar
Viaje (instructions-26121703). Every test rolls back its records."""

import base64
import io
import json
from unittest.mock import patch

import frappe
from frappe.utils import add_days, cint, flt, today

from enfa_marketplace.api import portal, public
from enfa_marketplace.tests.test_public_api import SLUG, BasePublico

USUARIO_T1 = "zz.op.t1@test.enfa"
USUARIO_T2 = "zz.op.t2@test.enfa"
PLACAS = "ZZ-OP-001"


def csv_b64(texto):
	return base64.b64encode(texto.encode("utf-8-sig")).decode()


class BaseOperacion(BasePublico):
	def setUp(self):
		super().setUp()
		self.usuario_portal(USUARIO_T1, self.t1)
		self.usuario_portal(USUARIO_T2, self.t2)

	def usuario_portal(self, email, supplier):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Op", "send_welcome_email": 0,
				 "user_type": "Website User", "roles": [{"role": "Supplier"}]}
			).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", supplier)
		if not any(p.user == email for p in sup.portal_users):
			sup.append("portal_users", {"user": email})
			sup.save()

	def como(self, usuario, metodo, **kw):
		frappe.set_user(usuario)
		try:
			return getattr(portal, metodo)(**kw)
		finally:
			frappe.set_user("Administrator")

	def csv_rutas(self, *filas):
		return portal.csv_texto("rutas", filas)

	def fila(self, **kw):
		d = dict(zip(portal.COLUMNAS["rutas"], ["Querétaro, Qro.", "Monterrey, N.L.", self.unidad, "10", "3", "14500",
		                                         "L,M,X,J,V", "2026-12-18", "2026-12-31", PLACAS, "International",
		                                         "4300 Tortón", "Caja seca"]))
		d.update(kw)
		return [d[c] for c in portal.COLUMNAS["rutas"]]


class TestPlantillas(BaseOperacion):
	def test_descarga_csv_con_bom(self):
		self.assertNotIn(portal.download_plantilla_rutas_transportista, frappe.guest_methods)
		self.assertRaises(frappe.PermissionError, self.como, "Guest", "download_plantilla_transportista", tipo="rutas")
		for tipo in ("rutas", "horario", "cobertura"):
			self.como(USUARIO_T1, "download_plantilla_transportista", tipo=tipo)
			r = frappe.local.response
			self.assertEqual(r.filename, portal.ARCHIVOS[tipo])
			self.assertTrue(r.filecontent.startswith(b"\xef\xbb\xbf"))
			texto = r.filecontent.decode("utf-8-sig")
			self.assertTrue(texto.startswith(",".join(portal.COLUMNAS[tipo])))
		self.assertIn('"Querétaro, Qro."', portal.csv_texto("rutas", portal.EJEMPLOS["rutas"]))  # commas quoted

	def test_plantilla_de_ejemplo_es_valida(self):
		"""The downloaded example uploads cleanly (with a plate that is free and a unit type that exists on this site)."""
		filas = [f[:2] + [self.unidad] + f[3:9] + ["ZZ-OP-EJEMPLO"] + f[10:] for f in portal.EJEMPLOS["rutas"]]
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="r.csv",
		              contenido_base64=csv_b64(portal.csv_texto("rutas", filas)))
		self.assertEqual((r["ok"], r["tipo"], r["valid_rows"], r["errors"]), (True, "rutas", 2, []))


class TestSubirYGuardar(BaseOperacion):
	def test_csv_valido_crea_vehiculo_y_rutas(self):
		texto = self.csv_rutas(self.fila(), self.fila(destino="CDMX", tarifa_base="9000"),
		                       self.fila(origen="", destino="", placas="ZZ-OP-002", modelo="Rabón"))
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="rutas.csv",
		              contenido_base64=csv_b64(texto))
		self.assertEqual((r["valid_rows"], r["errors"]), (3, []))
		self.assertEqual(len(r["preview"]), 3)
		self.assertFalse(frappe.db.exists("Vehicle", PLACAS))  # upload writes nothing

		g = self.como(USUARIO_T1, "guardar_operacion_transportista", slug=SLUG, rutas=json.dumps(r["rows"]))
		self.assertTrue(g["ok"], g)
		self.assertEqual((g["vehiculos"], g["rutas"]), (2, 2))
		v = frappe.get_doc("Vehicle", PLACAS)
		self.assertEqual((v.custom_transportista, v.custom_tipo_de_unidad, flt(v.custom_capacidad_ton), v.custom_ejes),
		                 (self.t1, self.unidad, 10, 3))
		rutas = frappe.get_all("Ruta Transportista", filters={"supplier": self.t1},
		                       fields=["destino", "vehiculo", "dias_disponibles", "tarifa_base"], order_by="destino")
		self.assertEqual([(x.destino, x.vehiculo, x.dias_disponibles, flt(x.tarifa_base)) for x in rutas],
		                 [("CDMX", PLACAS, "L,M,X,J,V", 9000), ("Monterrey, N.L.", PLACAS, "L,M,X,J,V", 14500)])
		self.assertEqual(cint(frappe.db.get_value("Supplier", self.t1, "custom_operacion_cargada")), 1)

		# saving again replaces the routes, keeps the vehicles
		self.como(USUARIO_T1, "guardar_operacion_transportista", slug=SLUG, rutas=json.dumps(r["rows"][:1]))
		self.assertEqual(frappe.db.count("Ruta Transportista", {"supplier": self.t1}), 1)
		self.assertTrue(frappe.db.exists("Vehicle", "ZZ-OP-002"))

	def test_filas_invalidas_no_guardan_nada(self):
		texto = self.csv_rutas(
			self.fila(),
			self.fila(tipo_de_unidad="No Existe"),
			self.fila(ejes="2.5", dias_disponibles="L,Q"),
			self.fila(disponible_desde="2026-12-31", disponible_hasta="2026-12-01"),
			self.fila(destino=""),
			self.fila(origen="", destino="", placas=""),
		)
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="rutas.csv",
		              contenido_base64=csv_b64(texto))
		self.assertEqual((r["ok"], r["valid_rows"]), (False, 1))
		self.assertEqual(sorted({e["row"] for e in r["errors"]}), [3, 4, 5, 6, 7])
		campos = {(e["row"], e["field"]) for e in r["errors"]}
		self.assertTrue({(3, "tipo_de_unidad"), (4, "ejes"), (4, "dias_disponibles"), (5, "disponible_hasta"),
		                 (6, "destino"), (7, "placas")} <= campos, campos)

		filas = [dict(zip(portal.COLUMNAS["rutas"], f)) for f in (self.fila(), self.fila(ejes="dos"))]
		g = self.como(USUARIO_T1, "guardar_operacion_transportista", slug=SLUG, rutas=json.dumps(filas),
		              horario=json.dumps([{"dia": "Lunes", "apertura": "08:00", "cierre": "18:00"}]))
		self.assertFalse(g["ok"])
		self.assertEqual([e["row"] for e in g["errors"]["rutas"]], [2])
		self.assertFalse(frappe.db.exists("Vehicle", PLACAS))
		self.assertFalse(frappe.db.count("Ruta Transportista", {"supplier": self.t1}))
		self.assertFalse(frappe.get_doc("Supplier", self.t1).custom_horario)
		self.assertFalse(cint(frappe.db.get_value("Supplier", self.t1, "custom_operacion_cargada")))

	def test_placas_de_otro_transportista(self):
		frappe.get_doc(
			{"doctype": "Vehicle", "license_plate": PLACAS, "make": "K", "model": "T", "last_odometer": 0,
			 "fuel_type": "Diesel", "uom": "Nos", "custom_transportista": self.t2}
		).insert()
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="r.csv",
		              contenido_base64=csv_b64(self.csv_rutas(self.fila())))
		self.assertIn("otro transportista", r["errors"][0]["message"])
		g = self.como(USUARIO_T1, "guardar_operacion_transportista", slug=SLUG,
		              rutas=json.dumps([dict(zip(portal.COLUMNAS["rutas"], self.fila()))]))
		self.assertFalse(g["ok"])
		self.assertEqual(frappe.db.get_value("Vehicle", PLACAS, "custom_transportista"), self.t2)

	def test_excel_y_columnas_flexibles(self):
		from openpyxl import Workbook

		wb = Workbook()
		ws = wb.active
		ws.append(["Origen", " Destino ", "Tipo de Unidad", "Placas", "Disponible Desde", "Extra"])
		ws.append(["Querétaro, Qro.", "León, Gto.", self.unidad, "zz-op-001", frappe.utils.getdate("2026-12-20")])
		buf = io.BytesIO()
		wb.save(buf)
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="op.xlsx",
		              contenido_base64=base64.b64encode(buf.getvalue()).decode())
		self.assertEqual((r["tipo"], r["valid_rows"], r["errors"]), ("rutas", 1, []))
		self.assertEqual((r["rows"][0]["placas"], r["rows"][0]["disponible_desde"]), (PLACAS, "2026-12-20"))
		self.assertTrue(any("Extra" in w["message"] for w in r["warnings"]))

	def test_horario_y_cobertura(self):
		horario = portal.csv_texto("horario", [["Lunes", "08:00", "18:00", "false"], ["miercoles", "09:00", "08:00", ""],
		                                       ["Domingo", "", "", "true"], ["Lunes", "08:00", "18:00", "no"]])
		r = self.como(USUARIO_T1, "upload_operacion_transportista", slug=SLUG, nombre_archivo="h.csv",
		              contenido_base64=csv_b64(horario))
		self.assertEqual(r["tipo"], "horario")
		self.assertEqual([e["row"] for e in r["errors"]], [3, 5])  # apertura after cierre, Lunes twice

		g = self.como(
			USUARIO_T1, "guardar_operacion_transportista", slug=SLUG,
			horario=json.dumps([{"dia": "Domingo", "cerrado": 1}, {"dia": "Lunes", "apertura": "08:00", "cierre": "18:00"}]),
			cobertura=json.dumps([{"estado": "Querétaro", "ciudad": "Querétaro"}, {"estado": "", "ciudad": "León"}]),
		)
		self.assertTrue(g["ok"], g)
		sup = frappe.get_doc("Supplier", self.t1)
		self.assertEqual([(h.dia, h.cerrado) for h in sup.custom_horario], [("Lunes", 0), ("Domingo", 1)])
		self.assertEqual([c.ciudad for c in sup.custom_cobertura], ["Querétaro", "León"])
		self.assertEqual(sup.custom_plantilla_version, portal.PLANTILLA_VERSION)

		op = self.como(USUARIO_T1, "get_operacion_transportista", slug=SLUG)
		self.assertEqual(op["horario"][0], {"dia": "Lunes", "apertura": "08:00", "cierre": "18:00", "cerrado": 0})
		self.assertEqual(op["operacion_cargada"], 1)


class TestPermisos(BaseOperacion):
	def test_invitado_y_otro_transportista(self):
		self.assertRaises(frappe.PermissionError, self.como, "Guest", "get_operacion_transportista", slug=SLUG)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, "get_operacion_transportista", slug=SLUG)
		self.assertRaises(frappe.PermissionError, self.como, USUARIO_T2, "guardar_operacion_transportista", slug=SLUG,
		                  cobertura=json.dumps([{"estado": "X"}]))
		self.assertFalse(frappe.get_doc("Supplier", self.t1).custom_cobertura)
		self.assertNotIn(portal.guardar_operacion_transportista, frappe.guest_methods)
		self.assertNotIn(portal.upload_operacion_transportista, frappe.guest_methods)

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

	def test_pagina_operacion(self):
		ruta = f"/transportista/{SLUG}/operacion"
		r = self.pagina("Guest", ruta)
		self.assertEqual(r.status_code, 302)
		self.assertIn("/login?redirect-to=", r.headers["Location"])
		r = self.pagina(USUARIO_T1, ruta)
		self.assertEqual(r.status_code, 200)
		html = r.get_data(as_text=True)
		self.assertIn("download_plantilla_rutas_transportista", html)
		self.assertIn("Prueba con datos demo", html)
		self.assertEqual(self.pagina(USUARIO_T2, ruta).status_code, 403)

	def test_landing_enlaza_operacion_solo_al_dueno(self):
		self.publicar_pagina()  # Landing P2: the public page needs a published snapshot
		enlace = f'href="/transportista/{SLUG}/operacion#mi-pagina"'  # Landing P4: the footer link opens the editor section
		self.assertIn(enlace, self.pagina(USUARIO_T1, f"/transportista/{SLUG}").get_data(as_text=True))
		self.assertNotIn(enlace, self.pagina(USUARIO_T2, f"/transportista/{SLUG}").get_data(as_text=True))
		self.assertNotIn(enlace, self.pagina("Guest", f"/transportista/{SLUG}").get_data(as_text=True))


class TestWidget(BaseOperacion):
	def estimado(self):
		return frappe._dict(distancia_km=300, duracion_horas=5, casetas=0, casetas_api=0, incluye_casetas=False,
		                    fuente="OpenStreetMap (sin casetas)", costo_total=8000, precio_estimado=10000, moneda="MXN")

	def test_opciones_sin_precios(self):
		frappe.get_doc({"doctype": "Ruta Transportista", "supplier": self.t1, "origen": "Querétaro", "destino": "León",
		                "tipo_de_unidad": self.unidad, "tarifa_base": 12345}).insert()
		frappe.set_user("Guest")
		try:
			o = public.opciones_transportista(SLUG)
		finally:
			frappe.set_user("Administrator")
		self.assertIn(self.unidad, o["tipos_de_unidad"])
		self.assertEqual([(r.origen, r.destino) for r in o["rutas"]], [("Querétaro", "León")])
		self.assertNotIn("12345", frappe.as_json(o))
		self.assertEqual(public.opciones_transportista("no-existe-zz"), {"transportista": None, "tipos_de_unidad": [], "rutas": []})

	def solicitar(self, slug):
		unidad = self.unidad_con_costos()
		with patch("enfa_marketplace.estimacion.calcular_estimado", return_value=self.estimado()), patch(
			"enfa_marketplace.enfa_marketplace.doctype.viaje.viaje.require_party", return_value=self.cliente
		):
			frappe.flags.in_web_form = True
			try:
				return frappe.get_doc(
					{"doctype": "Viaje", "fecha": add_days(today(), 3), "origen": "Querétaro, Qro.", "destino": "León, Gto.",
					 "tipo_de_unidad": unidad, "carga": "Cajas", "transportista_slug": slug}
				).insert(ignore_permissions=True)
			finally:
				frappe.flags.in_web_form = False

	def test_solicitud_desde_pagina_escribe_folio(self):
		viaje = self.solicitar(SLUG.upper())
		viaje.reload()
		self.assertEqual(viaje.transportista_slug, SLUG)
		cf = frappe.get_doc("Cotizacion Flete", viaje.cotizacion_flete)
		self.assertRegex(cf.custom_folio_publico, r"^KOR-[A-Z2-9]{6}$")
		self.assertEqual((cf.custom_origen_publico, cf.custom_transportista_slug, cf.viaje, cf.estado, cf.docstatus),
		                 ("Widget", SLUG, viaje.name, "Enviada", 1))  # open for bids; Aceptada when the customer accepts one
		self.assertEqual(frappe.db.count("Viaje", {"cotizacion_flete": cf.name}), 1)  # no second trip
		r = public.buscar_folio_publico(cf.custom_folio_publico)
		self.assertEqual(r["cotizacion"]["name"], cf.name)

	def test_slug_desconocido_se_descarta(self):
		viaje = self.solicitar("no-existe-zz")
		self.assertFalse(viaje.transportista_slug)
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "cotizacion_flete"))

	def test_landing_usa_capacidad_del_vehiculo(self):
		frappe.get_doc(
			{"doctype": "Vehicle", "license_plate": PLACAS, "make": "K", "model": "T", "last_odometer": 0, "fuel_type": "Diesel",
			 "uom": "Nos", "custom_transportista": self.t1, "custom_tipo_de_unidad": self.unidad, "custom_capacidad_ton": 12.5,
			 "custom_ejes": 4}
		).insert()
		v = [x for x in public.transportista_publico(SLUG)["vehiculos"] if x["capacidad_ton"] == 12.5]
		self.assertEqual(v[0]["ejes"], 4)
