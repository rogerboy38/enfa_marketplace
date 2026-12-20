# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Solicitud Correccion Estado Viaje (instructions-26122001, Stage 1, Desk only): an admin of the awarded carrier asks
for a correction of Viaje.estado_operativo with a reason; another admin of that carrier, or ENFA staff, approves it
(any valid state, earlier ones included, with an audited bitácora entry) or rejects it. The portal path stays
forward-only. Each test rolls back."""

import frappe

from enfa_marketplace.api.transportista import actualizar_estado_operativo
from enfa_marketplace.enfa_marketplace.doctype.solicitud_correccion_estado_viaje import (
	solicitud_correccion_estado_viaje as sc,
)
from enfa_marketplace.tests.test_plataforma_v5 import BaseV5

DT = "Solicitud Correccion Estado Viaje"
MOTIVO = "Clic equivocado en el portal"


class TestCorreccionEstado(BaseV5):
	def setUp(self):
		super().setUp()
		self.admin1 = self.usuario("test.sce.admin1@enfa.test", [sc.ROL_ADMIN], self.t1)
		self.admin1b = self.usuario("test.sce.admin1b@enfa.test", [sc.ROL_ADMIN], self.t1)
		self.admin2 = self.usuario("test.sce.admin2@enfa.test", [sc.ROL_ADMIN], self.t2)
		self.staff = self.usuario("test.sce.staff@enfa.test", ["System Manager"])
		self.nadie = self.usuario("test.sce.nadie@enfa.test", [])  # a user without the role

	# helpers

	def usuario(self, email, roles, transportista=None):
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Test SCE", "send_welcome_email": 0,
			 "user_type": "System User", "roles": [{"role": r} for r in roles]}
		).insert(ignore_permissions=True)
		if transportista:
			frappe.db.set_value("User", user.name, "custom_transportista", transportista)
		return user.name

	def usuario_portal(self, email, transportista):
		"""A carrier portal user (website), as the operation page has them."""
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Test SCE portal", "send_welcome_email": 0,
			 "user_type": "Website User", "roles": [{"role": "Supplier"}]}
		).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", transportista)
		sup.append("portal_users", {"user": user.name})
		sup.save()
		return user.name

	def como(self, usuario, fn, *args, **kwargs):
		frappe.set_user(usuario)
		try:
			return fn(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")
			frappe.local.response.pop("http_status_code", None)

	def solicitar(self, usuario, viaje, estado, motivo=MOTIVO):
		def crear():
			return frappe.get_doc({"doctype": DT, "viaje": viaje, "estado_solicitado": estado, "motivo": motivo}).insert()

		return self.como(usuario, crear)

	def viaje_en(self, estado):
		"""An awarded trip (t1 wins) moved forward to `estado` through the regular path."""
		viaje, _, _ = self.viaje_aceptado()
		if estado != "Adjudicado":
			doc = frappe.get_doc("Viaje", viaje.name)
			doc.estado_operativo = estado
			doc.save()
		return viaje.name

	# tests

	def test_rol_y_transportista(self):
		viaje = self.viaje_en("Cargado")
		# a desk user without the role, and an admin of another carrier, cannot file a request
		for usuario in (self.nadie, self.admin2):
			self.assertRaises(frappe.PermissionError, self.solicitar, usuario, viaje, "En espera de carga")
		self.assertFalse(frappe.db.exists(DT, {"viaje": viaje}))
		# the carrier's own admin can; the server fills the snapshot and the requester
		sol = self.solicitar(self.admin1, viaje, "En espera de carga")
		self.assertEqual(
			(sol.estado, sol.transportista, sol.estado_actual, sol.solicitante),
			("Pendiente", self.t1, "Cargado", self.admin1),
		)
		self.assertTrue(sol.fecha_solicitud)
		self.assertTrue(sol.name.startswith("SCE-"))
		# approval gate: another carrier's admin, a user without the role and the requester itself are refused
		for usuario in (self.admin2, self.nadie, self.admin1):
			self.assertRaises(frappe.PermissionError, self.como, usuario, sc.aprobar, sol.name)
			self.assertRaises(frappe.PermissionError, self.como, usuario, sc.rechazar, sol.name)
		self.assertEqual(frappe.db.get_value("Viaje", viaje, "estado_operativo"), "Cargado")
		self.assertEqual(frappe.db.get_value(DT, sol.name, "estado"), "Pendiente")
		# ENFA staff resolves anyone's request
		r = self.como(self.staff, sc.aprobar, sol.name)
		self.assertEqual((r["estado_operativo"], r["status"]), ("En espera de carga", "En Transito"))
		# staff may also file one, for any carrier; nobody resolves their own, a second admin of the carrier does
		sol2 = self.solicitar(self.staff, viaje, "Cargado", "Sí estaba cargado")
		self.assertEqual(sol2.solicitante, self.staff)
		self.assertRaises(frappe.PermissionError, self.como, self.staff, sc.aprobar, sol2.name)
		self.como(self.admin1b, sc.aprobar, sol2.name)
		self.assertEqual(frappe.db.get_value("Viaje", viaje, "estado_operativo"), "Cargado")

	def test_aprobar_corrige_hacia_atras_con_bitacora(self):
		viaje = self.viaje_en("Entregado")
		doc = frappe.get_doc("Viaje", viaje)
		self.assertEqual((doc.status, bool(doc.fecha_entrega)), ("Entregado", True))
		filas = len(doc.bitacora_operativa)
		motivo = "El operador marcó Entregado antes de descargar"
		sol = self.solicitar(self.admin1, viaje, "En destino", motivo)
		r = self.como(self.admin1b, sc.aprobar, sol.name)
		self.assertEqual(
			r, {"solicitud": sol.name, "viaje": viaje, "estado_operativo": "En destino", "status": "En Transito"}
		)
		doc = frappe.get_doc("Viaje", viaje)
		self.assertEqual((doc.estado_operativo, doc.status, doc.fecha_entrega), ("En destino", "En Transito", None))
		self.assertEqual(len(doc.bitacora_operativa), filas + 1)
		fila = doc.bitacora_operativa[-1]
		self.assertEqual(
			(fila.estado_anterior, fila.estado_nuevo, fila.usuario, fila.correccion, fila.solicitud, fila.motivo,
			 fila.solicitante, fila.aprobador),
			("Entregado", "En destino", self.admin1b, 1, sol.name, motivo, self.admin1, self.admin1b),
		)
		self.assertFalse(doc.bitacora_operativa[-2].correccion)  # regular rows stay as they were
		sol = frappe.get_doc(DT, sol.name)
		self.assertEqual((sol.estado, sol.aprobador), ("Aprobada", self.admin1b))
		self.assertTrue(sol.fecha_resolucion)
		# the carrier's portal path is still forward-only after the correction, and delivers again normally
		portal = self.usuario_portal("test.sce.portal@enfa.test", self.t1)
		self.assertEqual(self.como(portal, actualizar_estado_operativo, viaje, "Cargado")["error"], "transicion_invalida")
		self.assertEqual(self.como(portal, actualizar_estado_operativo, viaje, "Entregado")["status"], "Entregado")
		doc = frappe.get_doc("Viaje", viaje)
		self.assertEqual((doc.estado_operativo, doc.status, bool(doc.fecha_entrega)), ("Entregado", "Entregado", True))
		self.assertFalse(doc.bitacora_operativa[-1].correccion)
		# a correction forward also works, and back to the first state returns the trip to Asignado
		sol = self.solicitar(self.admin1, viaje, "Adjudicado", "Reinicio del viaje")
		self.como(self.staff, sc.aprobar, sol.name)
		doc = frappe.get_doc("Viaje", viaje)
		self.assertEqual((doc.estado_operativo, doc.status, doc.fecha_entrega), ("Adjudicado", "Asignado", None))

	def test_rechazar_no_cambia_nada(self):
		viaje = self.viaje_en("Cargado")
		filas = len(frappe.get_doc("Viaje", viaje).bitacora_operativa)
		sol = self.solicitar(self.admin1, viaje, "Adjudicado")
		r = self.como(self.staff, sc.rechazar, sol.name, "La carga sí se subió")
		self.assertEqual(r, {"solicitud": sol.name, "estado": "Rechazada"})
		sol = frappe.get_doc(DT, sol.name)
		self.assertEqual(
			(sol.estado, sol.aprobador, sol.nota_resolucion), ("Rechazada", self.staff, "La carga sí se subió")
		)
		self.assertTrue(sol.fecha_resolucion)
		doc = frappe.get_doc("Viaje", viaje)
		self.assertEqual((doc.estado_operativo, doc.status, len(doc.bitacora_operativa)), ("Cargado", "En Transito", filas))
		# a resolved request is final: no second resolution, no edits
		self.assertRaises(frappe.ValidationError, self.como, self.staff, sc.aprobar, sol.name)
		self.assertRaises(frappe.ValidationError, self.como, self.admin1b, sc.rechazar, sol.name)
		sol.motivo = "otro motivo"
		self.assertRaises(frappe.ValidationError, sol.save)
		# the trip is free for a new request
		self.solicitar(self.admin1, viaje, "Adjudicado")

	def test_guardas_de_la_solicitud(self):
		viaje = self.viaje_en("Cargado")
		self.assertRaises(frappe.ValidationError, self.solicitar, self.admin1, viaje, "Volando")  # not a state
		self.assertRaises(frappe.ValidationError, self.solicitar, self.admin1, viaje, "Cargado")  # same state
		self.assertRaises(frappe.ValidationError, self.solicitar, self.admin1, viaje, "En destino", "")  # no reason
		sol = self.solicitar(self.admin1, viaje, "En camino a destino")
		self.assertRaises(frappe.ValidationError, self.solicitar, self.admin1, viaje, "Adjudicado")  # one pending
		# a pending request is immutable, even for staff; its state changes only through aprobar / rechazar
		sol.estado_solicitado = "Adjudicado"
		self.assertRaises(frappe.ValidationError, sol.save)
		sol.reload()
		sol.estado = "Aprobada"
		self.assertRaises(frappe.ValidationError, sol.save)
		# only an awarded, live trip has a state to correct
		abierto = self.crear_viaje()
		self.assertRaises(frappe.ValidationError, self.solicitar, self.staff, abierto.name, "Cargado")
		cancelado = self.viaje_en("Cargado")
		frappe.db.set_value("Viaje", cancelado, "status", "Cancelado")
		self.assertRaises(frappe.ValidationError, self.solicitar, self.staff, cancelado, "Adjudicado")
		# the trip reached the requested state meanwhile: approving has nothing to do, rejecting closes it
		doc = frappe.get_doc("Viaje", viaje)
		doc.estado_operativo = "En camino a destino"
		doc.save()
		self.assertRaises(frappe.ValidationError, self.como, self.staff, sc.aprobar, sol.name)
		self.assertEqual(frappe.db.get_value(DT, sol.name, "estado"), "Pendiente")
		self.como(self.staff, sc.rechazar, sol.name, "Ya se movió")
		self.assertEqual(frappe.db.get_value(DT, sol.name, "estado"), "Rechazada")

	def test_alcance_del_admin_y_opciones(self):
		"""Carrier admins see only their carrier's requests and select only their own trips (no Viaje read); the
		request's Select mirrors Viaje.estado_operativo (the lifecycle order lives in the Viaje DocType)."""
		self.assertTrue(frappe.db.exists("Role", sc.ROL_ADMIN))
		self.assertTrue(frappe.get_meta("User").has_field("custom_transportista"))
		self.assertEqual(
			frappe.db.get_value("Custom DocPerm", {"parent": "Viaje", "role": sc.ROL_ADMIN}, ["select", "read"]), (1, 0)
		)
		mio = self.viaje_en("Adjudicado")
		otro = self.crear_viaje(destino="Torreón, Coah.")
		self.ofertar(otro.name, self.t2, self.v2, 15000).aceptar()  # t2's trip
		ambos = {"name": ["in", [mio, otro.name]]}
		self.assertEqual(self.como(self.admin1, frappe.get_list, "Viaje", filters=ambos, pluck="name"), [mio])
		self.assertEqual(self.como(self.admin2, frappe.get_list, "Viaje", filters=ambos, pluck="name"), [otro.name])
		self.assertTrue(self.como(self.admin1, frappe.has_permission, "Viaje", "select"))
		self.assertFalse(self.como(self.admin1, frappe.has_permission, "Viaje", "read"))
		sol = self.solicitar(self.admin1, mio, "En camino a recolección")
		mias = {"viaje": ["in", [mio, otro.name]]}
		self.assertEqual(self.como(self.admin1, frappe.get_list, DT, filters=mias, pluck="name"), [sol.name])
		self.assertEqual(self.como(self.admin2, frappe.get_list, DT, filters=mias, pluck="name"), [])
		self.assertTrue(self.como(self.admin1b, frappe.has_permission, DT, "read", sol.name))
		self.assertFalse(self.como(self.admin2, frappe.has_permission, DT, "read", sol.name))
		self.assertEqual(self.como(self.staff, frappe.get_list, DT, filters=mias, pluck="name"), [sol.name])

		def opciones(doctype, campo):
			return [o for o in (frappe.get_meta(doctype).get_field(campo).options or "").split("\n") if o]

		self.assertEqual(opciones(DT, "estado_solicitado"), opciones("Viaje", "estado_operativo"))
