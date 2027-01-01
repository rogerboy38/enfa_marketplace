# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Viaje operational lifecycle (instructions-26121901): estado_operativo moves forward only, mirrors the tracking
status, is logged in bitacora_operativa, and only the awarded carrier advances it through
api.transportista.actualizar_estado_operativo. Each test rolls back."""

import frappe

from enfa_marketplace.api.transportista import actualizar_estado_operativo, viajes_adjudicados
from enfa_marketplace.tests.test_plataforma_v5 import BaseV5


class TestCicloViaje(BaseV5):
	def usuario_transportista(self, email, transportista):
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Test ciclo", "send_welcome_email": 0,
			 "user_type": "Website User", "roles": [{"role": "Supplier"}]}
		).insert(ignore_permissions=True)
		sup = frappe.get_doc("Supplier", transportista)
		sup.append("portal_users", {"user": user.name})
		sup.save()
		return user.name

	def llamar(self, usuario, viaje, estado, nota=None):
		frappe.set_user(usuario)
		frappe.local.response.pop("http_status_code", None)
		try:
			r = actualizar_estado_operativo(viaje, estado, nota)
			return frappe.local.response.get("http_status_code", 200), r
		finally:
			frappe.set_user("Administrator")
			frappe.local.response.pop("http_status_code", None)

	def test_adjudicado_al_aceptar_y_vacio_antes(self):
		abierto = self.crear_viaje()
		self.assertFalse(abierto.estado_operativo)
		abierto.estado_operativo = "Cargado"
		self.assertRaises(frappe.ValidationError, abierto.save)  # not awarded: no operational state
		viaje, _, _ = self.viaje_aceptado()
		self.assertEqual((viaje.status, viaje.estado_operativo), ("Asignado", "Adjudicado"))

	def test_avanza_y_registra_bitacora(self):
		viaje, _, _ = self.viaje_aceptado()
		usuario = self.usuario_transportista("test.ciclo.t1@enfa.test", self.t1)
		status, r = self.llamar(usuario, viaje.name, "En camino a recolección", "Saliendo del patio")
		self.assertEqual((status, r["ok"], r["estado_operativo"], r["status"]), (200, True, "En camino a recolección", "En Transito"))
		self.assertTrue(r["actualizado"])
		# skipping ahead is allowed (forward); the last step delivers the trip
		self.assertEqual(self.llamar(usuario, viaje.name, "Descargando")[1]["status"], "En Transito")
		r = self.llamar(usuario, viaje.name, "Entregado")[1]
		self.assertEqual((r["estado_operativo"], r["status"]), ("Entregado", "Entregado"))
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertTrue(doc.fecha_entrega)
		self.assertEqual(
			[(b.estado_anterior or None, b.estado_nuevo, b.usuario) for b in doc.bitacora_operativa],
			[(None, "Adjudicado", "Administrator"), ("Adjudicado", "En camino a recolección", usuario),
			 ("En camino a recolección", "Descargando", usuario), ("Descargando", "Entregado", usuario)],
		)
		self.assertEqual(doc.bitacora_operativa[1].nota, "Saliendo del patio")
		# same state: no-op, no new log row
		self.assertTrue(self.llamar(usuario, viaje.name, "Entregado")[1]["ok"])
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).bitacora_operativa), 4)

	def test_retroceso_rechazado(self):
		viaje, _, _ = self.viaje_aceptado()
		usuario = self.usuario_transportista("test.ciclo.t1@enfa.test", self.t1)
		self.llamar(usuario, viaje.name, "Cargado")
		self.assertEqual(
			self.llamar(usuario, viaje.name, "En espera de carga")[1],
			{"error": "transicion_invalida", "estado_actual": "Cargado", "estado_solicitado": "En espera de carga"},
		)
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.estado_operativo = "Adjudicado"  # desk too
		self.assertRaises(frappe.ValidationError, doc.save)
		self.assertEqual(self.llamar(usuario, viaje.name, "Volando")[1]["error"], "estado_invalido")

	def test_no_autorizado_para_otro_transportista(self):
		viaje, _, _ = self.viaje_aceptado()  # t1 wins, t2 loses
		perdedor = self.usuario_transportista("test.ciclo.t2@enfa.test", self.t2)
		self.assertEqual(self.llamar(perdedor, viaje.name, "Cargado"), (403, {"error": "no_autorizado"}))
		self.assertEqual(self.llamar("Guest", viaje.name, "Cargado"), (403, {"error": "no_autorizado"}))
		self.assertEqual(self.llamar(perdedor, "VIA-NO-EXISTE", "Cargado")[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "estado_operativo"), "Adjudicado")

	def test_boton_en_transito_mueve_estado_operativo(self):
		"""The older carrier path (viajes_abiertos: En Transito / Entregado) keeps estado_operativo consistent."""
		viaje, _, _ = self.viaje_aceptado()
		self.assertEqual(self.set_estado(viaje.name, "En Transito").estado_operativo, "En camino a recolección")
		self.assertEqual(self.set_estado(viaje.name, "Entregado").estado_operativo, "Entregado")

	def test_portal_lista_siguientes(self):
		viaje, _, _ = self.viaje_aceptado()
		fila = next(v for v in viajes_adjudicados(self.t1) if v.name == viaje.name)
		self.assertEqual(fila.estado_operativo, "Adjudicado")
		self.assertEqual(fila.siguientes[0], "En camino a recolección")
		self.assertEqual(fila.siguientes[-1], "Entregado")
		self.assertFalse([v for v in viajes_adjudicados(self.t2) if v.name == viaje.name])
