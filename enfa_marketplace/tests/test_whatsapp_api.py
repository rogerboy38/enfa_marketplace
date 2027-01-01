# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Spec v6 final build (instructions-26121327): bid deadline (fecha_limite_cotizacion), WhatsApp opt-out, the 12.1
WhatsApp endpoints and the existing-Companies → Reseller patch. Every test rolls back its records."""

import json
import time
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.utils import add_days, add_to_date, flt, get_datetime, now_datetime, today
from frappe.utils.password import remove_encrypted_password

from enfa_marketplace import comisiones, referidos
from enfa_marketplace.api import whatsapp
from enfa_marketplace.tests.test_plataforma_v5 import PREFIJO, BaseV5

TEL_CLIENTE = "+5215511110001"
TEL_T1 = "+5215511110002"
TEL_T2 = "+5215511110003"
TEL_DESCONOCIDO = "+5215599999999"
BOT = "enfa-whatsapp-bot@test.enfa"


class BaseWhatsApp(BaseV5):
	def setUp(self):
		super().setUp()
		# the suite calls the endpoints without an HTTP request, so a signing secret set on the site (enfa-test has one
		# since 2026-12-20) would reject every call as an invalid signature: run token-only; the savepoint rollback
		# restores the secret (test_firma_hmac sets its own)
		remove_encrypted_password("ENFA Settings", "ENFA Settings", "whatsapp_secreto_firma")
		# no test may reach the real Kapso API: the site's outbound credentials are cleared inside the same rolled-back
		# transaction (tests that need a channel configure a fake one and patch requests.post)
		remove_encrypted_password("ENFA Settings", "ENFA Settings", "kapso_api_key")
		frappe.db.set_single_value("ENFA Settings", "kapso_phone_number_id", "")
		canal_envios = frappe.db.get_single_value("ENFA Settings", "canal_envios")
		if canal_envios and frappe.db.exists("Canal WhatsApp", canal_envios):  # the sender id now lives in the channel row
			frappe.db.set_value("Canal WhatsApp", canal_envios, "phone_number_id", "", update_modified=False)
		frappe.clear_cache(doctype="ENFA Settings")
		frappe.db.set_value("Customer", self.cliente, "custom_whatsapp", TEL_CLIENTE)
		frappe.db.set_value("Supplier", self.t1, "custom_whatsapp", TEL_T1)
		frappe.db.set_value("Supplier", self.t2, "custom_whatsapp", TEL_T2)
		if not frappe.db.exists("User", BOT):
			frappe.get_doc(
				{"doctype": "User", "email": BOT, "first_name": "Bot WhatsApp", "user_type": "System User",
				 "send_welcome_email": 0, "roles": [{"role": whatsapp.ROL_BOT}]}
			).insert(ignore_permissions=True)

	def llamar(self, metodo, telefono=None, usuario=BOT, **cuerpo):
		"""Call an endpoint as the bot user; returns (HTTP status, JSON body)."""
		if telefono:
			cuerpo["phone"] = telefono
		frappe.set_user(usuario)
		try:
			resp = getattr(whatsapp, metodo)(**cuerpo)
		finally:
			frappe.set_user("Administrator")
		return resp.status_code, json.loads(resp.get_data())

	def ruta(self, km=300):
		return frappe._dict(distancia_km=km, duracion_horas=km / 60, casetas_api=0, incluye_casetas=False,
		                    fuente="OpenStreetMap (sin casetas)")

	def unidad_con_costos(self):
		nombre = f"{PREFIJO} Unidad con Costos"
		if not frappe.db.exists("Tipo de Unidad", nombre):
			frappe.get_doc({"doctype": "Tipo de Unidad", "tipo_de_unidad": nombre, "activo": 1,
			                "precio_diesel": 25, "rendimiento_km_l": 2.5, "operador_dia": 800}).insert()
		return nombre


class TestFechaLimite(BaseWhatsApp):
	def test_se_fija_al_abrir(self):
		antes = now_datetime()
		viaje = self.crear_viaje()
		limite = get_datetime(viaje.fecha_limite_cotizacion)
		self.assertTrue(add_to_date(antes, hours=24, seconds=-5) <= limite <= add_to_date(now_datetime(), hours=24))
		borrador = self.crear_viaje(status="Borrador")
		self.assertFalse(borrador.fecha_limite_cotizacion)
		borrador.status = "Abierto"
		borrador.save()
		self.assertTrue(borrador.fecha_limite_cotizacion)
		fijada = add_to_date(now_datetime(), hours=2)
		self.assertEqual(get_datetime(self.crear_viaje(fecha_limite_cotizacion=fijada).fecha_limite_cotizacion), fijada)

	def test_cero_horas_sin_limite(self):
		frappe.db.set_single_value("Configuracion Plataforma", "horas_limite_cotizacion", 0)
		frappe.clear_cache(doctype="Configuracion Plataforma")
		self.assertFalse(self.crear_viaje().fecha_limite_cotizacion)

	def test_no_se_cotiza_despues_del_limite(self):
		viaje = self.crear_viaje()
		previa = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		frappe.db.set_value("Viaje", viaje.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		self.assertRaises(frappe.ValidationError, self.ofertar, viaje.name, self.t2, self.v2, 19000)
		previa.reload()
		previa.tarifa = 18000
		self.assertRaises(frappe.ValidationError, previa.save)
		previa.reload()
		previa.observaciones = "solo una nota"
		previa.save()  # no price change: allowed
		previa.aceptar()  # the customer still chooses after the deadline
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Asignado")

	def test_portal_muestra_cerrado(self):
		# instructions-26121605: past the deadline the carrier list shows Cerrado and the form no longer offers it
		from enfa_marketplace import portal

		abierto, cerrado, cotizado = self.crear_viaje(), self.crear_viaje(), self.crear_viaje()
		self.ofertar(cotizado.name, self.t1, self.v1, 20000)
		for v in (cerrado, cotizado):
			frappe.db.set_value("Viaje", v.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		filas = {v.name: v for v in portal.viajes_para_transportista(self.t1)[0]}
		self.assertFalse(filas[abierto.name].cerrado)
		self.assertTrue(filas[abierto.name].cierre)
		self.assertTrue(filas[cerrado.name].cerrado and not filas[cerrado.name].mi_cotizacion)
		self.assertTrue(filas[cotizado.name].cerrado and filas[cotizado.name].mi_cotizacion)
		with patch("enfa_marketplace.portal.require_party", return_value=self.t1):
			opciones = {o["value"] for o in portal.viajes_abiertos_options()}
		self.assertIn(abierto.name, opciones)
		self.assertNotIn(cerrado.name, opciones)
		self.assertNotIn(cotizado.name, opciones)
		# the form calls the options method over HTTP; the helper is not an endpoint
		self.assertIn(portal.viajes_abiertos_options, frappe.whitelisted)
		self.assertNotIn(portal.cotizaciones_cerradas, frappe.whitelisted)


class TestFanout(BaseWhatsApp):
	def test_opt_out_excluido(self):
		viaje = self.crear_viaje()
		frappe.db.set_value("Supplier", self.t2, "custom_whatsapp_opt_out", 1)
		nombres = [d.name for d in whatsapp.destinatarios_nueva_carga(viaje)]
		self.assertIn(self.t1, nombres)
		self.assertNotIn(self.t2, nombres)

	def test_parametros_plantilla(self):
		viaje = self.crear_viaje(distancia_km=579.6, peso_kg=18000, carga="carga seca", tipo_de_unidad=self.unidad,
		                         fecha="2026-12-20", fecha_limite_cotizacion="2026-12-18 17:30:00")
		p = whatsapp.parametros_nueva_carga(viaje)
		self.assertEqual(len(p), 7)
		self.assertEqual(p[2:], ["580", self.unidad, "18 toneladas, carga seca", "20/12/2026", "18/12/2026 17:30"])

	def test_sender_recibe_plantilla_y_variables(self):
		viaje = self.crear_viaje()
		llamadas = []
		original = frappe.get_hooks

		def hooks(nombre=None, *a, **kw):
			return ["enfa_marketplace.tests.test_whatsapp_api.sender_prueba"] if nombre == "enfa_whatsapp_sender" else original(nombre, *a, **kw)

		with patch("frappe.get_hooks", side_effect=hooks), patch(
			"enfa_marketplace.tests.test_whatsapp_api.sender_prueba", side_effect=lambda **kw: llamadas.append(kw)
		):
			whatsapp.fanout_nueva_carga(viaje.name)
			self.assertIn(self.t1, [c["destinatario"].name for c in llamadas])
			c = llamadas[0]
			self.assertEqual(c["plantilla"], "enfa_nueva_carga")
			self.assertEqual(c["variables"]["fecha_limite_cotizacion"], c["parametros"][6])
			self.assertTrue(0 < c["variables"]["segundos_para_cierre"] <= 24 * 3600)
			llamadas.clear()
			frappe.db.set_value("Viaje", viaje.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
			whatsapp.fanout_nueva_carga(viaje.name)  # past the deadline: nobody is invited
			self.assertEqual(llamadas, [])


def sender_prueba(**kw):
	pass


class TestAuth(BaseWhatsApp):
	def test_solo_usuario_bot(self):
		self.assertEqual(self.llamar("identify_contact", TEL_CLIENTE, usuario="Guest")[0], 403)
		otro = frappe.get_doc({"doctype": "User", "email": "sin-rol@test.enfa", "first_name": "Sin Rol",
		                       "send_welcome_email": 0}).insert(ignore_permissions=True)
		self.assertEqual(self.llamar("identify_contact", TEL_CLIENTE, usuario=otro.name)[0], 403)
		self.assertEqual(self.llamar("identify_contact", TEL_CLIENTE)[0], 200)

	def test_firma_hmac(self):
		cuerpo = b'{"phone":"+5215511110001"}'
		ts = int(time.time())
		import hashlib
		import hmac

		firma = hmac.new(b"s3creto", f"{ts}.".encode() + cuerpo, hashlib.sha256).hexdigest()
		self.assertTrue(whatsapp.firma_valida("s3creto", str(ts), cuerpo, firma))
		self.assertFalse(whatsapp.firma_valida("otro", str(ts), cuerpo, firma))
		self.assertFalse(whatsapp.firma_valida("s3creto", str(ts), cuerpo + b" ", firma))
		self.assertFalse(whatsapp.firma_valida("s3creto", str(ts - 301), cuerpo, firma, ahora=ts))
		settings = frappe.get_single("ENFA Settings")
		settings.whatsapp_secreto_firma = "s3creto"
		settings.save()
		self.assertEqual(self.llamar("identify_contact", TEL_CLIENTE)[0], 403)  # secret set, unsigned call

	def test_sin_rol_403_con_mensaje(self):
		status, r = self.llamar("cotizar_y_crear_viaje", TEL_CLIENTE, usuario="Guest", input={})
		self.assertEqual((status, r["error"]), (403, "no_autorizado"))
		self.assertTrue(r["mensaje"])

	def test_telefono_del_contexto(self):
		# instructions-26121404: Kapso may send the caller only in the workflow context
		self.assertEqual(whatsapp.telefono_del_cuerpo({"context": {"contact": {"wa_id": "5215511110001"}}}), "5215511110001")
		self.assertEqual(whatsapp.telefono_del_cuerpo({"context": json.dumps({"phone_number": "+1"})}), "+1")
		self.assertEqual(whatsapp.telefono_del_cuerpo({"phone": "+2", "context": {"contact": {"wa_id": "3"}}}), "+2")
		r = self.llamar("identify_contact", context={"contact": {"wa_id": TEL_CLIENTE[1:]}})[1]
		self.assertEqual((r["role"], r["customer"]), ("customer", self.cliente))
		# no phone anywhere: the endpoint answers no_autorizado (HTTP 200), before any routing call
		with patch("enfa_marketplace.estimacion.calcular_ruta") as ruta:
			self.assertEqual(self.llamar("cotizar_y_crear_viaje", input={"origen": "A", "destino": "B"}),
			                 (200, {"error": "no_autorizado"}))
			ruta.assert_not_called()

	def test_telefono_solo_de_la_raiz(self):
		# the agent's tool arguments cannot choose the caller
		status, r = self.llamar("mis_vehiculos", TEL_DESCONOCIDO, input={"phone": TEL_T1})
		self.assertEqual(r, {"error": "no_autorizado"})


class TestIdentificar(BaseWhatsApp):
	CLAVES = {"role", "customer", "supplier", "display_name", "open_bid_request", "open_viajes", "locale",
	          "supplier_slug", "viajes_abiertos", "lead", "whatsapp_registered", "alta_manual_pendiente"}

	def contacto(self, telefono, *links):
		c = frappe.get_doc({"doctype": "Contact", "first_name": f"{PREFIJO} Contacto",
		                    "phone_nos": [{"phone": telefono, "is_primary_mobile_no": 1}],
		                    "links": [{"link_doctype": dt, "link_name": n} for dt, n in links]})
		return c.insert(ignore_permissions=True)

	def test_roles(self):
		r = self.llamar("identify_contact", TEL_DESCONOCIDO)[1]
		self.assertEqual(set(r), self.CLAVES)
		self.assertEqual((r["role"], r["customer"], r["supplier"], r["open_viajes"]), ("unknown", None, None, []))
		viaje = self.crear_viaje()
		r = self.llamar("identify_contact", TEL_CLIENTE)[1]
		self.assertEqual(set(r), self.CLAVES)
		self.assertEqual((r["role"], r["customer"], r["supplier"]), ("customer", self.cliente, None))
		self.assertTrue(any(v.startswith(viaje.name) for v in r["open_viajes"]))
		self.assertTrue(r["locale"])
		r = self.llamar("identify_contact", TEL_T1)[1]
		self.assertEqual((r["role"], r["customer"], r["supplier"]), ("carrier", None, self.t1))
		self.assertEqual(r["display_name"], frappe.db.get_value("Supplier", self.t1, "supplier_name"))
		frappe.db.set_value("Customer", self.cliente, "custom_whatsapp", TEL_T1)
		self.assertEqual(self.llamar("identify_contact", TEL_T1)[1]["role"], "both")

	def test_variantes_de_numero(self):
		# WhatsApp wa_id without the +, and Mexican numbers with or without the legacy 1
		self.assertEqual(self.llamar("identify_contact", TEL_CLIENTE[1:])[1]["role"], "customer")
		self.assertEqual(self.llamar("identify_contact", "+525511110001")[1]["role"], "customer")
		self.assertEqual(self.llamar("identify_contact", "no es número")[1]["role"], "unknown")

	def test_telefono_del_contacto(self):
		# instructions-26121401: the Contact Phone identifies the caller even without custom_whatsapp
		frappe.db.set_value("Customer", self.cliente, "custom_whatsapp", None)
		frappe.db.set_value("Supplier", self.t1, "custom_whatsapp", None)
		self.contacto("+52 551-111-0077", ("Customer", self.cliente))
		for llega in ("525511110077", "+525511110077", "5215511110077", "+52 1 551 111 0077"):
			r = self.llamar("identify_contact", llega)[1]
			self.assertEqual((r["role"], r["customer"]), ("customer", self.cliente), llega)
			self.assertEqual(r["display_name"], frappe.db.get_value("Customer", self.cliente, "customer_name"))
		# stored without country code / with the legacy 1
		self.contacto("(55) 1111-0099", ("Supplier", self.t1))
		self.assertEqual(self.llamar("identify_contact", "5215511110099")[1]["supplier"], self.t1)
		# the same Contact linked to both sides
		self.contacto("5215511110088", ("Customer", self.cliente), ("Supplier", self.t1))
		r = self.llamar("identify_contact", "525511110088")[1]
		self.assertEqual((r["role"], r["customer"], r["supplier"]), ("both", self.cliente, self.t1))
		# the other endpoints authorise the caller the same way
		self.assertNotEqual(self.llamar("mis_vehiculos", "525511110099")[1].get("error"), "no_autorizado")
		# disabled parties and unrelated numbers do not match
		frappe.db.set_value("Customer", self.cliente, "disabled", 1)
		self.assertEqual(self.llamar("identify_contact", "525511110077")[1]["role"], "unknown")
		self.assertEqual(self.llamar("identify_contact", "525511110076")[1]["role"], "unknown")

	def test_rogelio_test(self):
		# the site's own data, when present (enfa-test): Contact mobile 528701686414 → Customer Rogelio Test
		if not frappe.db.exists("Customer", {"name": "Rogelio Test", "disabled": 0}):
			self.skipTest("Customer Rogelio Test not on this site")
		r = self.llamar("identify_contact", "528701686414")[1]
		self.assertEqual((r["role"], r["customer"]), ("customer", "Rogelio Test"))


class TestCliente(BaseWhatsApp):
	def cotizar(self, **kw):
		cuerpo = {"origen": "Querétaro, Qro.", "destino": "Monterrey, N.L.", "tipo_de_unidad": self.unidad_con_costos(),
		          "fecha": add_days(today(), 5), "peso_kg": 18000, "carga": "carga seca"}
		cuerpo.update(kw)
		return self.llamar("cotizar_y_crear_viaje", TEL_CLIENTE, input=cuerpo)

	def test_cotizar_y_crear_viaje(self):
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=self.ruta(580)):
			status, r = self.cotizar()
		self.assertEqual(status, 200, r)
		self.assertTrue(r["ok"] and r["es_estimado"] and r["precio_sugerido"] > 0)
		viaje = frappe.get_doc("Viaje", r["viaje"])
		self.assertEqual((viaje.cliente, viaje.status, viaje.company), (self.cliente, "Abierto", comisiones.company_plataforma()))
		self.assertEqual((flt(viaje.peso_kg), flt(viaje.precio_estimado)), (18000, r["precio_sugerido"]))
		self.assertTrue(viaje.fecha_limite_cotizacion)
		cf = frappe.get_doc("Cotizacion Flete", viaje.cotizacion_flete)
		# published, not accepted: the customer accepts a carrier bid later (instructions-26121804)
		self.assertEqual((cf.docstatus, cf.estado, cf.viaje), (1, "Enviada", viaje.name))
		self.assertEqual((r["cotizacion_flete"], r["estado"]), (cf.name, "Enviada"))
		self.assertEqual(flt(viaje.precio_cotizado), flt(cf.precio_sugerido))

	def test_errores_de_cotizacion(self):
		antes = frappe.db.count("Cotizacion Flete")
		r = self.cotizar(tipo_de_unidad="Nave espacial")[1]
		self.assertEqual((r["error"], r["campo"]), ("falta_campo", "tipo_de_unidad"))
		self.assertIn(self.unidad_con_costos(), r["opciones"])
		self.assertEqual(self.cotizar(destino="querétaro, qro. ")[1], {"error": "origen_igual_destino"})
		self.assertEqual(self.cotizar(fecha=add_days(today(), -1))[1], {"error": "fecha_pasada"})
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=None):
			self.assertEqual(self.cotizar()[1], {"error": "ruta_no_encontrada"})
		# route errors log to Error Log; muted here so test runs leave no misleading "Timeout" entries
		with patch("frappe.log_error"):
			with patch("enfa_marketplace.estimacion.calcular_ruta", side_effect=requests.Timeout()):
				self.assertEqual(self.cotizar(), (200, {"error": "ruta_demorada"}))
			with patch("enfa_marketplace.estimacion.calcular_ruta", side_effect=requests.ConnectionError()):
				self.assertEqual(self.cotizar(), (200, {"error": "ruta_demorada"}))
			# the provider refused the key: a configuration error, not a delay
			for codigo, error in ((403, "ruta_no_configurada"), (401, "ruta_no_configurada"), (500, "ruta_demorada")):
				respuesta = requests.Response()
				respuesta.status_code = codigo
				fallo = requests.HTTPError(response=respuesta)
				with patch("enfa_marketplace.estimacion.calcular_ruta", side_effect=fallo):
					self.assertEqual(self.cotizar(), (200, {"error": error}), codigo)
		self.assertEqual(self.llamar("cotizar_y_crear_viaje", TEL_T1, input={})[1], {"error": "no_autorizado"})
		self.assertEqual(frappe.db.count("Cotizacion Flete"), antes)

	def test_listar_sin_tarifa_ni_comision(self):
		viaje = self.crear_viaje()
		self.assertEqual(self.llamar("listar_cotizaciones", TEL_CLIENTE, viaje=viaje.name)[1], {"error": "sin_cotizaciones"})
		self.ofertar(viaje.name, self.t1, self.v1, 21000)
		self.ofertar(viaje.name, self.t2, self.v2, 19000)
		frappe.db.set_value("Viaje", self.viaje_aceptado(tarifa=1)[0].name, "rating", 0.8)  # t1 rated 4 stars
		status, r = self.llamar("listar_cotizaciones", TEL_CLIENTE, input={"viaje": viaje.name, "limite": 3})
		self.assertEqual((status, r["total_cotizaciones"]), (200, 2))
		self.assertEqual([c["precio_cliente"] for c in r["cotizaciones"]], [19000, 21000])
		self.assertEqual(r["cotizaciones"][1]["calificacion"], 4.0)
		self.assertEqual({c["status"] for c in r["cotizaciones"]}, {"Enviada"})
		texto = json.dumps(r)
		self.assertNotIn("tarifa", texto)
		self.assertNotIn("comision", texto)
		self.assertNotIn("whatsapp", texto)
		otro = self.crear_cliente(f"{PREFIJO} Otro Cliente")
		frappe.db.set_value("Customer", otro, "custom_whatsapp", TEL_DESCONOCIDO)
		self.assertEqual(self.llamar("listar_cotizaciones", TEL_DESCONOCIDO, viaje=viaje.name)[1], {"error": "viaje_no_encontrado"})

	def test_aceptar_llama_aceptar_e_idempotente(self):
		viaje = self.crear_viaje()
		gana = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		pierde = self.ofertar(viaje.name, self.t2, self.v2, 21000)
		with patch.object(
			type(gana), "aceptar", autospec=True, side_effect=type(gana).aceptar
		) as aceptar:
			status, r = self.llamar("aceptar_cotizacion", TEL_CLIENTE, input={"viaje": viaje.name, "cotizacion": gana.name})
			self.assertEqual(aceptar.call_count, 1)
		self.assertEqual((status, r["ok"], r["precio_cliente"]), (200, True, 20000))
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual((doc.status, doc.cotizacion_aceptada), ("Asignado", gana.name))
		self.assertTrue(doc.sales_order and doc.factura_comision)
		self.assertTrue(self.llamar("aceptar_cotizacion", TEL_CLIENTE, cotizacion=gana.name)[1]["ok"])  # again
		self.assertEqual(
			self.llamar("aceptar_cotizacion", TEL_CLIENTE, cotizacion=pierde.name)[1],
			{"error": "viaje_no_adjudicable", "status": "Asignado"},
		)
		self.assertNotIn("tarifa", json.dumps(r))

	def test_aceptar_de_otro_cliente(self):
		viaje = self.crear_viaje()
		cot = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		otro = self.crear_cliente(f"{PREFIJO} Otro Cliente")
		frappe.db.set_value("Customer", otro, "custom_whatsapp", TEL_DESCONOCIDO)
		self.assertEqual(self.llamar("aceptar_cotizacion", TEL_DESCONOCIDO, cotizacion=cot.name)[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Abierto")

	def test_estado_viaje(self):
		viaje = self.crear_viaje()
		r = self.llamar("estado_viaje", TEL_CLIENTE, viaje=viaje.name)[1]
		self.assertEqual((r["puede_ver"], r["status"], r["cotizaciones_cerradas"]), (True, "Abierto", False))
		self.assertEqual(self.llamar("estado_viaje", TEL_T1, viaje=viaje.name)[1], {"puede_ver": False})
		self.ofertar(viaje.name, self.t1, self.v1, 20000)
		self.assertTrue(self.llamar("estado_viaje", TEL_T1, viaje=viaje.name)[1]["puede_ver"])
		self.assertEqual(self.llamar("estado_viaje", TEL_DESCONOCIDO, viaje=viaje.name)[1], {"puede_ver": False})
		self.assertEqual(self.llamar("estado_viaje", TEL_CLIENTE, viaje="VIA-NO-EXISTE")[1], {"puede_ver": False})



class TestEstadosCotizacion(BaseWhatsApp):
	"""instructions-26121804/05: Borrador → Enviada (published, trip open) → Cotizada (first bid) → Aceptada (the
	customer explicitly accepts an offer). Never Aceptada on creation."""

	def setUp(self):
		super().setUp()
		from enfa_marketplace.patches.v1_2.palabras_aceptacion_cliente import PALABRAS_INICIALES

		frappe.db.set_single_value("ENFA Settings", "palabras_aceptacion_cliente", PALABRAS_INICIALES)  # rolled back

	def cotizar(self):
		cuerpo = {"origen": "Querétaro, Qro.", "destino": "Monterrey, N.L.", "tipo_de_unidad": self.unidad_con_costos(),
		          "fecha": add_days(today(), 5)}
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=self.ruta(580)):
			status, r = self.llamar("cotizar_y_crear_viaje", TEL_CLIENTE, input=cuerpo)
		self.assertEqual(status, 200, r)
		return r["viaje"], r["cotizacion_flete"]

	def estado(self, cf):
		return frappe.db.get_value("Cotizacion Flete", cf, "estado")

	def confirmar(self, viaje, respuesta="Acepto", **kw):
		return self.llamar("confirmar_aceptacion_cliente", TEL_CLIENTE, input={"viaje": viaje, "respuesta": respuesta, **kw})[1]

	def test_flujo_completo(self):
		viaje, cf = self.cotizar()
		self.assertEqual(self.estado(cf), "Enviada")
		versiones = [json.loads(v)["changed"] for v in frappe.get_all(
			"Version", {"ref_doctype": "Cotizacion Flete", "docname": cf}, pluck="data")]
		self.assertFalse(any(c[0] == "estado" and c[2] == "Aceptada" for cambios in versiones for c in cambios))
		self.assertEqual(self.confirmar(viaje), {"error": "sin_cotizaciones", "estado": "Enviada"})

		# a bid over WhatsApp → Cotizada; more bids keep it Cotizada; registrar_cotizacion never accepts
		r = self.llamar("registrar_cotizacion", TEL_T1, input={"viaje": viaje, "tarifa": 21000, "vehiculo": self.v1})[1]
		self.assertTrue(r["ok"], r)
		self.assertEqual(self.estado(cf), "Cotizada")
		barata = self.ofertar(viaje, self.t2, self.v2, 19000)
		self.assertEqual(self.estado(cf), "Cotizada")
		self.assertEqual(frappe.db.get_value("Viaje", viaje, "status"), "Abierto")

		# staff cannot just set Aceptada; a reply that is not an acceptance changes nothing
		doc = frappe.get_doc("Cotizacion Flete", cf)
		doc.estado = "Aceptada"
		self.assertRaises(frappe.ValidationError, doc.save)
		for respuesta in ("no acepto", "lo pienso", "acepto?? no", ""):
			r = self.confirmar(viaje, respuesta)
			self.assertIn(r["error"], ("respuesta_no_es_aceptacion", "falta_campo"), respuesta)
		self.assertEqual(self.estado(cf), "Cotizada")

		# explicit acceptance, no bid named → the best offer (cheapest), as listar_cotizaciones shows it
		r = self.confirmar(viaje, "¡Sí, acepto!")
		self.assertEqual((r["ok"], r["estado"], r["cotizacion"], r["precio_cliente"]), (True, "Aceptada", barata.name, 19000))
		self.assertEqual(self.estado(cf), "Aceptada")
		v = frappe.get_doc("Viaje", viaje)
		self.assertEqual((v.status, v.cotizacion_aceptada), ("Asignado", barata.name))
		# the award starts the operational lifecycle (instructions-26121901), logged once
		self.assertEqual(v.estado_operativo, "Adjudicado")
		self.assertEqual([(b.estado_anterior or None, b.estado_nuevo) for b in v.bitacora_operativa], [(None, "Adjudicado")])
		self.assertEqual(frappe.db.get_value("Cotizacion Transportista", barata.name, "status"), "Aceptada")
		self.assertEqual(frappe.db.count("Cotizacion Transportista", {"viaje": viaje, "status": "Rechazada"}), 1)
		self.assertEqual(frappe.db.count("Viaje", {"cotizacion_flete": cf}), 1)  # no second trip
		self.assertNotIn("tarifa", json.dumps(r))

		# idempotent; another offer after the award is refused; Aceptada is final
		self.assertEqual(self.confirmar(viaje, "ACEPTADA", cotizacion=barata.name)["cotizacion"], barata.name)
		otra = frappe.db.get_value("Cotizacion Transportista", {"viaje": viaje, "status": "Rechazada"})
		self.assertEqual(self.confirmar(viaje, cotizacion=otra), {"error": "cotizacion_ya_aceptada", "cotizacion": barata.name})
		self.assertEqual(frappe.db.count("Comment", {"reference_name": viaje, "content": ["like", "%aceptada por el cliente%"]}), 1)
		doc = frappe.get_doc("Cotizacion Flete", cf)
		doc.estado = "Rechazada"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_oferta_elegida_y_ajena(self):
		viaje, cf = self.cotizar()
		cara = self.ofertar(viaje, self.t1, self.v1, 25000)
		self.ofertar(viaje, self.t2, self.v2, 19000)
		otro_viaje, _ = self.cotizar()
		ajena = self.ofertar(otro_viaje, self.t1, self.v1, 20000)
		self.assertEqual(self.confirmar(viaje, cotizacion=ajena.name), {"error": "cotizacion_no_encontrada"})
		otro = self.crear_cliente(f"{PREFIJO} Otro Cliente")
		frappe.db.set_value("Customer", otro, "custom_whatsapp", TEL_DESCONOCIDO)
		r = self.llamar("confirmar_aceptacion_cliente", TEL_DESCONOCIDO, input={"viaje": viaje, "respuesta": "Acepto"})[1]
		self.assertEqual(r, {"error": "viaje_no_encontrado"})
		r = self.confirmar(viaje, "aceptar", cotizacion=cara.name)  # the customer may pick a dearer offer
		self.assertEqual((r["cotizacion"], r["precio_cliente"]), (cara.name, 25000))

	def test_aceptar_en_portal(self):
		# a bid accepted on the portal or by aceptar_cotizacion (CotizacionTransportista.aceptar): Cotizada → Aceptada
		viaje, cf = self.cotizar()
		cot = self.ofertar(viaje, self.t1, self.v1, 20000)
		self.assertEqual(self.estado(cf), "Cotizada")
		cot.aceptar()
		self.assertEqual(self.estado(cf), "Aceptada")

	def test_desk_respaldo(self):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.cotizacion_flete import confirmar_aceptacion_cliente

		viaje, cf = self.cotizar()
		self.assertRaises(frappe.ValidationError, confirmar_aceptacion_cliente, cf)  # Enviada: no offers yet
		cot = self.ofertar(viaje, self.t1, self.v1, 20000)
		r = frappe.get_doc("Cotizacion Flete", cf).confirmar_aceptacion(bid_name=cot.name)
		self.assertEqual((r.estado, r.cotizacion), ("Aceptada", cot.name))
		self.assertEqual(confirmar_aceptacion_cliente(cf).cotizacion, cot.name)  # idempotent

	def test_transiciones_invalidas(self):
		viaje, cf = self.cotizar()
		doc = frappe.get_doc("Cotizacion Flete", cf)
		doc.estado = "Aceptada"  # Enviada → Aceptada on a published quote: no offers yet
		self.assertRaises(frappe.ValidationError, doc.save)
		doc = frappe.get_doc("Cotizacion Flete", cf)
		doc.estado = "Rechazada"
		doc.save()
		for estado in ("Enviada", "Cotizada", "Aceptada"):
			doc = frappe.get_doc("Cotizacion Flete", cf)
			doc.estado = estado
			self.assertRaises(frappe.ValidationError, doc.save)
		# a bid on that trip leaves a rejected quote alone, and it cannot be accepted
		self.ofertar(viaje, self.t1, self.v1, 20000)
		self.assertEqual(self.estado(cf), "Rechazada")
		self.assertEqual(self.confirmar(viaje), {"error": "cotizacion_no_aceptable", "estado": "Rechazada"})

	def test_respuestas_de_aceptacion(self):
		from enfa_marketplace.api.whatsapp import es_aceptacion

		for si in ("Aceptada", "acepto", "¡Sí, acepto!", "SI ACEPTO", " Aceptar. ", "aceptó"):
			self.assertTrue(es_aceptacion(si), si)
		for no in ("no acepto", "acepto pero mas barato", "ok", "si", "", None):
			self.assertFalse(es_aceptacion(no), no)
		frappe.db.set_single_value("ENFA Settings", "palabras_aceptacion_cliente", "# sin respuestas\n")
		self.assertFalse(es_aceptacion("Acepto"))  # an empty list accepts nothing

	def test_cotizada_solo_con_viaje_y_desk_sigue_igual(self):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.test_cotizacion_flete import _doc

		cf = _doc(cliente=self.cliente, origen="Saltillo, Coah.", destino="Monterrey, NL",
		          tipo_de_unidad=self.unidad, tarifas_manuales=1).insert()
		cf.submit()
		self.assertEqual(self.estado(cf.name), "Enviada")
		cf.reload()
		cf.estado = "Cotizada"  # no trip, so no bids
		self.assertRaises(frappe.ValidationError, cf.save)
		# Desk: the customer accepted the staff quote → Aceptada opens its trip (unchanged)
		cf.reload()
		cf.estado = "Aceptada"
		cf.save()
		self.assertTrue(cf.viaje)
		self.assertEqual(frappe.db.get_value("Viaje", cf.viaje, "status"), "Abierto")
		# bids on that trip leave the accepted quote Aceptada
		self.ofertar(cf.viaje, self.t1, self.v1, 20000)
		self.assertEqual(self.estado(cf.name), "Aceptada")

	def test_expirar_no_toca_cotizacion_publicada(self):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.cotizacion_flete import expirar_cotizaciones

		viaje, cf = self.cotizar()
		frappe.db.set_value("Cotizacion Flete", cf, "vigencia_hasta", add_days(today(), -1))
		expirar_cotizaciones()
		self.assertEqual(self.estado(cf), "Enviada")

class TestTransportista(BaseWhatsApp):
	def test_registrar_neto_y_actualizar(self):
		viaje = self.crear_viaje()
		status, r = self.llamar("registrar_cotizacion", TEL_T1, input={"viaje": viaje.name, "tarifa": 23200,
		                                                               "vehiculo": self.v1, "tarifa_incluye_iva": True})
		self.assertEqual(status, 200, r)
		self.assertEqual((r["tarifa"], r["actualizada"], r["modelo"]), (20000, False, "Marketplace"))
		# display off (sandbox MVP): the fee is still computed on the bid but never sent to the carrier
		self.assertNotIn("comision_estimada", r)
		self.assertTrue(flt(frappe.db.get_value("Cotizacion Transportista", r["cotizacion"], "comision_estimada")) > 0)
		self.mostrar_comision()
		r2 = self.llamar("registrar_cotizacion", TEL_T1, input={"viaje": viaje.name, "tarifa": 19500, "vehiculo": self.v1})[1]
		self.assertEqual((r2["cotizacion"], r2["tarifa"], r2["actualizada"]), (r["cotizacion"], 19500, True))
		self.assertTrue(r2["comision_estimada"] > 0)
		self.assertEqual(frappe.db.count("Cotizacion Transportista", {"viaje": viaje.name}), 1)

	def test_registrar_errores(self):
		viaje = self.crear_viaje()
		cuerpo = {"viaje": viaje.name, "tarifa": 20000, "vehiculo": self.v2}
		self.assertEqual(self.llamar("registrar_cotizacion", TEL_T1, input=cuerpo)[1], {"error": "vehiculo_ajeno"})
		self.assertEqual(self.llamar("registrar_cotizacion", TEL_T1, input={**cuerpo, "vehiculo": self.v1, "tarifa": 0})[1],
		                 {"error": "tarifa_invalida"})
		self.assertEqual(self.llamar("registrar_cotizacion", TEL_T1, input={"tarifa": 1})[1],
		                 {"error": "falta_campo", "campo": "viaje"})
		frappe.db.set_value("Viaje", viaje.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		self.assertEqual(self.llamar("registrar_cotizacion", TEL_T1, input={**cuerpo, "vehiculo": self.v1})[1]["error"],
		                 "cotizaciones_cerradas")
		asignado = self.viaje_aceptado()[0]
		self.assertEqual(
			self.llamar("registrar_cotizacion", TEL_T2, input={"viaje": asignado.name, "tarifa": 1, "vehiculo": self.v2})[1],
			{"error": "viaje_no_abierto", "status": "Asignado"},
		)
		self.assertEqual(self.llamar("registrar_cotizacion", TEL_CLIENTE, input=cuerpo)[1], {"error": "no_autorizado"})

	def test_reseller_sin_comision(self):
		self.mostrar_comision()  # even when fees are shown, a Reseller trip has none
		frappe.db.set_value("Company", self.company, "custom_modelo_negocio", comisiones.MODELO_RESELLER)
		viaje = self.crear_viaje()
		r = self.llamar("registrar_cotizacion", TEL_T1, input={"viaje": viaje.name, "tarifa": 20000, "vehiculo": self.v1})[1]
		self.assertEqual(r["modelo"], "Reseller")
		self.assertNotIn("comision_estimada", r)

	def test_datos_carga_solo_ganador(self):
		viaje, gana, pierde = self.viaje_aceptado()
		status, r = self.llamar("datos_carga", TEL_T1, viaje=viaje.name, cotizacion=gana.name)
		self.assertEqual((status, r["existe"]), (200, False))
		self.assertIn(viaje.origen, r["mensaje"])
		self.assertIn(viaje.name, r["mensaje"])
		self.assertEqual(self.llamar("datos_carga", TEL_T2, viaje=viaje.name)[1], {"error": "no_autorizado"})
		self.assertEqual(self.llamar("datos_carga", TEL_T1, viaje=viaje.name, cotizacion=pierde.name)[1], {"error": "no_autorizado"})

	def test_mis_vehiculos(self):
		r = self.llamar("mis_vehiculos", TEL_T1)[1]
		self.assertEqual([v["value"] for v in r["vehiculos"]], [self.v1])
		frappe.db.set_value("Vehicle", self.v2, "custom_transportista", self.t1)
		self.assertEqual(self.llamar("mis_vehiculos", TEL_T2)[1], {"error": "sin_vehiculos"})

	def test_baja_y_alta(self):
		viaje = self.crear_viaje()
		r = self.llamar("baja_notificaciones", TEL_T1, input={"motivo": "ya no cubro esa ruta"})[1]
		self.assertEqual((r["supplier"], r["whatsapp_opt_out"]), (self.t1, True))
		self.assertNotIn(self.t1, [d.name for d in whatsapp.destinatarios_nueva_carga(viaje)])
		self.assertEqual(self.llamar("baja_notificaciones", TEL_T1, input={"supplier": self.t2})[1], {"error": "no_autorizado"})
		self.assertFalse(self.llamar("baja_notificaciones", TEL_T1, input={"reactivar": True})[1]["whatsapp_opt_out"])
		self.assertIn(self.t1, [d.name for d in whatsapp.destinatarios_nueva_carga(viaje)])


class TestEmpresasExistentes(BaseWhatsApp):
	def test_patch_mueve_empresas_no_plataforma_a_reseller(self):
		from enfa_marketplace.patches.v1_2 import empresas_existentes_reseller

		abierto = self.crear_viaje()
		aceptado = self.viaje_aceptado()[0]
		# treat the test site's only Company as an existing non-platform Company
		with patch.object(comisiones, "company_plataforma", return_value="_Test Sin Plataforma"):
			empresas_existentes_reseller.execute()
		self.assertEqual(comisiones.modelo_negocio(self.company), comisiones.MODELO_RESELLER)
		self.assertEqual(frappe.db.get_value("Viaje", abierto.name, "tier"), comisiones.TIER_RESELLER)
		self.assertEqual(frappe.db.get_value("Viaje", aceptado.name, "tier"), comisiones.TIER_MARKETPLACE)

	def test_patch_respeta_plataforma(self):
		from enfa_marketplace.patches.v1_2 import empresas_existentes_reseller

		empresas_existentes_reseller.execute()
		self.assertEqual(comisiones.modelo_negocio(comisiones.company_plataforma()), comisiones.MODELO_MARKETPLACE)


class TestCanalCarrierFolio(BaseWhatsApp):
	"""instructions-26121708: viajes_abiertos_transportista, registrar_lead_folio, identify_contact additions."""

	def folio(self, folio="KOR-ZZT2V8", slug="zz-slug-folio", origen="Widget"):
		from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.test_cotizacion_flete import _doc

		cf = _doc(cliente=self.cliente, origen="Saltillo, Coah.", destino="Monterrey, NL", tipo_de_unidad=self.unidad,
		          tarifas_manuales=1)
		cf.update({"custom_folio_publico": folio, "custom_transportista_slug": slug, "custom_origen_publico": origen})
		return cf.insert()

	def test_viajes_abiertos(self):
		abierto, cerrado, asignado = self.crear_viaje(), self.crear_viaje(), self.crear_viaje(destino="Torreón, Coah.")
		frappe.db.set_value("Viaje", cerrado.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), hours=-1))
		frappe.db.set_value("Viaje", asignado.name, "status", "Asignado")
		self.ofertar(abierto.name, self.t1, self.v1, 20000)
		status, r = self.llamar("viajes_abiertos_transportista", TEL_T1, input={"limite": 50})
		self.assertEqual(status, 200, r)
		por_nombre = {v["name"]: v for v in r["viajes"]}
		self.assertIn(abierto.name, por_nombre)
		self.assertNotIn(cerrado.name, por_nombre)
		self.assertNotIn(asignado.name, por_nombre)
		v = por_nombre[abierto.name]
		self.assertEqual(set(v), {"name", "origen", "destino", "tipo_de_unidad", "fecha", "fecha_limite_cotizacion",
		                          "status", "distancia_km", "carga", "ya_cotizado"})
		self.assertEqual((v["status"], v["ya_cotizado"]), ("Abierto", True))
		self.assertRegex(v["fecha"], r"^\d{2}/\d{2}/\d{4}$")
		otro = self.llamar("viajes_abiertos_transportista", TEL_T2, input={"limite": 50})[1]
		self.assertFalse({x["name"]: x for x in otro["viajes"]}[abierto.name]["ya_cotizado"])
		vacio = self.llamar("viajes_abiertos_transportista", TEL_T1, input={"tipo_de_unidad": "No Existe ZZ"})[1]
		self.assertEqual(vacio, {"viajes": []})
		self.assertEqual(self.llamar("viajes_abiertos_transportista", TEL_DESCONOCIDO)[1], {"error": "no_autorizado"})

	def test_lead_desde_folio(self):
		cf = self.folio()
		tel = "+5215511110093"
		status, r = self.llamar("registrar_lead_folio", tel, input={"folio": "kor-zzt2v8",
		                                                             "custom_transportista_slug": "intento-ajeno",
		                                                             "custom_origen_widget": "Portal"})
		self.assertEqual(status, 200, r)
		self.assertEqual((r["ok"], r["created"], r["cotizacion"], r["folio"]), (True, True, cf.name, "KOR-ZZT2V8"))
		lead = frappe.get_doc("Lead", r["lead"])
		self.assertEqual((lead.mobile_no, lead.custom_folio_cotizacion, lead.custom_transportista_slug, lead.custom_origen_widget),
		                 (tel, "KOR-ZZT2V8", "zz-slug-folio", "Widget"))  # from the quote, never from the caller
		self.assertTrue(lead.lead_name.startswith("Prospecto"))

		# same subscriber, other format (without the legacy 1, digits only): attached, name filled in
		otro = self.folio(folio="KOR-ZZT3W9", slug=None, origen="Portal")
		r2 = self.llamar("registrar_lead_folio", "525511110093", input={"folio": "KOR-ZZT3W9", "nombre": "Ana ZZ"})[1]
		self.assertEqual((r2["lead"], r2["created"], r2["cotizacion"]), (r["lead"], False, otro.name))
		lead.reload()
		self.assertEqual((lead.custom_folio_cotizacion, lead.custom_transportista_slug, lead.lead_name),
		                 ("KOR-ZZT3W9", None, "Ana ZZ"))
		self.assertEqual(frappe.db.count("Lead", {"mobile_no": tel}), 1)

	def test_lead_folio_errores(self):
		self.assertEqual(self.llamar("registrar_lead_folio", TEL_DESCONOCIDO, input={"folio": "KOR-NOEXIS"})[1],
		                 {"error": "folio_no_encontrado", "folio": "KOR-NOEXIS"})
		self.assertEqual(self.llamar("registrar_lead_folio", TEL_DESCONOCIDO, input={"folio": "x' or 1=1"})[1]["error"],
		                 "folio_no_encontrado")
		self.assertEqual(self.llamar("registrar_lead_folio", TEL_DESCONOCIDO)[1], {"error": "falta_campo", "campo": "folio"})
		self.folio()
		self.assertEqual(self.llamar("registrar_lead_folio", None, input={"folio": "KOR-ZZT2V8"})[1],
		                 {"error": "falta_campo", "campo": "phone"})

	def test_identify_carrier_slug_y_viajes(self):
		frappe.db.set_value("Supplier", self.t1, "custom_slug", "zz-t1-slug")
		viaje = self.crear_viaje()
		# soonest deadline sorts first, so it is inside identify's first 10 whatever else is open on the site
		frappe.db.set_value("Viaje", viaje.name, "fecha_limite_cotizacion", add_to_date(now_datetime(), minutes=5))
		r = self.llamar("identify_contact", TEL_T1)[1]
		self.assertEqual((r["role"], r["supplier_slug"], r["open_viajes"]), ("carrier", "zz-t1-slug", []))
		self.assertIn(viaje.name, [v["name"] for v in r["viajes_abiertos"]])
		c = self.llamar("identify_contact", TEL_CLIENTE)[1]
		self.assertEqual((c["supplier_slug"], c["viajes_abiertos"]), (None, []))
		self.assertTrue(any(viaje.name in t for t in c["open_viajes"]))  # unchanged: the customer's strings


class TestLeadWhatsApp(BaseWhatsApp):
	"""instructions-26121709: registrar_lead_whatsapp for unknown numbers, identify_contact lead keys."""

	TEL = "+5215511110091"
	folio = TestCanalCarrierFolio.folio

	def registrar(self, telefono=TEL, **entrada):
		return self.llamar("registrar_lead_whatsapp", telefono, input=entrada)

	def test_crea_y_es_idempotente(self):
		r = self.llamar("identify_contact", self.TEL)[1]
		self.assertEqual((r["role"], r["lead"], r["whatsapp_registered"]), ("unknown", None, False))
		status, r = self.registrar()
		self.assertEqual(status, 200, r)
		self.assertEqual((r["ok"], r["created"], r["updated"], r["folio"], r["cotizacion"], r["origen_widget"],
		                  r["transportista_slug"], r["lead_name"]),
		                 (True, True, False, None, None, "WhatsApp", None, "WhatsApp 0091"))
		lead = frappe.get_doc("Lead", r["lead"])
		self.assertEqual((lead.mobile_no, lead.phone, lead.whatsapp_no, lead.custom_origen_widget, lead.status),
		                 (self.TEL, self.TEL, self.TEL, "WhatsApp", "Open"))
		self.assertTrue(lead.company)
		contacto = frappe.get_doc("Contact", r["contact"])
		self.assertIn(("Lead", lead.name), [(l.link_doctype, l.link_name) for l in contacto.links])
		self.assertIn(self.TEL, [p.phone for p in contacto.phone_nos if p.is_primary_mobile_no])
		# same subscriber in other formats: the same Lead, nothing changes
		for llega in (self.TEL, self.TEL[1:], "+525511110091"):
			r2 = self.llamar("registrar_lead_whatsapp", llega)[1]
			self.assertEqual((r2["lead"], r2["created"], r2["updated"]), (lead.name, False, False), llega)
		self.assertEqual(frappe.db.count("Lead", {"mobile_no": self.TEL}), 1)
		r = self.llamar("identify_contact", "525511110091")[1]
		self.assertEqual((r["role"], r["customer"], r["lead"], r["whatsapp_registered"]), ("unknown", None, lead.name, True))

	def test_nombre_reemplaza_solo_el_automatico(self):
		lead = self.registrar(nombre="12")[1]["lead"]  # not a name: the made-up one is used
		self.assertEqual(frappe.db.get_value("Lead", lead, "lead_name"), "WhatsApp 0091")
		r = self.registrar(nombre="  Guadalupe   Hernández ")[1]
		self.assertEqual((r["lead"], r["created"], r["updated"], r["lead_name"]), (lead, False, True, "Guadalupe Hernández"))
		self.assertEqual(frappe.db.get_value("Contact", r["contact"], "first_name"), "Guadalupe Hernández")
		r = self.registrar(nombre="Otra Persona")[1]
		self.assertEqual((r["updated"], r["lead_name"]), (False, "Guadalupe Hernández"))  # a real name is never overwritten

	def test_folio_slug_y_mensaje(self):
		frappe.db.set_value("Supplier", self.t1, {"custom_slug": "zz-t1-slug", "custom_public_enabled": 1})
		cf = self.folio(folio="KOR-ZZW4X5", slug=None)
		r = self.registrar(folio="kor-zzw4x5", transportista_slug="ZZ-T1-SLUG", origen="Inventado", mensaje="Hola <b>Kapso</b>")[1]
		self.assertEqual((r["created"], r["folio"], r["folio_error"], r["cotizacion"], r["transportista_slug"], r["origen_widget"]),
		                 (True, "KOR-ZZW4X5", None, cf.name, "zz-t1-slug", "WhatsApp"))
		lead = frappe.get_doc("Lead", r["lead"])
		self.assertEqual((lead.custom_folio_cotizacion, lead.custom_transportista_slug), ("KOR-ZZW4X5", "zz-t1-slug"))
		comentario = frappe.db.get_value("Comment", {"reference_doctype": "Lead", "reference_name": lead.name,
		                                             "comment_type": "Comment"}, "content")
		self.assertIn("Hola &lt;b&gt;Kapso&lt;/b&gt;", comentario)
		# filled fields are kept; an unknown folio does not fail
		otro = self.folio(folio="KOR-ZZW5X6", slug="otro-slug")
		r = self.registrar(folio="KOR-ZZW5X6")[1]
		self.assertEqual((r["created"], r["updated"], r["cotizacion"]), (False, False, otro.name))
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "custom_folio_cotizacion"), "KOR-ZZW4X5")
		r = self.registrar(folio="KOR-NOEXIS")[1]
		self.assertEqual((r["ok"], r["folio"], r["folio_error"], r["cotizacion"]), (True, None, "folio_no_encontrado", None))

	def test_slug_del_folio_y_desconocido(self):
		cf = self.folio(folio="KOR-ZZW6X7", slug="zz-slug-folio")
		r = self.registrar(folio="KOR-ZZW6X7", transportista_slug="no-existe-zz")[1]
		self.assertEqual((r["cotizacion"], r["transportista_slug"]), (cf.name, "zz-slug-folio"))

	def test_lead_del_formulario_sin_telefono(self):
		self.folio(folio="KOR-ZZW7X8")
		previo = frappe.get_doc({"doctype": "Lead", "first_name": "Prospecto KOR-ZZW7X8", "email_id": "zz.w7x8@example.com",
		                         "custom_folio_cotizacion": "KOR-ZZW7X8", "custom_origen_widget": "Portal"}).insert()
		ajeno = frappe.get_doc({"doctype": "Lead", "first_name": "Ajeno ZZ", "mobile_no": "+5215511110089",
		                        "custom_folio_cotizacion": "KOR-ZZW7X8"}).insert()
		r = self.registrar(folio="KOR-ZZW7X8", nombre="Ana Prospecto")[1]
		self.assertEqual((r["lead"], r["created"], r["updated"], r["lead_name"], r["origen_widget"]),
		                 (previo.name, False, True, "Ana Prospecto", "Portal"))
		self.assertEqual(frappe.db.get_value("Lead", previo.name, "mobile_no"), self.TEL)
		self.assertNotEqual(r["lead"], ajeno.name)
		# the Lead already has another phone: a second number with the same folio gets its own Lead
		r = self.registrar(telefono="+5215511110088", folio="KOR-ZZW7X8")[1]
		self.assertTrue(r["created"])

	def test_existente_por_contacto(self):
		lead = frappe.get_doc({"doctype": "Lead", "first_name": "Por Contacto ZZ", "email_id": "zz.contacto@example.com"}).insert()
		frappe.get_doc({"doctype": "Contact", "first_name": "Por Contacto ZZ",
		                "phone_nos": [{"phone": "55 1111 0091", "is_primary_mobile_no": 1}],
		                "links": [{"link_doctype": "Lead", "link_name": lead.name}]}).insert(ignore_permissions=True)
		self.assertEqual(self.llamar("identify_contact", self.TEL)[1]["lead"], lead.name)
		r = self.registrar()[1]
		self.assertEqual((r["lead"], r["created"], r["updated"]), (lead.name, False, True))  # mobile_no filled in

	def test_errores_y_partes_existentes(self):
		self.assertEqual(self.llamar("registrar_lead_whatsapp", None)[1], {"error": "falta_campo", "campo": "phone"})
		self.assertEqual(self.registrar(telefono="12345")[1], {"error": "falta_campo", "campo": "phone"})
		with patch("enfa_marketplace.api.whatsapp.lead_de", side_effect=RuntimeError("falla")), patch("frappe.log_error") as log:
			antes = frappe.db.count("Lead")
			self.assertEqual(self.registrar(nombre="Nadie ZZ")[1], {"error": "no_procesado"})
			self.assertEqual(frappe.db.count("Lead"), antes)
		log.assert_called_once()  # mocked: a real Error Log is written outside the test's rollback
		self.assertEqual(self.llamar("registrar_lead_whatsapp", self.TEL, usuario="Guest")[0], 403)
		c = self.llamar("identify_contact", TEL_CLIENTE)[1]
		self.assertEqual((c["role"], c["customer"], c["whatsapp_registered"]), ("customer", self.cliente, True))
		t = self.llamar("identify_contact", TEL_T1)[1]
		self.assertEqual((t["role"], t["supplier"], t["whatsapp_registered"]), ("carrier", self.t1, True))

	def test_actualizar_datos(self):
		# instructions-26121710: "Quiero darte mis datos" overwrites a real name and sets the email
		lead = self.registrar(nombre="Guadalupe Hernández")[1]["lead"]
		r = self.llamar("actualizar_lead_whatsapp", self.TEL[1:], input={"nombre": "Lupita Hernández", "email": "ZZ.Lupita@Example.com"})[1]
		self.assertEqual((r["ok"], r["lead"], r["created"], r["updated"], r["lead_name"], r["email_id"]),
		                 (True, lead, False, True, "Lupita Hernández", "zz.lupita@example.com"))
		contacto = frappe.get_doc("Contact", r["contact"])
		self.assertEqual(contacto.first_name, "Lupita Hernández")
		self.assertIn("zz.lupita@example.com", [e.email_id for e in contacto.email_ids if e.is_primary])
		again = self.llamar("actualizar_lead_whatsapp", self.TEL, input={"email_id": "zz.lupita@example.com"})[1]
		self.assertEqual((again["updated"], again["created"]), (False, False))
		g = self.llamar("get_lead_por_telefono", "+525511110091")[1]
		self.assertEqual(g, {"lead": {"name": lead, "lead_name": "Lupita Hernández", "email_id": "zz.lupita@example.com",
		                              "custom_folio_cotizacion": None, "custom_origen_widget": "WhatsApp",
		                              "custom_transportista_slug": None}})
		self.assertEqual(self.llamar("get_lead_por_telefono", "+5215511110087")[1], {"lead": None})

	def test_actualizar_crea_y_errores(self):
		r = self.llamar("actualizar_lead_whatsapp", self.TEL, input={"nombre": "Nuevo Prospecto"})[1]
		self.assertEqual((r["created"], r["lead_name"]), (True, "Nuevo Prospecto"))
		frappe.get_doc({"doctype": "Lead", "first_name": "Otro ZZ", "email_id": "zz.ocupado@example.com"}).insert()
		for entrada, error in (({}, {"error": "falta_campo", "campo": "nombre"}),
		                       ({"nombre": "123"}, {"error": "nombre_invalido"}),
		                       ({"email": "no-es-correo"}, {"error": "email_invalido"}),
		                       ({"email": "zz.ocupado@example.com", "nombre": "Cambio ZZ"}, {"error": "email_en_uso"})):
			self.assertEqual(self.llamar("actualizar_lead_whatsapp", self.TEL, input=entrada)[1], error, entrada)
		self.assertEqual(frappe.db.get_value("Lead", r["lead"], "lead_name"), "Nuevo Prospecto")  # rolled back
		self.assertEqual(self.llamar("actualizar_lead_whatsapp", None, input={"nombre": "Ana ZZ"})[1],
		                 {"error": "falta_campo", "campo": "phone"})
		self.assertEqual(self.llamar("get_lead_por_telefono", self.TEL, usuario="Guest")[0], 403)


class TestCrmWhatsApp(BaseWhatsApp):
	"""instructions-26121711: Lead → Opportunity (Quotation / Cotizar) → Customer → Viaje → Cotizacion Transportista."""

	TEL = "+5215511110086"

	def lead(self, nombre="Guadalupe ZZ"):
		return self.llamar("registrar_lead_whatsapp", self.TEL, input={"nombre": nombre})[1]["lead"]

	def test_lead_a_oportunidad(self):
		self.assertEqual(self.llamar("convertir_lead_a_oportunidad", self.TEL)[1], {"error": "lead_no_encontrado"})
		lead = self.lead()
		status, r = self.llamar("convertir_lead_a_oportunidad", self.TEL)
		self.assertEqual(status, 200, r)
		self.assertEqual((r["ok"], r["lead"], r["created"], r["status"], r["sales_stage"], r["customer"]),
		                 (True, lead, True, "Quotation", whatsapp.ETAPA_COTIZAR, None))
		op = frappe.get_doc("Opportunity", r["opportunity"])
		self.assertEqual((op.opportunity_from, op.party_name, op.contact_mobile), ("Lead", lead, self.TEL))
		self.assertTrue(op.company)
		again = self.llamar("convertir_lead_a_oportunidad", "525511110086")[1]
		self.assertEqual((again["opportunity"], again["created"]), (op.name, False))
		self.assertEqual(frappe.db.count("Opportunity", {"party_name": lead}), 1)

	def test_oportunidad_a_customer(self):
		lead = self.lead()
		self.assertEqual(self.llamar("identify_contact", self.TEL)[1]["role"], "unknown")
		status, r = self.llamar("oportunidad_a_customer", self.TEL)
		self.assertEqual(status, 200, r)
		self.assertEqual((r["ok"], r["created"], r["lead"]), (True, True, lead))
		cliente = frappe.get_doc("Customer", r["customer"])
		self.assertEqual((cliente.customer_name, cliente.lead_name, cliente.opportunity_name, cliente.custom_whatsapp),
		                 ("Guadalupe ZZ", lead, r["opportunity"], self.TEL))
		self.assertTrue(cliente.customer_group and cliente.territory)
		self.assertEqual(frappe.db.get_value("Lead", lead, "status"), "Converted")
		i = self.llamar("identify_contact", self.TEL[1:])[1]
		self.assertEqual((i["role"], i["customer"], i["display_name"], i["lead"]), ("customer", cliente.name, "Guadalupe ZZ", lead))
		# identity also through the Lead's Contact, now linked to the Customer
		frappe.db.set_value("Customer", cliente.name, "custom_whatsapp", None)
		self.assertEqual(self.llamar("identify_contact", self.TEL)[1]["customer"], cliente.name)
		again = self.llamar("oportunidad_a_customer", self.TEL)[1]
		self.assertEqual((again["customer"], again["created"], again["opportunity"]), (cliente.name, False, r["opportunity"]))
		self.assertEqual(frappe.db.count("Customer", {"lead_name": lead}), 1)

	def test_conversion_sin_derechos_de_contact_para_el_bot(self):
		"""instructions-26122519: the role All lost Contact write (v1_4.contacto_permiso_rol_all) and the bot role holds
		no DocType rights, yet a Lead-only caller still becomes a Customer: the conversion writes the primary Contact,
		and a staff-made Address, itself with ignore_permissions on the Lead's own records (ERPNext's Customer.on_update
		"ensure" is a permission-checked save). Nothing is opened: the bot, the role All and a portal user keep no
		Contact create / write, and a user without the bot role cannot run the conversion."""
		lead = self.lead()
		contacto = frappe.db.get_value("Dynamic Link", {"parenttype": "Contact", "link_doctype": "Lead", "link_name": lead}, "parent")
		self.assertTrue(contacto)
		# staff completes the Lead's Contact: an e-mail (Customer.email_id is fetched from the primary Contact like
		# mobile_no, instructions-26122521) and a different first name (documented below)
		c = frappe.get_doc("Contact", contacto)
		c.add_email("guadalupe-zz@example.com", is_primary=1)
		c.first_name = "Lupita ZZ"
		c.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Contact", contacto, "email_id"), "guadalupe-zz@example.com")
		# an Address staff added to the Lead (owner Administrator, not the bot): the same "ensure" save on Address
		direccion = frappe.get_doc(
			{"doctype": "Address", "address_title": "Guadalupe ZZ", "address_type": "Billing", "address_line1": "Calle 1 ZZ",
			 "city": "Querétaro", "country": "Mexico", "links": [{"link_doctype": "Lead", "link_name": lead}]}
		).insert(ignore_permissions=True)
		self.assertNotEqual(frappe.db.get_value("Address", direccion.name, "owner"), BOT)
		self.assertFalse(frappe.has_permission("Contact", "write", user=BOT))
		self.assertFalse(frappe.has_permission("Address", "write", doc=direccion.name, user=BOT))
		status, r = self.llamar("oportunidad_a_customer", self.TEL)
		self.assertEqual(status, 200, r)
		cliente = frappe.get_doc("Customer", r["customer"])
		self.assertEqual((cliente.customer_primary_contact, cliente.customer_primary_address), (contacto, direccion.name))
		self.assertTrue(cliente.mobile_no)
		self.assertEqual(cliente.mobile_no, frappe.db.get_value("Contact", contacto, "mobile_no"))
		self.assertEqual(cliente.email_id, "guadalupe-zz@example.com")  # fetched from the primary Contact as well
		self.assertEqual(cliente.email_id, frappe.db.get_value("Contact", contacto, "email_id"))
		# current behaviour, documented (Comet's note): the Customer is named after the Lead (ERPNext maps lead_name),
		# the Contact's own first / last name is not copied when it differs; quoting does not depend on it
		self.assertEqual(cliente.customer_name, "Guadalupe ZZ")
		self.assertEqual(frappe.db.get_value("Contact", contacto, "first_name"), "Lupita ZZ")
		self.assertEqual(frappe.db.get_value("Contact", contacto, "is_primary_contact"), 1)
		self.assertEqual(frappe.db.get_value("Address", direccion.name, "is_primary_address"), 1)
		self.assertIn("Calle 1 ZZ", cliente.primary_address or "")
		for dt, dn in (("Contact", contacto), ("Address", direccion.name)):
			self.assertTrue(frappe.db.exists("Dynamic Link", {"parenttype": dt, "parent": dn, "link_doctype": "Customer", "link_name": cliente.name}), dt)
		self.assertEqual(frappe.db.get_value("Lead", lead, "status"), "Converted")
		# nothing opened: the bot still cannot create or edit a Contact outside the conversion
		self.assertFalse(frappe.has_permission("Contact", "write", user=BOT))
		self.assertFalse(frappe.has_permission("Contact", "create", user=BOT))
		frappe.set_user(BOT)
		try:
			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc({"doctype": "Contact", "first_name": "ZZ Bot directo", "links": [{"link_doctype": "Customer", "link_name": cliente.name}]}).insert()
			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc("Contact", contacto).save()
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []
		# the PR #7 restriction stays: the role All has neither create nor write on Contact, a portal user neither
		fila = frappe.db.get_value("Custom DocPerm", {"parent": "Contact", "role": "All", "permlevel": 0}, ["write", "create"], as_dict=True)
		self.assertIsNotNone(fila, "v1_4.contacto_permiso_rol_all has not run on this site")
		self.assertEqual((fila.write, fila.create), (0, 0))
		portal = "zz-portal-conversion@example.com"
		if not frappe.db.exists("User", portal):
			frappe.get_doc({"doctype": "User", "email": portal, "first_name": "ZZ Portal", "send_welcome_email": 0,
			                "user_type": "Website User", "roles": [{"role": "Customer"}]}).insert(ignore_permissions=True)
		self.assertFalse(frappe.has_permission("Contact", "create", user=portal))
		self.assertFalse(frappe.has_permission("Contact", "write", doc=contacto, user=portal))
		# a user without the bot role cannot run the conversion
		otro = "zz-sin-rol-conversion@example.com"
		if not frappe.db.exists("User", otro):
			frappe.get_doc({"doctype": "User", "email": otro, "first_name": "ZZ Sin Rol", "send_welcome_email": 0,
			                "user_type": "System User"}).insert(ignore_permissions=True)
		status, r = self.llamar("oportunidad_a_customer", self.TEL, usuario=otro)
		self.assertEqual((status, r.get("error")), (403, "no_autorizado"), r)

	def test_oportunidad_ajena_y_errores(self):
		self.assertEqual(self.llamar("oportunidad_a_customer", self.TEL)[1], {"error": "lead_no_encontrado"})
		self.assertEqual(self.llamar("oportunidad_a_customer", None)[1], {"error": "falta_campo", "campo": "phone"})
		self.llamar("registrar_lead_whatsapp", "+5215511110085", input={"nombre": "Otro ZZ"})
		ajena = self.llamar("convertir_lead_a_oportunidad", "+5215511110085")[1]["opportunity"]
		self.lead()
		self.assertEqual(self.llamar("oportunidad_a_customer", self.TEL, input={"opportunity": ajena})[1],
		                 {"error": "oportunidad_no_encontrada"})
		self.assertFalse(frappe.db.exists("Customer", {"customer_name": "Guadalupe ZZ"}))
		# an existing customer gets its Customer back
		r = self.llamar("oportunidad_a_customer", TEL_CLIENTE)[1]
		self.assertEqual((r["customer"], r["created"]), (self.cliente, False))

	def test_cotizar_desde_lead(self):
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=self.ruta(580)):
			self.assertEqual(self.llamar("cotizar_y_crear_viaje", self.TEL, input={"origen": "A", "destino": "B"})[1],
			                 {"error": "no_autorizado"})  # no Lead: still unknown
			lead = self.lead()
			cuerpo = {"origen": "Querétaro, Qro.", "destino": "Monterrey, N.L.", "tipo_de_unidad": self.unidad_con_costos(),
			          "fecha": add_days(today(), 5)}
			fallo = self.llamar("cotizar_y_crear_viaje", self.TEL, input={**cuerpo, "destino": "querétaro, qro."})[1]
			self.assertEqual(fallo, {"error": "origen_igual_destino"})
			self.assertFalse(frappe.db.exists("Customer", {"lead_name": lead}))  # rolled back with the quote
			status, r = self.llamar("cotizar_y_crear_viaje", self.TEL, input=cuerpo)
		self.assertEqual(status, 200, r)
		self.assertTrue(r["ok"] and r["customer_created"])
		viaje = frappe.get_doc("Viaje", r["viaje"])
		self.assertEqual((viaje.cliente, viaje.status), (r["customer"], "Abierto"))
		self.assertEqual(frappe.db.get_value("Customer", r["customer"], "lead_name"), lead)
		op = frappe.db.get_value("Customer", r["customer"], "opportunity_name")
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Opportunity", "reference_name": op,
		                                             "content": ["like", f"%{viaje.name}%"]}))
		# carriers bid on it as on any open trip
		ct = self.ofertar(viaje.name, self.t1, self.v1, 20000)
		self.assertEqual(ct.viaje, viaje.name)
		ct.aceptar()
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Asignado")
		with patch("enfa_marketplace.estimacion.calcular_ruta", return_value=self.ruta(580)):
			r2 = self.llamar("cotizar_y_crear_viaje", self.TEL, input=cuerpo)[1]
		self.assertEqual((r2["customer"], r2["customer_created"]), (r["customer"], False))


class TestEstadoOperativoCliente(BaseWhatsApp):
	"""estado_operativo_viaje (instructions-26121902): the customer asks where its trip is without a VIA-..."""

	def consultar(self, telefono=TEL_CLIENTE, **entrada):
		return self.llamar("estado_operativo_viaje", telefono, input=entrada)

	def test_un_viaje_adjudicado_por_telefono(self):
		viaje, gana, _ = self.viaje_aceptado()
		status, r = self.consultar()
		self.assertEqual(status, 200)
		self.assertEqual(
			{k: r[k] for k in ("viaje", "estado_operativo", "transportista", "cotizacion")},
			{"viaje": viaje.name, "estado_operativo": "Adjudicado", "transportista": f"{PREFIJO} Transp 1",
			 "cotizacion": gana.name},
		)
		self.assertIn("cotizacion_flete", r)
		self.assertRegex(r["fecha_actualizacion"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
		texto = json.dumps(r)
		for prohibido in ("tarifa", "comision", "estado_financiero", "precio"):
			self.assertNotIn(prohibido, texto)

	def test_viaje_explicito_propio_ajeno_y_no_adjudicado(self):
		viaje, _, _ = self.viaje_aceptado()
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.estado_operativo = "Cargado"
		doc.save()
		r = self.consultar(viaje=viaje.name)[1]
		self.assertEqual((r["viaje"], r["estado_operativo"]), (viaje.name, "Cargado"))
		abierto = self.crear_viaje()
		self.assertEqual(self.consultar(viaje=abierto.name)[1], {"error": "viaje_no_adjudicado", "estado": "Abierto"})
		self.assertEqual(self.consultar(viaje="VIA-NO-EXISTE")[1], {"error": "viaje_no_encontrado"})
		otro = self.crear_cliente(f"{PREFIJO} Otro Cliente")
		frappe.db.set_value("Customer", otro, "custom_whatsapp", TEL_DESCONOCIDO)
		self.assertEqual(self.consultar(TEL_DESCONOCIDO, viaje=viaje.name)[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(self.consultar(TEL_DESCONOCIDO)[1], {"error": "sin_viaje_adjudicado"})

	def test_sin_viaje_adjudicado(self):
		self.crear_viaje()  # open, not awarded
		self.assertEqual(self.consultar()[1], {"error": "sin_viaje_adjudicado"})
		self.assertEqual(self.consultar(TEL_T1)[1], {"error": "no_autorizado"})  # a carrier is not a customer

	def test_varios_viajes_lista_y_entregado_al_final(self):
		uno, _, _ = self.viaje_aceptado()
		dos, _, _ = self.viaje_aceptado(destino="Torreón, Coah.")
		r = self.consultar()[1]
		self.assertEqual(sorted(v["viaje"] for v in r["viajes"]), sorted([uno.name, dos.name]))
		self.assertEqual(
			set(r["viajes"][0]), {"viaje", "estado_operativo", "fecha_actualizacion", "transportista", "mensaje_estado"}
		)
		self.assertNotIn("tarifa", json.dumps(r))
		self.assertNotIn("comision", json.dumps(r))
		# a delivered trip is no longer "in progress": it moves behind the other one (option C, instructions-26121908)
		doc = frappe.get_doc("Viaje", dos.name)
		doc.estado_operativo = "Entregado"
		doc.save()
		self.assertEqual([v["viaje"] for v in self.consultar()[1]["viajes"]], [uno.name, dos.name])
		self.assertEqual(self.consultar(viaje=dos.name)[1]["estado_operativo"], "Entregado")  # explicit still works

	def test_mensaje_estado_por_cada_estado(self):
		"""instructions-26121903: a customer message for every state, from ENFA Settings (seeded by the patch)."""
		from enfa_marketplace.api.whatsapp import MENSAJE_ESTADO_NEUTRAL, mensaje_estado
		from enfa_marketplace.patches.v1_2.mensajes_estado_operativo import MENSAJES_INICIALES

		frappe.db.set_single_value("ENFA Settings", "mensajes_estado_operativo", MENSAJES_INICIALES)  # rolled back
		viaje, _, _ = self.viaje_aceptado()
		doc = frappe.get_doc("Viaje", viaje.name)
		vistos = set()
		for estado in doc.estados_operativos():
			if estado != doc.estado_operativo:
				doc.estado_operativo = estado
				doc.save()
			r = self.consultar(viaje=viaje.name)[1]
			self.assertEqual(r["estado_operativo"], estado)
			self.assertTrue(r["mensaje_estado"].strip(), estado)
			self.assertNotEqual(r["mensaje_estado"], MENSAJE_ESTADO_NEUTRAL, estado)
			vistos.add(r["mensaje_estado"])
			texto = json.dumps(r)
			for prohibido in ("tarifa", "comision", "estado_financiero"):
				self.assertNotIn(prohibido, texto)
			if estado == "Adjudicado":
				self.assertEqual(
					r["mensaje_estado"],
					f"Tu viaje fue adjudicado a {PREFIJO} Transp 1. Estamos coordinando la recolección.",
				)
		self.assertEqual(len(vistos), 8)  # one distinct message per state
		self.assertEqual(r["mensaje_estado"], "Tu carga fue entregada. Gracias por usar ENFA.")
		self.assertEqual(mensaje_estado(None, "X"), MENSAJE_ESTADO_NEUTRAL)
		self.assertEqual(mensaje_estado("", "X"), MENSAJE_ESTADO_NEUTRAL)

	def test_referencia_cot_y_cpq(self):
		"""instructions-26121904: the customer may cite the bid (COT-) or the quote (CPQ-) instead of the VIA-."""
		viaje, gana, pierde = self.viaje_aceptado()
		cpq = frappe.get_doc(
			{"doctype": "Cotizacion Flete", "cliente": self.cliente, "origen": "Saltillo, Coah.",
			 "destino": "Monterrey, NL", "tipo_de_unidad": self.unidad}
		)
		cpq.flags.ignore_mandatory = True
		cpq.insert()
		frappe.db.set_value("Cotizacion Flete", cpq.name, "viaje", viaje.name)
		for ref in (gana.name, pierde.name, cpq.name, f" {gana.name.lower()} "):
			r = self.consultar(viaje=ref)[1]
			self.assertEqual(r.get("viaje"), viaje.name, ref)
		self.assertEqual(self.consultar(viaje="COT-0000-00000")[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(self.consultar(viaje="CPQ-0000-00000")[1], {"error": "viaje_no_encontrado"})
		# another customer's references stay hidden
		otro = self.crear_cliente(f"{PREFIJO} Otro Cliente")
		frappe.db.set_value("Customer", otro, "custom_whatsapp", TEL_DESCONOCIDO)
		self.assertEqual(self.consultar(TEL_DESCONOCIDO, viaje=gana.name)[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(self.consultar(TEL_DESCONOCIDO, viaje=cpq.name)[1], {"error": "viaje_no_encontrado"})

	# option C (instructions-26121908): delivered trips of the last N days follow the in-progress ones

	CAMPOS_AJUSTE = {"dias": "dias_viajes_entregados_en_estado", "maximo": "estado_operativo_max_viajes"}

	def ajustar(self, **valores):
		"""ENFA Settings for this test only (rolled back with the savepoint): dias=..., maximo=..."""
		for clave, valor in valores.items():
			frappe.db.set_single_value("ENFA Settings", self.CAMPOS_AJUSTE[clave], valor)

	def sin_ajustes(self):
		"""As a site where the settings were never stored: the code falls back to 30 days / 10 trips."""
		frappe.db.delete("Singles", {"doctype": "ENFA Settings", "field": ["in", list(self.CAMPOS_AJUSTE.values())]})

	def entregar(self, viaje, hace_dias=0):
		"""Deliver the trip; with hace_dias its bitácora entry is dated back, as if delivered that many days ago."""
		doc = frappe.get_doc("Viaje", viaje.name)
		doc.estado_operativo = "Entregado"
		doc.save()
		if hace_dias:
			frappe.db.set_value(
				"Viaje Estado Log", doc.bitacora_operativa[-1].name, "fecha", add_days(now_datetime(), -hace_dias)
			)
		return doc

	def test_solo_entregado_responde_ese_viaje(self):
		"""A customer whose only awarded trip was already delivered still gets it (single shape, no prices)."""
		self.sin_ajustes()
		viaje, gana, _ = self.viaje_aceptado()
		self.entregar(viaje, hace_dias=2)
		status, r = self.consultar()
		self.assertEqual(status, 200)
		self.assertEqual((r["viaje"], r["estado_operativo"], r["cotizacion"]), (viaje.name, "Entregado", gana.name))
		self.assertTrue(r["mensaje_estado"].strip())
		self.assertRegex(r["fecha_actualizacion"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
		for prohibido in ("tarifa", "comision", "estado_financiero", "precio"):
			self.assertNotIn(prohibido, json.dumps(r))

	def test_en_curso_primero_entregados_recientes_despues_y_tope(self):
		en_curso, _, _ = self.viaje_aceptado()
		hace_5, _, _ = self.viaje_aceptado(destino="Torreón, Coah.")
		reciente, _, _ = self.viaje_aceptado(destino="Durango, Dgo.")
		self.entregar(hace_5, hace_dias=5)
		self.entregar(reciente)
		r = self.consultar()[1]
		self.assertEqual([v["viaje"] for v in r["viajes"]], [en_curso.name, reciente.name, hace_5.name])
		self.assertEqual([v["estado_operativo"] for v in r["viajes"]], ["Adjudicado", "Entregado", "Entregado"])
		self.assertNotIn("tarifa", json.dumps(r))
		# the cap keeps the in-progress trips and fills the rest with the most recent deliveries
		self.ajustar(maximo=2)
		self.assertEqual([v["viaje"] for v in self.consultar()[1]["viajes"]], [en_curso.name, reciente.name])
		self.ajustar(maximo=1)
		self.assertEqual(self.consultar()[1]["viaje"], en_curso.name)  # one trip → the single shape
		self.ajustar(maximo=0)  # 0 or empty = the default of 10
		self.assertEqual(len(self.consultar()[1]["viajes"]), 3)
		# several in-progress trips: the cap applies to them as well, earliest trip date first
		self.ajustar(maximo=2)
		tres, _, _ = self.viaje_aceptado(destino="Chihuahua, Chih.", fecha=add_days(today(), 1))
		self.assertEqual([v["viaje"] for v in self.consultar()[1]["viajes"]], [tres.name, en_curso.name])

	def test_entregados_fuera_de_ventana_y_dias_cero(self):
		self.sin_ajustes()
		en_curso, _, _ = self.viaje_aceptado()
		viejo, _, _ = self.viaje_aceptado(destino="Torreón, Coah.")
		self.entregar(viejo, hace_dias=31)
		self.assertEqual(self.consultar()[1]["viaje"], en_curso.name)  # 31 days ago is outside the 30-day default
		self.ajustar(dias=45)
		self.assertEqual([v["viaje"] for v in self.consultar()[1]["viajes"]], [en_curso.name, viejo.name])
		self.ajustar(dias=0)
		self.assertEqual(self.consultar()[1]["viaje"], en_curso.name)  # 0 = delivered trips never listed
		frappe.db.set_value("Viaje", en_curso.name, "status", "Cancelado")
		self.assertEqual(self.consultar()[1], {"error": "sin_viaje_adjudicado"})
		self.assertEqual(self.consultar(viaje=viejo.name)[1]["estado_operativo"], "Entregado")  # by reference: always

	def test_fecha_de_entrega_sin_bitacora(self):
		"""Trips delivered before the bitácora existed (backfilled): fecha_entrega dates them, else modified."""
		from enfa_marketplace.api.whatsapp import _fecha_entregado

		self.sin_ajustes()
		viaje, _, _ = self.viaje_aceptado()
		self.entregar(viaje)
		frappe.db.delete("Viaje Estado Log", {"parent": viaje.name})
		frappe.db.set_value("Viaje", viaje.name, "fecha_entrega", add_days(today(), -40), update_modified=False)
		self.assertEqual(_fecha_entregado(frappe.get_doc("Viaje", viaje.name)), get_datetime(add_days(today(), -40)))
		self.assertEqual(self.consultar()[1], {"error": "sin_viaje_adjudicado"})  # 40 days ago: outside the window
		frappe.db.set_value("Viaje", viaje.name, "fecha_entrega", None, update_modified=False)
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual(_fecha_entregado(doc), get_datetime(doc.modified))
		self.assertEqual(self.consultar()[1]["viaje"], viaje.name)  # modified is recent


TEL_DOBLE = "+5215511110004"  # a customer's number that also stands for carrier 1 without being its WhatsApp line


class TestAvisoClienteTransportista(BaseWhatsApp):
	"""notificar_cambio_estado_transportista + rol_de_contacto (instructions-26122010): a customer whose number also
	stands for a carrier reports a status phrase about that carrier's trip and does not capture it itself; the
	carrier is notified (hook, else Kapso's Cloud API from ENFA Settings) and the Viaje keeps the trace."""

	ADMIN = "enfa-v5-admin-t1@test.enfa"

	def setUp(self):
		super().setUp()
		self.cliente2 = self.crear_cliente(f"{PREFIJO} Cliente Doble")
		frappe.db.set_value("Customer", self.cliente2, "custom_whatsapp", TEL_DOBLE)
		if not frappe.db.exists("User", self.ADMIN):
			frappe.get_doc(
				{"doctype": "User", "email": self.ADMIN, "first_name": "Admin Transp 1", "user_type": "Website User",
				 "send_welcome_email": 0, "mobile_no": TEL_DOBLE}
			).insert(ignore_permissions=True)
		frappe.db.set_value("User", self.ADMIN, {"mobile_no": TEL_DOBLE, "enabled": 1, "custom_transportista": self.t1})

	def notificar(self, telefono=TEL_DOBLE, **entrada):
		return self.llamar("notificar_cambio_estado_transportista", telefono, input=entrada)

	def configurar_kapso(self, plantilla=None):
		ajustes = frappe.get_single("ENFA Settings")
		ajustes.kapso_api_url = "https://kapso.test/meta/whatsapp/v24.0/"
		ajustes.kapso_phone_number_id = "123456789012345"
		ajustes.kapso_api_key = "llave-kapso-de-prueba"
		ajustes.kapso_plantilla_aviso_transportista = plantilla
		ajustes.flags.ignore_permissions = True
		ajustes.save()
		from enfa_marketplace.tests.canales_pruebas import fijar_canal

		fijar_canal("canal_envios", "+15559020200", phone_number_id="123456789012345", entorno="sandbox", activo=1)
		frappe.clear_cache(doctype="ENFA Settings")

	def respuesta_kapso(self):
		respuesta = MagicMock()
		respuesta.raise_for_status.return_value = None
		respuesta.content = b'{"messages": [{"id": "wamid.PRUEBA"}]}'
		respuesta.json.return_value = {"messaging_product": "whatsapp", "messages": [{"id": "wamid.PRUEBA"}]}
		return respuesta

	def test_rol_de_contacto(self):
		rol = lambda telefono: self.llamar("rol_de_contacto", telefono)[1]  # noqa: E731
		self.assertEqual(rol(TEL_DESCONOCIDO), {"cliente": False, "carrier": False, "transportista": None, "vinculo": None})
		self.assertEqual(rol(TEL_CLIENTE), {"cliente": True, "carrier": False, "transportista": None, "vinculo": None})
		self.assertEqual(rol(TEL_T1), {"cliente": False, "carrier": True, "transportista": self.t1, "vinculo": "whatsapp"})
		self.assertEqual(rol(TEL_DOBLE), {"cliente": True, "carrier": True, "transportista": self.t1, "vinculo": "usuario"})
		# a disabled admin user no longer links; the carrier whose commission customer is this Customer does
		frappe.db.set_value("User", self.ADMIN, "enabled", 0)
		self.assertEqual(rol(TEL_DOBLE)["carrier"], False)
		frappe.db.set_value("Supplier", self.t2, "custom_cliente_comision", self.cliente2)
		self.assertEqual(rol(TEL_DOBLE), {"cliente": True, "carrier": True, "transportista": self.t2, "vinculo": "cliente_comision"})
		frappe.db.set_value("Supplier", self.t2, "disabled", 1)
		self.assertEqual(rol(TEL_DOBLE)["carrier"], False)

	def test_rol_viaje_para_telefono(self):
		estados = ["Adjudicado", "En camino a recolección", "En espera de carga", "Cargado", "En camino a destino",
		           "En destino", "Descargando", "Entregado"]
		rol = lambda telefono, **entrada: self.llamar("rol_viaje_para_telefono", telefono, input=entrada)[1]  # noqa: E731
		viaje, gana, _ = self.viaje_aceptado()
		# the double-role number: not its trip as a customer, but awarded to the carrier it stands for
		self.assertEqual(
			rol(TEL_DOBLE, viaje=viaje.name),
			{"viaje": viaje.name, "es_viaje_del_cliente": False, "asignado_al_transportista_vinculado": True,
			 "transportista": self.t1, "estado_operativo": "Adjudicado", "siguientes": estados[1:]},
		)
		# the owner, through the bid's COT- reference: its trip, no carrier link
		r = rol(TEL_CLIENTE, viaje=gana.name)
		self.assertEqual((r["viaje"], r["es_viaje_del_cliente"], r["asignado_al_transportista_vinculado"], r["transportista"]),
		                 (viaje.name, True, False, self.t1))
		# the carrier's own line is linked too (vinculo whatsapp); the losing bidder and a stranger learn nothing
		self.assertEqual(rol(TEL_T1, viaje=viaje.name)["asignado_al_transportista_vinculado"], True)
		for telefono in (TEL_T2, TEL_DESCONOCIDO):
			self.assertEqual(rol(telefono, viaje=viaje.name), {"error": "no_autorizado"}, telefono)
		self.assertEqual(rol(TEL_DESCONOCIDO, viaje="VIA-NO-EXISTE"), {"error": "no_autorizado"})  # unknown number first
		self.assertEqual(rol(TEL_CLIENTE, viaje="VIA-NO-EXISTE"), {"error": "viaje_no_encontrado"})
		self.assertEqual(rol(TEL_CLIENTE), {"error": "falta_campo", "campo": "viaje"})
		# the owner's trip that is not awarded yet: nothing to report on
		abierto = self.crear_viaje()
		self.assertEqual(
			rol(TEL_CLIENTE, viaje=abierto.name),
			{"viaje": abierto.name, "es_viaje_del_cliente": True, "asignado_al_transportista_vinculado": False,
			 "transportista": None, "estado_operativo": None, "siguientes": []},
		)
		self.assertEqual(rol(TEL_DOBLE, viaje=abierto.name), {"error": "no_autorizado"})
		# states follow the carrier's reports; nothing follows Entregado or a cancellation
		self.llamar("actualizar_estado_operativo_carrier", TEL_T1, input={"viaje": viaje.name, "estado": "Descargando"})
		r = rol(TEL_DOBLE, viaje=viaje.name)
		self.assertEqual((r["estado_operativo"], r["siguientes"]), ("Descargando", ["Entregado"]))
		self.llamar("actualizar_estado_operativo_carrier", TEL_T1, input={"viaje": viaje.name, "estado": "Entregado"})
		self.assertEqual(rol(TEL_DOBLE, viaje=viaje.name)["siguientes"], [])
		# the double-role number's own trip awarded to its carrier: both flags (the router keeps it info-only)
		propio, _, _ = self.viaje_aceptado(cliente=self.cliente2)
		frappe.db.set_value("Viaje", propio.name, "status", "Cancelado")
		r = rol(TEL_DOBLE, viaje=propio.name)
		self.assertEqual((r["es_viaje_del_cliente"], r["asignado_al_transportista_vinculado"], r["siguientes"]), (True, True, []))
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).bitacora_operativa), 3)  # lookups write nothing

	def test_notifica_por_kapso_y_registra(self):
		self.configurar_kapso()
		viaje, _, _ = self.viaje_aceptado()
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta_kapso()) as post:
			status, r = self.notificar(
				viaje=viaje.name, estado_reportado="en camino a destino", nota=" Lo dijo el chofer ", nombre_cliente="Maxicorte 🚚",
				phone_cliente=TEL_CLIENTE,  # an agent argument: ignored, the body-root phone decides
			)
		self.assertEqual(
			(status, r),
			(200, {"ok": True, "viaje": viaje.name, "transportista": self.t1, "notificado": True, "estado_actual": "Adjudicado",
			       "canal": "kapso", "motivo": None}),
		)
		self.assertEqual(post.call_count, 1)
		url, kwargs = post.call_args[0][0], post.call_args[1]
		self.assertEqual(url, "https://kapso.test/meta/whatsapp/v24.0/123456789012345/messages")
		self.assertEqual(kwargs["headers"]["X-API-Key"], "llave-kapso-de-prueba")
		cuerpo = kwargs["json"]
		self.assertEqual((cuerpo["messaging_product"], cuerpo["to"], cuerpo["type"]), ("whatsapp", TEL_T1.lstrip("+"), "text"))
		texto = cuerpo["text"]["body"]
		for esperado in ("Maxicorte 🚚", viaje.name, "Saltillo, Coah. → Monterrey, NL", "Estado actual: Adjudicado",
		                 "«En camino a destino»", "En camino a recolección, En espera de carga"):
			self.assertIn(esperado, texto)
		self.assertNotIn(TEL_T1, texto)
		# trace: a bitácora row without a state change, and the same text as a Comment; the log names the Customer
		doc = frappe.get_doc("Viaje", viaje.name)
		self.assertEqual(doc.estado_operativo, "Adjudicado")
		filas = doc.bitacora_operativa
		self.assertEqual(len(filas), 2)
		fila = filas[-1]
		self.assertEqual(
			(fila.estado_anterior, fila.estado_nuevo, fila.origen, fila.correccion, fila.usuario),
			("Adjudicado", "Adjudicado", f"Aviso cliente WhatsApp {TEL_DOBLE}", 0, BOT),
		)
		self.assertIn(f"{PREFIJO} Cliente Doble", fila.nota)
		self.assertIn("estado reportado: En camino a destino", fila.nota)
		self.assertIn("nota: Lo dijo el chofer", fila.nota)
		self.assertIn(f"transportista {self.t1} notificado", fila.nota)
		self.assertNotIn("Maxicorte", fila.nota)
		comentarios = frappe.get_all(
			"Comment", filters={"reference_doctype": "Viaje", "reference_name": viaje.name, "comment_type": "Comment"}, pluck="content"
		)
		self.assertEqual(comentarios, [fila.nota])
		# a reference instead of the VIA, a free phrase instead of a state, and the Customer's name when no display name
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta_kapso()) as post:
			r = self.notificar(viaje=frappe.db.get_value("Cotizacion Transportista", {"viaje": viaje.name, "status": "Aceptada"}),
			                   estado_reportado="ya está en camino al destino")[1]
		self.assertEqual((r["ok"], r["viaje"]), (True, viaje.name))
		texto = post.call_args[1]["json"]["text"]["body"]
		self.assertIn(f"{PREFIJO} Cliente Doble reporta", texto)
		self.assertIn("«ya está en camino al destino»", texto)

	def test_plantilla_kapso_y_nombre_del_contexto(self):
		self.configurar_kapso(plantilla="enfa_aviso_cliente")
		viaje, _, _ = self.viaje_aceptado()
		with patch("enfa_marketplace.kapso.requests.post", return_value=self.respuesta_kapso()) as post:
			r = self.notificar(viaje=viaje.name, context={"contact": {"wa_id": TEL_DOBLE.lstrip("+"), "name": "Maxicorte"}})[1]
		self.assertEqual((r["notificado"], r["canal"]), (True, "kapso"))
		cuerpo = post.call_args[1]["json"]
		self.assertEqual(cuerpo["type"], "template")
		self.assertEqual(cuerpo["template"]["name"], "enfa_aviso_cliente")
		self.assertEqual(cuerpo["template"]["language"]["code"], "es_MX")
		parametros = [p["text"] for p in cuerpo["template"]["components"][0]["parameters"]]
		self.assertEqual(parametros, ["Maxicorte", viaje.name, "Adjudicado", "-"])

	def test_hook_antes_que_kapso_y_mensaje_configurable(self):
		self.configurar_kapso()
		frappe.db.set_single_value("ENFA Settings", "mensaje_aviso_cliente_transportista",
		                           "Hola {cliente}: {viaje} está {estado_actual} [{estado_reportado}] → {siguientes} {otro}")
		frappe.clear_cache(doctype="ENFA Settings")
		viaje, _, _ = self.viaje_aceptado()
		self.llamar("actualizar_estado_operativo_carrier", TEL_T1, input={"viaje": viaje.name, "estado": "Descargando"})
		llamadas = []
		original = frappe.get_hooks

		def hooks(nombre=None, *a, **kw):
			return ["enfa_marketplace.tests.test_whatsapp_api.sender_prueba"] if nombre == "enfa_whatsapp_sender" else original(nombre, *a, **kw)

		with patch("frappe.get_hooks", side_effect=hooks), patch(
			"enfa_marketplace.tests.test_whatsapp_api.sender_prueba", side_effect=lambda **kw: llamadas.append(kw)
		), patch("enfa_marketplace.kapso.requests.post") as post:
			r = self.notificar(viaje=viaje.name, estado_reportado="Entregado", nombre_cliente="Maxicorte")[1]
		self.assertEqual((r["notificado"], r["canal"], r["estado_actual"]), (True, "hook", "Descargando"))
		post.assert_not_called()
		self.assertEqual(len(llamadas), 1)
		c = llamadas[0]
		self.assertEqual((c["viaje"].name, c["destinatario"].name, c["plantilla"]), (viaje.name, self.t1, "enfa_aviso_cliente_estado"))
		self.assertEqual(c["parametros"], ["Maxicorte", viaje.name, "Descargando", "Entregado"])
		self.assertEqual(c["variables"]["texto"], f"Hola Maxicorte: {viaje.name} está Descargando [Entregado] → Entregado {{otro}}")

	def test_sin_canal_y_error_de_envio(self):
		viaje, _, _ = self.viaje_aceptado()
		with patch("enfa_marketplace.kapso.requests.post") as post:
			r = self.notificar(viaje=viaje.name)[1]
		post.assert_not_called()
		self.assertEqual((r["ok"], r["notificado"], r["canal"], r["motivo"]), (True, False, None, "sin_canal_salida"))
		filas = frappe.get_doc("Viaje", viaje.name).bitacora_operativa
		self.assertEqual(len(filas), 2)
		self.assertIn(f"transportista {self.t1} no notificado", filas[-1].nota)
		self.configurar_kapso()
		# frappe.log_error persists outside the test transaction: assert the call instead of leaving rows on the site
		with patch("enfa_marketplace.kapso.requests.post", side_effect=requests.Timeout()), patch(
			"frappe.log_error"
		) as log_error:
			r = self.notificar(viaje=viaje.name)[1]
		self.assertEqual((r["notificado"], r["motivo"]), (False, "error_envio"))
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).bitacora_operativa), 3)
		log_error.assert_called_once()
		self.assertEqual(log_error.call_args.kwargs["title"], f"ENFA aviso {viaje.name} → {self.t1}")

	def test_errores(self):
		self.configurar_kapso()
		viaje, _, _ = self.viaje_aceptado()
		with patch("enfa_marketplace.kapso.requests.post") as post:
			self.assertEqual(self.notificar()[1], {"error": "falta_campo", "campo": "viaje"})
			for telefono in (TEL_DESCONOCIDO, TEL_CLIENTE):  # unknown number; a customer whose number stands for no carrier
				self.assertEqual(self.notificar(telefono, viaje=viaje.name)[1], {"error": "no_autorizado"}, telefono)
			self.assertEqual(self.notificar(viaje="VIA-NO-EXISTE")[1], {"error": "viaje_no_encontrado"})
			abierto = self.crear_viaje()  # not awarded: nobody's
			self.assertEqual(self.notificar(viaje=abierto.name)[1], {"error": "no_autorizado"})
			frappe.db.set_value("Supplier", self.t1, "custom_whatsapp", None)
			self.assertEqual(
				self.notificar(viaje=viaje.name)[1], {"error": "transportista_sin_whatsapp", "transportista": self.t1}
			)
		post.assert_not_called()
		self.assertEqual(len(frappe.get_doc("Viaje", viaje.name).bitacora_operativa), 1)  # errors leave no trace


