# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""P7 drivers (landing spec 16.5, instructions-26122617): a carrier manages only its own drivers from the portal;
assignment rules (own, Active, dated and current licence and medical fitness; 30-day warnings); old trips keep saving
without a driver; ENFA Settings.exigir_conductor on the portal and the WhatsApp channel; Carta Porte follows the
trip's driver; nothing about a driver on the public pages, the public API or the customer's trip page."""

import json

import frappe
from frappe.utils import add_days, add_to_date, add_years, get_datetime, today

from enfa_marketplace import conductores, portal
from enfa_marketplace.api import conductores as api
from enfa_marketplace.api.public import get_transportista_publico
from enfa_marketplace.api.transportista import actualizar_estado_operativo
from enfa_marketplace.tests.test_landing import BaseLanding
from enfa_marketplace.tests.test_public_api import SLUG
from enfa_marketplace.tests.test_whatsapp_api import TEL_T1

USUARIO_T1 = "zz.cd.t1@test.enfa"
USUARIO_T2 = "zz.cd.t2@test.enfa"
USUARIO_CLIENTE = "zz.cd.cliente@test.enfa"
NOMBRE = "Zz Conductor Prueba Qwerty"
TELEFONO_CD = "+5215599887766"
RFC_CD = "ZZCP900101AB1"
LICENCIA = "LIC-ZZ-0099"
SERIE = "HR-DRI-.YYYY.-"


class TestConductores(BaseLanding):
	def setUp(self):
		super().setUp()
		self.usuario_portal(USUARIO_T1, self.t1)
		self.usuario_portal(USUARIO_T2, self.t2)
		frappe.db.set_single_value("ENFA Settings", "exigir_conductor", 0)
		frappe.db.set_single_value("ENFA Settings", "exigir_conductor_desde", None)

	# --- helpers ---------------------------------------------------------------------------------------------------

	def usuario_portal(self, email, supplier):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Cd", "send_welcome_email": 0,
				 "user_type": "Website User", "roles": [{"role": "Supplier"}]}
			).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", supplier)
		if not any(p.user == email for p in sup.portal_users):
			sup.append("portal_users", {"user": email})
			sup.save()

	def usuario_cliente(self, email):
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": "ZZ Cliente", "send_welcome_email": 0,
				 "user_type": "Website User", "roles": [{"role": "Customer"}]}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("Portal User", {"parenttype": "Customer", "parent": self.cliente, "user": email}):
			frappe.get_doc(
				{"doctype": "Portal User", "parenttype": "Customer", "parent": self.cliente, "parentfield": "portal_users",
				 "user": email}
			).insert(ignore_permissions=True)

	def api(self, usuario, metodo, **kw):
		frappe.set_user(usuario)
		try:
			return getattr(api, metodo)(**kw)
		finally:
			frappe.set_user("Administrator")

	def conductor(self, supplier=None, **kw):
		"""An Active driver of t1 with dates far enough (a year, 200 days) unless overridden; inserted as Administrator."""
		datos = {"doctype": "Driver", "naming_series": SERIE, "full_name": NOMBRE, "status": "Active",
		         "transporter": supplier or self.t1, "cell_number": TELEFONO_CD, "license_number": LICENCIA,
		         "issuing_date": add_days(today(), -400), "expiry_date": add_days(today(), 365), "custom_rfc": RFC_CD,
		         "custom_apto_medico_vence": add_days(today(), 200)}
		datos.update(kw)
		return frappe.get_doc(datos).insert(ignore_permissions=True)

	def mover_portal(self, usuario, viaje, estado):
		frappe.set_user(usuario)
		frappe.local.response.pop("http_status_code", None)
		try:
			r = actualizar_estado_operativo(viaje, estado, None)
			return frappe.local.response.get("http_status_code", 200), r
		finally:
			frappe.set_user("Administrator")
			frappe.local.response.pop("http_status_code", None)

	def mover_bot(self, viaje, estado):
		return self.llamar("actualizar_estado_operativo_carrier", TEL_T1, input={"viaje": viaje, "estado": estado})

	def exigir(self, activo):
		ajustes = frappe.get_single("ENFA Settings")
		ajustes.exigir_conductor = activo
		ajustes.save()
		frappe.clear_cache(doctype="ENFA Settings")

	def adjudicado_en(self, viaje, fecha):
		"""Move the trip's award row (the bitácora row that set Adjudicado) to a known time."""
		fila = frappe.db.get_value("Viaje Estado Log", {"parent": viaje, "estado_nuevo": "Adjudicado"}, "name")
		self.assertTrue(fila, viaje)
		frappe.db.set_value("Viaje Estado Log", fila, "fecha", fecha, update_modified=False)

	def asignar(self, viaje, conductor, usuario=USUARIO_T1):
		return self.api(usuario, "asignar_conductor", slug=SLUG, viaje=viaje, conductor=conductor)

	def boton_estado(self, usuario, viaje, status):
		"""The /viajes-abiertos buttons: portal.actualizar_estado_viaje as the carrier's portal user."""
		frappe.set_user(usuario)
		try:
			return portal.actualizar_estado_viaje(viaje, status)
		finally:
			frappe.set_user("Administrator")

	# --- tests ----------------------------------------------------------------------------------------------------------

	def test_lista_crea_y_edita_solo_los_propios(self):
		"""A carrier lists, creates and edits its own drivers; another carrier sees only its own and cannot edit
		them; a guest gets a PermissionError (403); categories and RFC are validated."""
		ajeno = self.conductor(self.t2, full_name="Zz Ajeno Dos")
		r = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({
			"full_name": f"  {NOMBRE}  ", "cell_number": "+52 1 55 9988-7766", "custom_rfc": RFC_CD.lower(), "license_number": LICENCIA,
			"issuing_date": str(add_days(today(), -400)), "expiry_date": str(add_days(today(), 365)),
			"custom_apto_medico_vence": str(add_days(today(), 200)),
			"categorias": [{"clase": "c"}, {"clase": "E", "emision": str(add_days(today(), -10))}],
		}))
		self.assertEqual(
			(r.transporter, r.full_name, r.status, r.custom_rfc, r.cell_number, r.bloqueado, r.alertas),
			(self.t1, NOMBRE, "Active", RFC_CD, TELEFONO_CD, False, []),
		)
		self.assertEqual(
			[(k["clase"], k["descripcion"]) for k in r.categorias],
			[("C", conductores.CATEGORIAS["C"][0]), ("E", conductores.CATEGORIAS["E"][0])],
		)
		self.assertEqual(r.categorias[1]["vence"], str(add_years(add_days(today(), -10), 2)))  # E: 2 years
		self.assertTrue(r.name.startswith("HR-DRI-"))
		lista = self.api(USUARIO_T1, "listar_conductores", slug=SLUG)
		self.assertEqual([c.name for c in lista["conductores"]], [r.name])
		self.assertEqual((lista["dias_aviso"], [k["clase"] for k in lista["categorias"]]), (30, ["B", "C", "E"]))
		# edit own: the name may change, the carrier never does
		r2 = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({
			"name": r.name, "full_name": NOMBRE + " Editado", "status": "Suspended",
			"expiry_date": r.expiry_date, "custom_apto_medico_vence": r.custom_apto_medico_vence,
		}))
		self.assertEqual((r2.name, r2.full_name, r2.status), (r.name, NOMBRE + " Editado", "Suspended"))
		self.assertEqual(frappe.db.get_value("Driver", r.name, "transporter"), self.t1)
		# the other carrier: its own list, no edit of t1's driver
		lista2 = self.api(USUARIO_T2, "listar_conductores")
		self.assertEqual([c.name for c in lista2["conductores"]], [ajeno.name])
		with self.assertRaises(frappe.PermissionError):
			self.api(USUARIO_T2, "guardar_conductor", datos=json.dumps({"name": r.name, "full_name": "Robado"}))
		self.assertEqual(frappe.db.get_value("Driver", r.name, "full_name"), NOMBRE + " Editado")
		# a guest: 403 on every endpoint
		for metodo, kw in (("listar_conductores", {}), ("guardar_conductor", {"datos": json.dumps({"full_name": "X"})}),
		                   ("asignar_conductor", {"viaje": "VIA-0", "conductor": ""})):
			with self.assertRaises(frappe.PermissionError):
				self.api("Guest", metodo, **kw)
		# validation: category, RFC, phone, dates
		for malo in ({"full_name": "X", "categorias": [{"clase": "A"}]}, {"full_name": "X", "custom_rfc": "NOPE"},
		             {"full_name": "X", "cell_number": "12"}, {"full_name": "X", "expiry_date": "no-es-fecha"}, {"full_name": ""}):
			with self.assertRaises(api.DatosInvalidos):
				self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps(malo))

	def test_no_asigna_conductor_ajeno_ni_inactivo(self):
		viaje, _, _ = self.viaje_aceptado()
		ajeno = self.conductor(self.t2, full_name="Zz Ajeno")
		suspendido = self.conductor(status="Suspended", full_name="Zz Suspendido")
		propio = self.conductor()
		for malo in (ajeno.name, suspendido.name, "HR-DRI-2026-99999"):
			with self.assertRaises((frappe.ValidationError, frappe.LinkValidationError)):
				self.asignar(viaje.name, malo)
			self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "conductor"))
		r = self.asignar(viaje.name, propio.name)
		self.assertEqual((r["ok"], r["conductor"], r["nombre"], r["avisos"]), (True, propio.name, NOMBRE, []))
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "conductor"), propio.name)
		# another carrier cannot touch this trip; the Desk path (a direct save) applies the same rules
		with self.assertRaises(frappe.PermissionError):
			self.asignar(viaje.name, ajeno.name, usuario=USUARIO_T2)
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.conductor = ajeno.name
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		# unassigning is always allowed
		r = self.asignar(viaje.name, "")
		self.assertEqual((r["conductor"], frappe.db.get_value("Viaje", viaje.name, "conductor")), (None, None))

	def test_vencimientos_bloquean_y_a_30_dias_avisan(self):
		viaje, _, _ = self.viaje_aceptado()
		hoy = today()
		casos = (
			({"expiry_date": add_days(hoy, -1)}, "venció"),
			({"custom_apto_medico_vence": add_days(hoy, -1)}, "venció"),
			({"custom_apto_medico_vence": None}, "sin fecha"),
			({"expiry_date": None}, "sin fecha"),
		)
		bloqueados = []
		for i, (cambios, texto) in enumerate(casos):
			c = self.conductor(full_name=f"Zz Bloqueado {i}", **cambios)
			bloqueados.append(c.name)
			with self.assertRaises(frappe.ValidationError) as e:
				self.asignar(viaje.name, c.name)
			self.assertIn(texto, str(e.exception))
			self.assertTrue(conductores.bloqueos(frappe.get_doc("Driver", c.name)))
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "conductor"))
		# within 30 days (today counts): assignable with a warning per date
		pronto = self.conductor(full_name="Zz Pronto", expiry_date=add_days(hoy, 10), custom_apto_medico_vence=add_days(hoy, 30))
		r = self.asignar(viaje.name, pronto.name)
		self.assertEqual(sorted(a["campo"] for a in r["avisos"]), ["custom_apto_medico_vence", "expiry_date"])
		self.assertTrue(all(a["nivel"] == "aviso" and "vence en" in a["mensaje"] for a in r["avisos"]))
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "conductor"), pronto.name)
		# 31 days ahead: no warning at all
		lejos = self.conductor(full_name="Zz Lejos", expiry_date=add_days(hoy, 31), custom_apto_medico_vence=add_days(hoy, 31))
		self.assertEqual(conductores.alertas(lejos), [])
		# the portal list marks the blocked drivers and keeps the dates as text
		lista = self.api(USUARIO_T1, "listar_conductores", slug=SLUG)
		estado = {c.name: c.bloqueado for c in lista["conductores"]}
		self.assertTrue(all(estado[n] for n in bloqueados))
		self.assertEqual((estado[pronto.name], estado[lejos.name]), (False, False))

	def test_viajes_previos_guardan_sin_conductor(self):
		viaje, _, _ = self.viaje_aceptado()
		self.assertFalse(viaje.conductor)
		viaje.carga = "Guardado sin conductor"
		viaje.save()
		self.exigir(1)
		viaje.reload()
		viaje.carga = "Y con la exigencia activa"
		viaje.save()
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "conductor"))
		# a driver whose dates expire after the assignment does not stop the trip from saving: only a new assignment
		# is checked
		c = self.conductor()
		viaje.reload()
		viaje.conductor = c.name
		viaje.save()
		frappe.db.set_value("Driver", c.name, "expiry_date", add_days(today(), -5))
		viaje.reload()
		viaje.carga = "Licencia vencida después"
		viaje.save()
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "conductor"), c.name)

	def test_exigir_conductor_apagado_avanza_por_portal_y_whatsapp(self):
		v1, _, _ = self.viaje_aceptado()
		v2, _, _ = self.viaje_aceptado()
		self.assertEqual(frappe.db.get_single_value("ENFA Settings", "exigir_conductor"), 0)
		status, r = self.mover_portal(USUARIO_T1, v1.name, "En camino a recolección")
		self.assertEqual((status, r["ok"], r["estado_operativo"]), (200, True, "En camino a recolección"))
		status, r = self.mover_bot(v2.name, "Cargado")
		self.assertEqual((status, r["ok"], r["estado"]), (200, True, "Cargado"))

	def test_exigir_conductor_bloquea_todo_avance_sin_conductor(self):
		antes, _, _ = self.viaje_aceptado()
		despues, _, _ = self.viaje_aceptado()
		salto, _, _ = self.viaje_aceptado()
		self.exigir(1)
		desde = frappe.db.get_single_value("ENFA Settings", "exigir_conductor_desde")
		self.assertTrue(desde)  # stamped by the controller on the switch-on
		desde = get_datetime(desde)
		self.adjudicado_en(antes.name, add_to_date(desde, days=-1))
		for v in (despues, salto):
			self.adjudicado_en(v.name, add_to_date(desde, minutes=1))
		# awarded before the switch-on: moves without a driver
		status, r = self.mover_portal(USUARIO_T1, antes.name, "En camino a recolección")
		self.assertEqual((status, r["ok"]), (200, True))
		# awarded after: the first step and a skipped step are refused on both channels, nothing moves
		status, r = self.mover_portal(USUARIO_T1, despues.name, "En camino a recolección")
		self.assertEqual((status, r), (200, {"error": "conductor_requerido", "viaje": despues.name, "estado_solicitado": "En camino a recolección"}))
		status, r = self.mover_bot(salto.name, "Entregado")
		self.assertEqual((status, r["error"], r["viaje"]), (200, "conductor_requerido", salto.name))
		for v in (despues, salto):
			self.assertEqual(frappe.db.get_value("Viaje", v.name, "estado_operativo"), "Adjudicado")
			self.assertEqual(len(frappe.get_doc("Viaje", v.name).bitacora_operativa), 1)
		# the same state is still a no-op; with a driver both channels move again, skipping steps too
		status, r = self.mover_portal(USUARIO_T1, despues.name, "Adjudicado")
		self.assertEqual((status, r["ok"]), (200, True))
		c = self.conductor()
		self.asignar(despues.name, c.name)
		self.asignar(salto.name, c.name)
		self.assertEqual(self.mover_portal(USUARIO_T1, despues.name, "En espera de carga")[1]["estado_operativo"], "En espera de carga")
		self.assertEqual(self.mover_bot(salto.name, "Entregado")[1]["estado"], "Entregado")
		# a trip already under way (awarded after the switch-on) needs the driver for every later step
		tarde, _, _ = self.viaje_aceptado()
		self.adjudicado_en(tarde.name, add_to_date(desde, minutes=1))
		self.asignar(tarde.name, c.name)
		self.assertEqual(self.mover_portal(USUARIO_T1, tarde.name, "Cargado")[1]["estado_operativo"], "Cargado")
		self.asignar(tarde.name, "")
		self.assertEqual(self.mover_bot(tarde.name, "En destino")[1]["error"], "conductor_requerido")
		# switching the setting off clears the stamp and lifts the rule
		self.exigir(0)
		self.assertFalse(frappe.get_doc("ENFA Settings").exigir_conductor_desde)
		self.assertIsNone(conductores.exigencia_desde())
		self.assertEqual(self.mover_bot(tarde.name, "En destino")[1]["estado"], "En destino")
		# switching it on again starts a new window: a trip awarded in between stays exempt, a later one does not
		self.exigir(1)
		nuevo_desde = get_datetime(frappe.get_doc("ENFA Settings").exigir_conductor_desde)
		self.assertGreater(nuevo_desde, desde)
		self.adjudicado_en(tarde.name, add_to_date(nuevo_desde, seconds=-30))
		self.assertEqual(self.mover_bot(tarde.name, "Descargando")[1]["estado"], "Descargando")
		self.adjudicado_en(tarde.name, add_to_date(nuevo_desde, seconds=30))
		self.assertEqual(self.mover_bot(tarde.name, "Entregado")[1]["error"], "conductor_requerido")

	def test_carta_porte_toma_y_exige_el_conductor_del_viaje(self):
		viaje, _, _ = self.viaje_aceptado()
		c = self.conductor()
		otro = self.conductor(full_name="Zz Otro Propio")
		self.asignar(viaje.name, c.name)
		carta = frappe.get_doc({"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": viaje.name}).insert()
		self.assertEqual(carta.conductor, c.name)
		carta.conductor = otro.name
		with self.assertRaises(frappe.ValidationError):
			carta.save()
		# a trip without a driver (older trips) accepts the carta's own driver
		sin, _, _ = self.viaje_aceptado()
		carta2 = frappe.get_doc(
			{"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": sin.name, "conductor": otro.name}
		).insert()
		self.assertEqual(carta2.conductor, otro.name)

	def test_pagina_operacion_muestra_conductores_y_el_selector_del_viaje(self):
		"""/operacion of the carrier: section 11 lists its drivers with their alerts and a form; section 8 offers the
		driver selector on an awarded trip (blocked drivers disabled); another carrier's drivers never appear."""
		viaje, _, _ = self.viaje_aceptado()
		c = self.conductor()
		bloqueado = self.conductor(full_name="Zz Bloqueado Lic", expiry_date=add_days(today(), -3))
		self.conductor(self.t2, full_name="Zz Ajeno Invisible")
		self.asignar(viaje.name, c.name)
		html = self.html(f"/transportista/{SLUG}/operacion", USUARIO_T1)
		self.assertIn("11. Conductores", html)
		self.assertIn(NOMBRE, html)
		self.assertIn("Zz Bloqueado Lic", html)
		self.assertIn("Licencia: venció el", html)
		self.assertNotIn("Zz Ajeno Invisible", html)
		self.assertIn('<form id="cd-form"', html)
		self.assertIn("hombre-camión", html)
		fila = html.split(f'data-viaje="{viaje.name}"', 1)[1].split("</tr>", 1)[0]
		self.assertIn("<select data-conductor>", fila)
		self.assertIn(f'<option value="{c.name}" selected>', fila)
		self.assertIn(f'<option value="{bloqueado.name}" disabled>Zz Bloqueado Lic (bloqueado)</option>', fila)
		self.assertIn("enfa_marketplace.api.conductores.asignar_conductor", html)
		# the other carrier's page shows its own (empty) list and no driver of t1
		html2 = self.html(f"/transportista/{frappe.db.get_value('Supplier', self.t2, 'custom_slug')}/operacion", USUARIO_T2) if frappe.db.get_value("Supplier", self.t2, "custom_slug") else None
		if html2:
			self.assertNotIn(NOMBRE, html2)

	def test_sin_datos_de_conductor_en_lo_publico_ni_para_el_cliente(self):
		viaje, _, _ = self.viaje_aceptado()
		c = self.conductor()
		self.asignar(viaje.name, c.name)
		self.publicar()
		privados = (NOMBRE, TELEFONO_CD, TELEFONO_CD[3:], RFC_CD, LICENCIA, c.name)
		paginas = {"landing": self.html(f"/transportista/{SLUG}/landing"), "inicio": self.html("/inicio")}
		frappe.set_user("Guest")
		try:
			paginas["api_publica"] = frappe.as_json(get_transportista_publico(slug=SLUG))
		finally:
			frappe.set_user("Administrator")
		self.usuario_cliente(USUARIO_CLIENTE)
		paginas["mis_viajes"] = self.html("/mis-viajes", USUARIO_CLIENTE)
		self.assertIn(viaje.name, paginas["mis_viajes"])  # the customer does see its trip
		for nombre, contenido in paginas.items():
			for privado in privados:
				self.assertNotIn(privado, contenido, (nombre, privado))
		# the driver's status never touches the carrier's badge (D6): still Sin verificar, no badge
		self.assertNotIn("lp-badge--ok", paginas["landing"])
		self.assertEqual(frappe.db.get_value("Supplier", self.t1, "custom_verificacion_estado"), "Sin verificar")

	# --- review round (instructions-26122623): F1–F5, the cheap notes inside them ---------------------------------------

	def test_f1_botones_de_viajes_abiertos_exigen_conductor(self):
		"""Review F1: the older En Transito / Entregado buttons (/viajes-abiertos → portal.actualizar_estado_viaje) apply the
		same driver rule as the operational seam: refused without the required driver on both portal paths, allowed with
		one; a trip awarded before the switch-on keeps moving."""
		viaje, _, _ = self.viaje_aceptado()
		self.assertEqual(viaje.status, "Asignado")
		self.exigir(1)
		desde = get_datetime(frappe.db.get_single_value("ENFA Settings", "exigir_conductor_desde"))
		self.adjudicado_en(viaje.name, add_to_date(desde, minutes=1))
		with self.assertRaises(conductores.ConductorRequerido) as e:
			self.boton_estado(USUARIO_T1, viaje.name, "En Transito")
		self.assertIn("Asigna un conductor", str(e.exception))
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, ["status", "estado_operativo"]), ("Asignado", "Adjudicado"))
		# the operational seam refuses too: both portal paths, one rule
		status, r = self.mover_portal(USUARIO_T1, viaje.name, "En camino a recolección")
		self.assertEqual((status, r["error"]), (200, "conductor_requerido"))
		# with a driver the first button moves the trip; without one again, the second button is refused as well
		c = self.conductor()
		self.asignar(viaje.name, c.name)
		self.assertEqual(self.boton_estado(USUARIO_T1, viaje.name, "En Transito"), "En Transito")
		self.asignar(viaje.name, "")
		with self.assertRaises(conductores.ConductorRequerido):
			self.boton_estado(USUARIO_T1, viaje.name, "Entregado")
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "En Transito")
		self.asignar(viaje.name, c.name)
		self.assertEqual(self.boton_estado(USUARIO_T1, viaje.name, "Entregado"), "Entregado")
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, ["status", "estado_operativo"]), ("Entregado", "Entregado"))
		# awarded before the switch-on: the buttons work without a driver
		antes, _, _ = self.viaje_aceptado()
		self.adjudicado_en(antes.name, add_to_date(desde, days=-1))
		self.assertEqual(self.boton_estado(USUARIO_T1, antes.name, "En Transito"), "En Transito")

	def test_f2_carta_porte_valida_su_conductor_y_sigue_al_del_viaje(self):
		"""Review F2: with no trip driver, the carta's own driver passes the assignment rules against the trip's carrier
		(another carrier's, Suspended, expired or undated are refused); when the trip's driver is assigned or changed later,
		the trip's cartas follow; clearing the trip's driver leaves them."""
		sin, _, _ = self.viaje_aceptado()
		hoy = today()
		malos = (
			self.conductor(self.t2, full_name="Zz Ajeno Cp"),
			self.conductor(status="Suspended", full_name="Zz Susp Cp"),
			self.conductor(full_name="Zz Vencido Cp", expiry_date=add_days(hoy, -1)),
			self.conductor(full_name="Zz Sin Apto Cp", custom_apto_medico_vence=None),
		)
		for malo in malos:
			with self.assertRaises(frappe.ValidationError):
				frappe.get_doc({"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": sin.name, "conductor": malo.name}).insert()
		self.assertEqual(frappe.db.count("Carta Porte", {"viaje": sin.name}), 0)
		propio = self.conductor(full_name="Zz Propio Cp")
		carta = frappe.get_doc({"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": sin.name, "conductor": propio.name}).insert()
		self.assertEqual(carta.conductor, propio.name)
		# the trip gets another driver later: the carta follows, and follows again on a change
		otro = self.conductor(full_name="Zz Otro Cp")
		self.asignar(sin.name, otro.name)
		self.assertEqual(frappe.db.get_value("Carta Porte", carta.name, "conductor"), otro.name)
		tercero = self.conductor(full_name="Zz Tercero Cp")
		self.asignar(sin.name, tercero.name)
		self.assertEqual(frappe.db.get_value("Carta Porte", carta.name, "conductor"), tercero.name)
		carta.reload()
		carta.conductor = otro.name
		with self.assertRaises(frappe.ValidationError):
			carta.save()
		# clearing the trip's driver leaves the carta's
		self.asignar(sin.name, "")
		self.assertEqual(frappe.db.get_value("Carta Porte", carta.name, "conductor"), tercero.name)

	def test_f3_mensaje_generico_sin_nombre_para_conductor_ajeno_o_inexistente(self):
		"""Review F3: assigning another carrier's driver id or a non-existent id answers one generic text without the
		driver's name (ids are sequential, so a name would let a carrier list other carriers' drivers); the Desk path too.
		Review note: a cancelled trip takes no driver through the endpoint."""
		viaje, _, _ = self.viaje_aceptado()
		ajeno = self.conductor(self.t2, full_name="Zz Nombre Secreto Ajeno")
		mensajes = []
		for malo in (ajeno.name, "HR-DRI-2026-99999"):
			with self.assertRaises(frappe.ValidationError) as e:
				self.asignar(viaje.name, malo)
			mensajes.append(str(e.exception))
		self.assertEqual(mensajes[0], mensajes[1])
		self.assertIn("Conductor no válido", mensajes[0])
		self.assertNotIn("Secreto", mensajes[0])
		self.assertNotIn(ajeno.name, mensajes[0])
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "conductor"))
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.conductor = ajeno.name
		with self.assertRaises(frappe.ValidationError) as e:
			doc.save()
		self.assertNotIn("Secreto", str(e.exception))
		# a cancelled trip: no driver through the endpoint
		propio = self.conductor()
		cancelado, _, _ = self.viaje_aceptado()
		frappe.db.set_value("Viaje", cancelado.name, "status", "Cancelado")
		with self.assertRaises(frappe.ValidationError) as e:
			self.asignar(cancelado.name, propio.name)
		self.assertIn("cancelado", str(e.exception))
		self.assertFalse(frappe.db.get_value("Viaje", cancelado.name, "conductor"))

	def test_f4_aviso_visible_sin_conductor_con_la_exigencia_apagada(self):
		"""Review F4: with exigir_conductor off, a trip without a driver shows "Sin conductor asignado" in its /operacion
		row and a move past Adjudicado comes back with an aviso on the portal; with a driver, or on a no-op, none. The
		WhatsApp answer keeps its contract shape (test_whatsapp_api). Review notes: the conductor_requerido message points at
		the selector of section 8; driver statuses read in Spanish, values unchanged."""
		v1, _, _ = self.viaje_aceptado()
		v2, _, _ = self.viaje_aceptado()
		con, _, _ = self.viaje_aceptado()
		c = self.conductor()
		self.conductor(status="Suspended", full_name="Zz Susp Etiqueta")
		self.asignar(con.name, c.name)
		self.assertEqual(frappe.db.get_single_value("ENFA Settings", "exigir_conductor"), 0)
		html = self.html(f"/transportista/{SLUG}/operacion", USUARIO_T1)
		fila = html.split(f'data-viaje="{v1.name}"', 1)[1].split("</tr>", 1)[0]
		self.assertIn('<span class="cd-aviso" data-aviso-conductor>Sin conductor asignado</span>', fila)
		fila_con = html.split(f'data-viaje="{con.name}"', 1)[1].split("</tr>", 1)[0]
		self.assertNotIn("Sin conductor asignado", fila_con)
		self.assertIn("selector «Conductor» de esta tabla, sección 8", html)
		self.assertNotIn("(sección 11)", html)
		self.assertIn("<td>Activo</td>", html)
		self.assertIn("<td>Suspendido</td>", html)
		self.assertNotIn("<td>Active</td>", html)
		self.assertIn('<option value="Suspended">Suspendido</option>', html)
		self.assertIn('<option value="Left">Baja</option>', html)
		self.assertIn("Zz Susp Etiqueta (Suspendido)", html)
		# the portal move answers with the aviso without a driver, none with one, none on a no-op
		status, r = self.mover_portal(USUARIO_T1, v1.name, "En camino a recolección")
		self.assertEqual((status, r["ok"], [a["codigo"] for a in r["avisos"]]), (200, True, ["sin_conductor"]))
		self.assertIn("sin conductor", r["avisos"][0]["mensaje"])
		status, r = self.mover_portal(USUARIO_T1, con.name, "Cargado")
		self.assertEqual((status, r["ok"], r["avisos"]), (200, True, []))
		status, r = self.mover_portal(USUARIO_T1, v1.name, "En camino a recolección")
		self.assertEqual((r["ok"], r["avisos"]), (True, []))
		# the WhatsApp wrapper moves and keeps its answer shape (the Kapso reply is out of scope)
		status, r = self.mover_bot(v2.name, "Cargado")
		self.assertEqual((status, r["ok"], r["estado"], "avisos" in r), (200, True, "Cargado", False))

	def test_f5_editar_conductor_conserva_fechas_de_categoria_y_la_vencida_bloquea(self):
		"""Review F5: an edit that sends a category class without its dates keeps the stored dates; sent dates replace them
		and an empty expiry is recomputed from the issuing date (B / C 4 years, E 2); the form carries date inputs per
		category. Review note: an expired category blocks the assignment although the licence's own date is valid."""
		hoy = today()
		r = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({
			"full_name": NOMBRE, "expiry_date": str(add_days(hoy, 365)), "custom_apto_medico_vence": str(add_days(hoy, 200)),
			"categorias": [{"clase": "B", "emision": str(add_days(hoy, -100))}, {"clase": "E", "emision": str(add_days(hoy, -30)), "vence": str(add_days(hoy, 500))}],
		}))
		esperado = {"B": (str(add_days(hoy, -100)), str(add_years(add_days(hoy, -100), 4))), "E": (str(add_days(hoy, -30)), str(add_days(hoy, 500)))}
		self.assertEqual({k["clase"]: (k["emision"], k["vence"]) for k in r.categorias}, esperado)
		# an edit is a full-form save (the licence and medical dates travel every time); the old form sent only the
		# category classes: their dates are not lost
		r2 = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({"name": r.name, "full_name": NOMBRE, "expiry_date": str(add_days(hoy, 365)), "custom_apto_medico_vence": str(add_days(hoy, 200)), "categorias": [{"clase": "B"}, {"clase": "E"}]}))
		self.assertEqual({k["clase"]: (k["emision"], k["vence"]) for k in r2.categorias}, esperado)
		# a new issuing date with an empty expiry is recomputed; a sent expiry wins; an absent key keeps the stored value
		r3 = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({"name": r.name, "full_name": NOMBRE, "expiry_date": str(add_days(hoy, 365)), "custom_apto_medico_vence": str(add_days(hoy, 200)), "categorias": [
			{"clase": "B", "emision": str(add_days(hoy, -10)), "vence": ""}, {"clase": "E", "vence": str(add_days(hoy, 20))}]}))
		self.assertEqual(
			{k["clase"]: (k["emision"], k["vence"]) for k in r3.categorias},
			{"B": (str(add_days(hoy, -10)), str(add_years(add_days(hoy, -10), 4))), "E": (str(add_days(hoy, -30)), str(add_days(hoy, 20)))},
		)
		self.assertEqual([(a["campo"], a["nivel"]) for a in r3.alertas], [("categoria_E", "aviso")])  # within 30 days: a warning
		viaje, _, _ = self.viaje_aceptado()
		rv = self.asignar(viaje.name, r.name)
		self.assertEqual([a["campo"] for a in rv["avisos"]], ["categoria_E"])
		self.asignar(viaje.name, "")
		# an expired category blocks although the licence itself is valid for a year
		r4 = self.api(USUARIO_T1, "guardar_conductor", slug=SLUG, datos=json.dumps({"name": r.name, "full_name": NOMBRE, "expiry_date": str(add_days(hoy, 365)), "custom_apto_medico_vence": str(add_days(hoy, 200)), "categorias": [{"clase": "B"}, {"clase": "E", "vence": str(add_days(hoy, -1))}]}))
		self.assertEqual((r4.bloqueado, [a["campo"] for a in r4.alertas if a["nivel"] == "bloquea"]), (True, ["categoria_E"]))
		with self.assertRaises(frappe.ValidationError) as e:
			self.asignar(viaje.name, r.name)
		self.assertIn("Categoría E: venció", str(e.exception))
		self.assertFalse(frappe.db.get_value("Viaje", viaje.name, "conductor"))
		# the form offers the dates per category
		html = self.html(f"/transportista/{SLUG}/operacion", USUARIO_T1)
		for clase in ("B", "C", "E"):
			self.assertIn(f'name="categoria_emision_{clase}"', html)
			self.assertIn(f'name="categoria_vence_{clase}"', html)
		self.assertIn("Una categoría vencida bloquea la asignación.", html)

	def test_n1_carta_guardada_sigue_guardando_si_su_conductor_vence_o_se_da_de_baja(self):
		"""Review N1: a saved carta porte of a trip without a driver is re-checked only when its driver or its trip changes
		(like Viaje): an expired licence, an expired medical fitness, a driver on Baja (Left) and a trip driver cleared
		before the expiry all leave the carta editable; a change of driver or of trip runs the rules again."""
		hoy = today()

		def carta_con(conductor):
			sin, _, _ = self.viaje_aceptado()
			return frappe.get_doc({"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": sin.name, "conductor": conductor.name}).insert()

		def editar(carta, texto):
			carta.reload()
			carta.descripcion_mercancia = texto
			carta.save()
			return frappe.db.get_value("Carta Porte", carta.name, ["descripcion_mercancia", "conductor"])

		casos = {
			"licencia": {"expiry_date": add_days(hoy, -1)},
			"apto": {"custom_apto_medico_vence": add_days(hoy, -1)},
			"baja": {"status": "Left"},
		}
		for caso, cambios in casos.items():
			c = self.conductor(full_name=f"Zz N1 {caso}")
			carta = carta_con(c)
			frappe.db.set_value("Driver", c.name, cambios)
			self.assertTrue(conductores.bloqueos(frappe.get_doc("Driver", c.name)) or caso == "baja")
			self.assertEqual(editar(carta, f"Editada {caso}"), (f"Editada {caso}", c.name))
		# the trip's driver cleared, then expired: the carta keeps him and still saves
		viaje, _, _ = self.viaje_aceptado()
		c = self.conductor(full_name="Zz N1 Quitado")
		self.asignar(viaje.name, c.name)
		carta = frappe.get_doc({"doctype": "Carta Porte", "naming_series": "CP-.YYYY.-.#####", "viaje": viaje.name}).insert()
		self.assertEqual(carta.conductor, c.name)
		self.asignar(viaje.name, "")
		frappe.db.set_value("Driver", c.name, "expiry_date", add_days(hoy, -1))
		self.assertEqual(editar(carta, "Editada sin conductor en el viaje"), ("Editada sin conductor en el viaje", c.name))
		# a change of driver runs the rules again: a valid one is taken, the expired one is refused as a new choice
		otro = self.conductor(full_name="Zz N1 Otro")
		carta.reload()
		carta.conductor = otro.name
		carta.save()
		self.assertEqual(frappe.db.get_value("Carta Porte", carta.name, "conductor"), otro.name)
		carta.reload()
		carta.conductor = c.name
		with self.assertRaises(frappe.ValidationError):
			carta.save()
		# a change of trip runs them again too
		otro_viaje, _, _ = self.viaje_aceptado()
		frappe.db.set_value("Driver", otro.name, "expiry_date", add_days(hoy, -1))
		carta.reload()
		carta.viaje = otro_viaje.name
		with self.assertRaises(frappe.ValidationError):
			carta.save()
		self.assertEqual(frappe.db.get_value("Carta Porte", carta.name, ["viaje", "conductor"]), (viaje.name, otro.name))
