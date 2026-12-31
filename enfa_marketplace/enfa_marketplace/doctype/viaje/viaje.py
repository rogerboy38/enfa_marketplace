# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_to_date, cint, get_datetime, now, now_datetime, today

from enfa_marketplace import comisiones, conductores
from enfa_marketplace.portal import require_party


class Viaje(Document):
	def before_validate(self):
		if self.is_new() and frappe.flags.in_web_form:
			# portal request: the customer is always the logged-in user's Customer, open for carrier quotes
			self.cliente = require_party("Customer")
			self.status = "Abierto"
			self.set_transportista_slug()
			self.set_precio_estimado()
		if not self.company:
			# portal requests are marketplace trips; desk users get their default company
			self.company = (
				None if frappe.flags.in_web_form else frappe.defaults.get_user_default("Company")
			) or comisiones.company_plataforma()
		# tier = the business model of the trip's Company (Spec v6 2.5); fixed once a bid is accepted
		if self.is_new() or not self.cotizacion_aceptada:
			self.tier = comisiones.tier_de_company(self.company)
		self.set_fecha_limite_cotizacion()

	def validate(self):
		self.validate_estado_operativo()
		self.validate_ruta()
		self.validate_rating()
		self.validate_asignacion()
		self.validate_cierre()
		conductores.validar_conductor_viaje(self)  # P7: own, Active, dated and current driver on a new assignment
		if self.status == "Entregado" and not self.fecha_entrega:
			self.fecha_entrega = today()

	def after_insert(self):
		if self.flags.estimar_despues:
			frappe.enqueue(
				"enfa_marketplace.estimacion.estimar_viaje", queue="short", viaje=self.name, enqueue_after_commit=True
			)
		elif self.transportista_slug:
			from enfa_marketplace.api.public import cotizacion_publica

			cotizacion_publica(self)  # public folio for a request that came from a carrier's page

	def on_update(self):
		before = self.get_doc_before_save()
		if not before or before.status != self.status or before.consolidado != self.consolidado:
			self.sincronizar_seguimiento()
		if before:
			comisiones.al_cambiar_estado(self, before.status)
		conductores.sincronizar_conductor_cartas(self)  # P7 (review F2): the trip's cartas porte follow a new or changed driver

	def sincronizar_seguimiento(self):
		"""Shared tracking: the trip's Sales Order (all of them when Consolidado) shows the trip status."""
		filters = {"custom_viaje": self.name, "docstatus": ["<", 2]}
		if not self.consolidado:
			filters["name"] = self.sales_order or ""
		for so in frappe.get_all("Sales Order", filters=filters, pluck="name"):
			frappe.db.set_value("Sales Order", so, "custom_estado_viaje", self.status, update_modified=False)

	def set_fecha_limite_cotizacion(self):
		"""Bid deadline (Spec v6 K2): set when the trip opens for bids (a new Abierto trip, or Borrador → Abierto), to
		now + Configuracion Plataforma.horas_limite_cotizacion. A value already set (staff) is kept; 0 hours = none."""
		if self.status != "Abierto" or self.fecha_limite_cotizacion:
			return
		before = self.get_doc_before_save()
		if before and before.status == "Abierto":
			return
		horas = cint(comisiones.config().horas_limite_cotizacion)
		if horas > 0:
			self.fecha_limite_cotizacion = add_to_date(now_datetime(), hours=horas)

	def cotizaciones_cerradas(self):
		"""True once the bid deadline has passed (no new bids, no tarifa changes)."""
		return bool(self.fecha_limite_cotizacion) and get_datetime(self.fecha_limite_cotizacion) <= now_datetime()

	def estados_operativos(self):
		"""estado_operativo options in lifecycle order: the order lives only in the DocType (Adjudicado … Entregado)."""
		return [e for e in (self.meta.get_field("estado_operativo").options or "").split("\n") if e]

	def validate_estado_operativo(self):
		"""Operational lifecycle of an awarded trip (instructions-26121901). Forward only; same state is a no-op.
		It refines the tracking status: any step after the first means En Transito, the last one means Entregado.
		The older status path (carrier's En Transito / Entregado buttons, desk) moves estado_operativo along.
		Every change is recorded in bitacora_operativa (from, to, user, time, nota).
		The one way back is an approved Solicitud Correccion Estado Viaje (instructions-26122001): it sets
		flags.correccion_estado and the state may then move anywhere; status and fecha_entrega follow, and the log
		entry carries the request, its reason, requester and approver."""
		estados = self.estados_operativos()
		before = self.get_doc_before_save()
		anterior = before.estado_operativo if before else None
		correccion = self.flags.correccion_estado
		if not self.cotizacion_aceptada:
			if self.estado_operativo:
				frappe.throw(_("Solo un viaje adjudicado tiene estado operativo."))
			return
		if self.estado_operativo and self.estado_operativo not in estados:
			frappe.throw(_("Estado operativo no válido: {0}.").format(self.estado_operativo))
		if not self.estado_operativo:
			self.estado_operativo = estados[0]
		if self.estado_operativo == (anterior or None) and before and before.status != self.status:
			# status moved by the older path: keep estado_operativo consistent with it
			if self.status == "En Transito" and self.estado_operativo == estados[0]:
				self.estado_operativo = estados[1]
			elif self.status == "Entregado":
				self.estado_operativo = estados[-1]
		if self.estado_operativo == anterior:
			return
		if not correccion and anterior in estados and estados.index(self.estado_operativo) < estados.index(anterior):
			frappe.throw(
				_("No se puede regresar el estado operativo de «{0}» a «{1}»: solo avanza.").format(
					anterior, self.estado_operativo
				),
				title=_("Transición no válida"),
			)
		if correccion:
			# the tracking status follows the corrected state, in both directions; a trip that is no longer
			# delivered loses its delivery date (set again when it really is)
			if self.status in ("Asignado", "En Transito", "Entregado"):
				if self.estado_operativo == estados[-1]:
					self.status = "Entregado"
				elif self.estado_operativo == estados[0]:
					self.status = "Asignado"
				else:
					self.status = "En Transito"
				if self.status != "Entregado":
					self.fecha_entrega = None
		elif self.status in ("Asignado", "En Transito"):
			if self.estado_operativo == estados[-1]:
				self.status = "Entregado"
			elif self.estado_operativo != estados[0]:
				self.status = "En Transito"
		fila = {
			"fecha": now(),
			"estado_anterior": anterior,
			"estado_nuevo": self.estado_operativo,
			"usuario": frappe.session.user,
			"nota": self.flags.nota_estado_operativo,
			"origen": self.flags.origen_estado_operativo,
		}
		if correccion:
			fila.update(
				{
					"correccion": 1,
					"solicitud": correccion.solicitud,
					"motivo": correccion.motivo,
					"solicitante": correccion.solicitante,
					"aprobador": correccion.aprobador,
				}
			)
		self.append("bitacora_operativa", fila)

	def validate_ruta(self):
		if self.origen and self.destino and self.origen.strip().casefold() == self.destino.strip().casefold():
			frappe.throw(_("Origen y destino no pueden ser iguales."))

	def validate_rating(self):
		if self.rating and self.status not in ("Entregado", "Cerrado"):
			frappe.throw(_("Solo se puede calificar un viaje entregado."))

	def validate_asignacion(self):
		"""The accepted quote (and with it the price) changes only through Cotizacion Transportista.aceptar()."""
		before = self.get_doc_before_save()
		if not before or self.flags.via_aceptar:
			return
		if (before.cotizacion_aceptada or "") != (self.cotizacion_aceptada or ""):
			frappe.throw(_("La cotización aceptada solo se asigna con «Aceptar cotización»."))
		# also from Cerrado: a closed trip can never become assigned without an accepted quote
		if before.status in ("Abierto", "Cerrado") and self.status in ("Asignado", "En Transito", "Entregado"):
			if not self.cotizacion_aceptada:
				frappe.throw(_("Acepte una cotización de transportista antes de asignar el viaje."))

	def validate_cierre(self):
		"""Cerrado = delivered and costs complete; only from Entregado. fecha_cierre and cerrado_por (who closed) are
		set on the closing transition only (N1, instructions-26123011: a later save of a closed trip never fills an
		empty cerrado_por, so trips closed before the field existed keep it empty); cerrado_por_transportista_en is
		stamped only by api.cierre.cerrar_viaje for a carrier, so a Desk or staff close keeps it empty (Ruling 4,
		instructions-26123010). Leaving Cerrado clears the three."""
		before = self.get_doc_before_save()
		if self.status != "Cerrado":
			self.fecha_cierre = None
			self.cerrado_por = None
			self.cerrado_por_transportista_en = None
			return
		if before and before.status not in ("Entregado", "Cerrado"):
			frappe.throw(_("Solo se puede cerrar un viaje Entregado."))
		if not self.fecha_cierre:
			self.fecha_cierre = today()
		cerrando = not before or before.status != "Cerrado"
		if cerrando and not self.cerrado_por:
			self.cerrado_por = frappe.session.user

	@frappe.whitelist()
	def crear_orden_compra(self):
		from enfa_marketplace.ordenes import crear_orden_compra

		return crear_orden_compra(self)

	def set_transportista_slug(self):
		"""Portal request opened from /transportista/<slug>: keep the slug only if it is an enabled public carrier."""
		from enfa_marketplace.api.public import supplier_por_slug

		slug = (self.transportista_slug or "").strip().lower()
		self.transportista_slug = slug if supplier_por_slug(slug) else None

	def set_precio_estimado(self):
		"""Server-side estimate (never the value shown in the browser): distance + Cotizacion Flete engine.
		Inside the save only the cached route is used (the browser preview has normally cached it); on a miss the
		estimate is computed by a background job after commit (estimacion.estimar_viaje)."""
		from enfa_marketplace.estimacion import calcular_estimado

		estimado = calcular_estimado(self.origen, self.destino, self.tipo_de_unidad, self.cliente, solo_cache=True)
		if not estimado:
			self.flags.estimar_despues = True
			return
		self.precio_estimado = estimado.precio_estimado
		self.fuente_estimado = estimado.fuente
		if not self.distancia_km:
			self.distancia_km = estimado.distancia_km