class TestEstadoOperativoCarrier(BaseWhatsApp):
	"""actualizar_estado_operativo_carrier (Task 4, instructions-26122004): the awarded carrier reports its trip's
	state over WhatsApp; the phone identifies it, the state machine and the bitácora row are the portal's."""

	ESTADOS = ["Adjudicado", "En camino a recolección", "En espera de carga", "Cargado", "En camino a destino",
	           "En destino", "Descargando", "Entregado"]

	def actualizar(self, telefono=TEL_T1, **entrada):
		return self.llamar("actualizar_estado_operativo_carrier", telefono, input=entrada)

	def bitacora(self, viaje):
		return frappe.get_doc("Viaje", viaje).bitacora_operativa

	def test_avanza_salta_y_registra(self):
		viaje, _, _ = self.viaje_aceptado()
		status, r = self.actualizar(viaje=viaje.name, estado="En camino a recolección", nota="  Saliendo del patio  ")
		self.assertEqual(
			(status, r),
			(200, {"ok": True, "viaje": viaje.name, "estado": "En camino a recolección", "siguiente": "En espera de carga"}),
		)
		filas = self.bitacora(viaje.name)
		self.assertEqual(len(filas), 2)  # Adjudicado at acceptance, then this change
		fila = filas[-1]
		self.assertEqual(
			(fila.estado_anterior, fila.estado_nuevo, fila.nota, fila.usuario, fila.origen, fila.correccion),
			("Adjudicado", "En camino a recolección", "Saliendo del patio", BOT, f"WhatsApp {TEL_T1}", 0),
		)
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "En Transito")
		# skipping ahead is a forward move; without nota the row has none
		r = self.actualizar(viaje=viaje.name, estado="En destino")[1]
		self.assertEqual((r["estado"], r["siguiente"]), ("En destino", "Descargando"))
		filas = self.bitacora(viaje.name)
		self.assertEqual((len(filas), filas[-1].estado_anterior, filas[-1].nota), (3, "En camino a recolección", None))
		# the last state delivers the trip, and the customer sees it at once
		r = self.actualizar(viaje=viaje.name, estado="Entregado", nota="Firmado por el almacenista")[1]
		self.assertEqual(r, {"ok": True, "viaje": viaje.name, "estado": "Entregado", "siguiente": None})
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "status"), "Entregado")
		self.assertEqual(self.bitacora(viaje.name)[-1].nota, "Firmado por el almacenista")
		cliente = self.llamar("estado_operativo_viaje", TEL_CLIENTE, input={"viaje": viaje.name})[1]
		self.assertEqual(cliente["estado_operativo"], "Entregado")
		# the four keys and nothing else, never a price
		self.assertEqual(set(r), {"ok", "viaje", "estado", "siguiente"})
		for prohibido in ("tarifa", "comision", "estado_financiero", "precio"):
			self.assertNotIn(prohibido, json.dumps(r))

	def test_normaliza_mayusculas_y_acentos(self):
		viaje, _, _ = self.viaje_aceptado()
		for texto, canonico in (("en camino a recoleccion", "En camino a recolección"), ("CARGADO", "Cargado"),
		                        ("  en   destino ", "En destino"), ("DESCARGÁNDO", "Descargando")):
			self.assertEqual(self.actualizar(viaje=viaje.name, estado=texto)[1]["estado"], canonico, texto)
		self.assertEqual(
			[f.estado_nuevo for f in self.bitacora(viaje.name)],
			["Adjudicado", "En camino a recolección", "Cargado", "En destino", "Descargando"],
		)

	def test_transicion_invalida_y_mismo_estado(self):
		viaje, _, _ = self.viaje_aceptado()
		self.actualizar(viaje=viaje.name, estado="Cargado")
		self.assertEqual(
			self.actualizar(viaje=viaje.name, estado="En espera de carga")[1],
			{"error": "transicion_invalida", "estado_actual": "Cargado", "estado_solicitado": "En espera de carga",
			 "siguientes": ["En camino a destino", "En destino", "Descargando", "Entregado"]},
		)
		filas = len(self.bitacora(viaje.name))
		self.assertEqual(
			self.actualizar(viaje=viaje.name, estado="cargado")[1],
			{"ok": True, "viaje": viaje.name, "estado": "Cargado", "siguiente": "En camino a destino"},
		)
		self.assertEqual(len(self.bitacora(viaje.name)), filas)  # same state: no new row
		frappe.db.set_value("Viaje", viaje.name, "status", "Cancelado")
		self.assertEqual(
			self.actualizar(viaje=viaje.name, estado="Entregado")[1],
			{"error": "transicion_invalida", "estado_actual": "Cargado", "estado_solicitado": "Entregado", "siguientes": []},
		)
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "estado_operativo"), "Cargado")

	def test_no_autorizado_no_encontrado_y_estado_invalido(self):
		viaje, _, _ = self.viaje_aceptado()
		for telefono in (TEL_DESCONOCIDO, TEL_T2, TEL_CLIENTE):  # unknown number, the losing bidder, a customer
			self.assertEqual(
				self.actualizar(telefono, viaje=viaje.name, estado="Cargado"), (200, {"error": "no_autorizado"}), telefono
			)
		abierto = self.crear_viaje()  # not awarded: nobody's
		self.assertEqual(self.actualizar(viaje=abierto.name, estado="Cargado")[1], {"error": "no_autorizado"})
		self.assertEqual(self.actualizar(viaje="VIA-NO-EXISTE", estado="Cargado")[1], {"error": "viaje_no_encontrado"})
		self.assertEqual(self.actualizar(viaje=viaje.name)[1], {"error": "falta_campo", "campo": "estado"})
		self.assertEqual(self.actualizar(estado="Cargado")[1], {"error": "falta_campo", "campo": "viaje"})
		r = self.actualizar(viaje=viaje.name, estado="Volando")[1]
		self.assertEqual(r, {"error": "estado_invalido", "estado": "Volando", "estados": self.ESTADOS})
		self.assertEqual(len(r["estados"]), 8)
		self.assertEqual(frappe.db.get_value("Viaje", viaje.name, "estado_operativo"), "Adjudicado")
		self.assertEqual(len(self.bitacora(viaje.name)), 1)


class TestReferidos(BaseWhatsApp):
	"""instructions-26122201/04: referral promotion on registrar_lead_whatsapp ("Ref: REF-<telefono>")."""

	CODIGO = "REF-5215511110001"  # TEL_CLIENTE's code
	NUEVO, NUEVO2, NUEVO3 = "+5215511110071", "+5215511110072", "+5215511110073"
	RESUMEN = ("custom_referidos_count", "custom_dias_promocion_acumulados", "custom_promocion_free_hasta")

	def setUp(self):
		super().setUp()
		self.configurar(dias=5, tope=0)
		for doctype, nombre in (("Customer", self.cliente), ("Supplier", self.t1)):
			frappe.db.set_value(doctype, nombre, dict.fromkeys(self.RESUMEN[:2], 0) | {self.RESUMEN[2]: None},
			                    update_modified=False)

	def configurar(self, dias, tope):
		frappe.db.set_single_value("ENFA Settings", "dias_promocion_por_referido", dias)
		frappe.db.set_single_value("ENFA Settings", "tope_dias_promocion_referidos", tope)
		frappe.clear_cache(doctype="ENFA Settings")

	def registrar(self, telefono, **entrada):
		status, r = self.llamar("registrar_lead_whatsapp", telefono, input=entrada)
		self.assertEqual(status, 200, r)
		return r

	def resumen(self, doctype, nombre):
		v = frappe.db.get_value(doctype, nombre, self.RESUMEN, as_dict=True)
		return (v.custom_referidos_count, v.custom_dias_promocion_acumulados,
		        str(v.custom_promocion_free_hasta) if v.custom_promocion_free_hasta else None)

	def promocion(self, r):
		return (r["promocion_aplicada"], r["dias_acreditados"], r["motivo"], r["referido_por"], r["referidor_tipo"])

	def test_codigos(self):
		for valor in ("REF-5215511110001", "ref-5215511110001", "Ref: REF-5215511110001", "REF 52 1551 111 0001",
		              "+5215511110001", "52-1551-111-0001", "Hola, quiero cotizar un flete Ref: REF-+5215511110001 gracias",
		              "Ref:REF_5215511110001."):
			self.assertEqual(referidos.normalizar_codigo(valor), self.CODIGO, valor)
		for valor in ("", None, "REF-123", "hola", "REF-", "12345", "PREF-5215511110001", "REF-52155111100011234"):
			self.assertIsNone(referidos.normalizar_codigo(valor), valor)
		# a bare number is a code only when it is the code itself, never inside the message
		self.assertIsNone(referidos.extraer_codigo("mi número es 5215511110001"))
		self.assertEqual(referidos.codigo_de("+52 1 55 1111 0001"), self.CODIGO)

	def test_acredita_y_extiende_la_ventana(self):
		# an expired window restarts from today
		frappe.db.set_value("Customer", self.cliente, "custom_promocion_free_hasta", add_days(today(), -3), update_modified=False)
		r = self.registrar(self.NUEVO, codigo_referido=self.CODIGO, mensaje="Hola")
		self.assertEqual((r["ok"], r["created"], r["codigo_referido"]), (True, True, self.CODIGO))
		self.assertEqual(self.promocion(r), (True, 5, None, self.cliente, "Customer"))
		hasta = add_days(today(), 5)
		self.assertEqual(r["promocion_free_hasta"], hasta)
		self.assertEqual(self.resumen("Customer", self.cliente), (1, 5, hasta))
		fila = frappe.get_doc("Referido Promocion", r["referido_promocion"])
		self.assertEqual((fila.estado, fila.referidor_tipo, fila.referidor, fila.referidor_telefono, fila.referido_telefono,
		                  fila.referido_lead, fila.referido_contact, fila.dias_acreditados, str(fila.promocion_free_hasta), fila.origen),
		                 ("Acreditado", "Customer", self.cliente, "5215511110001", "5215511110071", r["lead"], r["contact"], 5,
		                  hasta, "WhatsApp link"))
		self.assertTrue(fila.fecha_acreditacion)
		# the code inside the first message, 52 variant without the legacy 1: the same referrer; the window extends
		# from its current end
		r2 = self.registrar(self.NUEVO2, mensaje="Hola, quiero cotizar un flete Ref: REF-525511110001")
		self.assertEqual((r2["created"], self.promocion(r2), r2["promocion_free_hasta"]),
		                 (True, (True, 5, None, self.cliente, "Customer"), add_days(today(), 10)))
		self.assertEqual(self.resumen("Customer", self.cliente), (2, 10, add_days(today(), 10)))
		# the same registration reported again (a retry): the credit stands, nothing is added
		r3 = self.registrar(self.NUEVO, codigo_referido=self.CODIGO)
		self.assertEqual((r3["created"], self.promocion(r3), r3["referido_promocion"]),
		                 (False, (True, 5, "ya_acreditado", self.cliente, "Customer"), r["referido_promocion"]))
		self.assertEqual(self.resumen("Customer", self.cliente), (2, 10, add_days(today(), 10)))
		self.assertEqual(frappe.db.count("Referido Promocion", {"referido_telefono": "5215511110071"}), 1)
		# without a code: the normal flow, the same keys
		r4 = self.registrar(self.NUEVO3)
		self.assertEqual((r4["created"], self.promocion(r4), r4["codigo_referido"], r4["referido_promocion"]),
		                 (True, (False, 0, "sin_codigo", None, None), None, None))
		self.assertEqual(frappe.db.count("Referido Promocion", {"referido_telefono": "5215511110073"}), 0)

	def test_transportista_como_referidor(self):
		r = self.registrar(self.NUEVO, codigo_referido=TEL_T1)  # the bare number is accepted as the code
		self.assertEqual((r["codigo_referido"], self.promocion(r)), ("REF-5215511110002", (True, 5, None, self.t1, "Supplier")))
		self.assertEqual(self.resumen("Supplier", self.t1), (1, 5, add_days(today(), 5)))
		self.assertEqual(self.resumen("Customer", self.cliente), (0, 0, None))

	def test_rechazos_sin_fallar_el_registro(self):
		self.registrar("+5215511110074")  # a Lead only: not a referrer yet
		for codigo, motivo in (("REF-123", "codigo_invalido"), ("REF-5215511110098", "referidor_no_encontrado"),
		                       ("REF-5215511110074", "referidor_no_valido")):
			r = self.registrar(self.NUEVO, codigo_referido=codigo)
			self.assertEqual((r["ok"], bool(r["lead"]), self.promocion(r)[:4]), (True, True, (False, 0, motivo, None)), codigo)
		# the customer's own number with its own code
		r = self.registrar(TEL_CLIENTE, codigo_referido=self.CODIGO)
		self.assertEqual(self.promocion(r), (False, 0, "auto_referido", self.cliente, "Customer"))
		# NUEVO exists since its first call above: an existing number is never credited
		r = self.registrar(self.NUEVO, codigo_referido=self.CODIGO)
		self.assertEqual((r["created"], self.promocion(r)), (False, (False, 0, "referido_existente", self.cliente, "Customer")))
		# a number already credited to one referrer cannot be credited to another
		self.assertEqual(self.promocion(self.registrar(self.NUEVO2, codigo_referido=self.CODIGO))[:2], (True, 5))
		r = self.registrar(self.NUEVO2, codigo_referido=TEL_T1)
		self.assertEqual(self.promocion(r), (False, 0, "referido_duplicado", self.t1, "Supplier"))
		self.assertEqual((self.resumen("Customer", self.cliente), self.resumen("Supplier", self.t1)),
		                 ((1, 5, add_days(today(), 5)), (0, 0, None)))
		# every attempt with a code is kept with its reason
		self.assertEqual(frappe.get_all("Referido Promocion", filters={"referido_telefono": "5215511110071"}, pluck="motivo",
		                                order_by="name"),
		                 ["codigo_invalido", "referidor_no_encontrado", "referidor_no_valido", "referido_existente"])
		self.assertEqual(frappe.db.get_value("Referido Promocion", {"referido_telefono": "5215511110001"}, ["estado", "motivo"]),
		                 ("Rechazado", "auto_referido"))

	def test_tope_y_promocion_desactivada(self):
		self.configurar(dias=5, tope=7)
		self.assertEqual(self.promocion(self.registrar(self.NUEVO, codigo_referido=self.CODIGO))[:2], (True, 5))
		r = self.registrar(self.NUEVO2, codigo_referido=self.CODIGO)  # only the days left under the cap
		self.assertEqual((self.promocion(r)[:3], r["promocion_free_hasta"]), ((True, 2, None), add_days(today(), 7)))
		self.assertEqual(self.promocion(self.registrar(self.NUEVO3, codigo_referido=self.CODIGO))[:3], (False, 0, "tope_alcanzado"))
		self.assertEqual(self.resumen("Customer", self.cliente), (2, 7, add_days(today(), 7)))
		self.configurar(dias=0, tope=0)
		r = self.registrar("+5215511110075", codigo_referido=self.CODIGO)
		self.assertEqual(self.promocion(r)[:3], (False, 0, "promocion_desactivada"))
		self.assertEqual(frappe.db.get_value("Referido Promocion", {"referido_telefono": "5215511110075"}, "estado"), "Rechazado")

	def test_codigo_en_raiz_con_input_intacto(self):
		# Kapso's shape today, {phone, input: {nombre, origen, folio, transportista_slug}}, plus codigo_referido at the
		# root (26122205): the existing fields keep their behaviour and the code is read the same from root or input
		frappe.db.set_value("Supplier", self.t1, {"custom_slug": "zz-ref-slug", "custom_public_enabled": 1})
		status, r = self.llamar("registrar_lead_whatsapp", self.NUEVO, codigo_referido=self.CODIGO,
		                        input={"nombre": "Prospecto Raíz", "origen": "Widget", "folio": "KOR-NOEXIS",
		                               "transportista_slug": "ZZ-REF-SLUG"})
		self.assertEqual(status, 200)
		self.assertEqual((r["created"], r["lead_name"], r["origen_widget"], r["folio"], r["folio_error"], r["transportista_slug"]),
		                 (True, "Prospecto Raíz", "Widget", None, "folio_no_encontrado", "zz-ref-slug"))
		self.assertEqual(self.promocion(r), (True, 5, None, self.cliente, "Customer"))
		# the same code inside input (as the JSON string some agents send) for another number: identical handling
		status, r = self.llamar("registrar_lead_whatsapp", self.NUEVO2,
		                        input=json.dumps({"nombre": "Prospecto Input", "codigo_referido": self.CODIGO.lower()}))
		self.assertEqual((status, r["lead_name"], self.promocion(r)), (200, "Prospecto Input", (True, 5, None, self.cliente, "Customer")))
		# a caller phone inside input is never used
		self.assertEqual(self.llamar("registrar_lead_whatsapp", input={"phone": self.NUEVO3, "codigo_referido": self.CODIGO})[1],
		                 {"error": "falta_campo", "campo": "phone"})
