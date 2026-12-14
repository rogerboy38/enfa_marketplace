# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from enfa_marketplace.ordenes import crear_ordenes
from enfa_marketplace.portal import require_party

CAMPOS_BLOQUEADOS = ("viaje", "transportista", "vehiculo", "tarifa", "moneda", "precio_cliente")


class CotizacionTransportista(Document):
	def before_validate(self):
		if self.is_new() and frappe.flags.in_web_form:
			# portal: the carrier is always the logged-in user's Supplier, never a submitted value
			self.transportista = require_party("Supplier")

	def validate(self):
		self.validate_bloqueo()
		self.validate_vehiculo()
		if self.is_new():
			self.validate_viaje_abierto()
		if self.status == "Enviada":
			self.calcular_precio_cliente()

	def validate_bloqueo(self):
		"""An accepted quote is the price of record: its commercial fields can no longer change."""
		before = self.get_doc_before_save()
		if not before or before.status != "Aceptada":
			return
		cambios = [f for f in CAMPOS_BLOQUEADOS if str(before.get(f) or "") != str(self.get(f) or "")]
		if cambios or self.status != "Aceptada":
			frappe.throw(_("La cotización aceptada está bloqueada; no se puede modificar."))

	def validate_vehiculo(self):
		propietario = frappe.db.get_value("Vehicle", self.vehiculo, "custom_transportista")
		if propietario != self.transportista:
			frappe.throw(
				_("El vehículo {0} no pertenece al transportista {1}.").format(self.vehiculo, self.transportista)
			)

	def validate_viaje_abierto(self):
		if frappe.db.get_value("Viaje", self.viaje, "status") != "Abierto":
			frappe.throw(_("Solo se puede cotizar un viaje en estado Abierto."))

	def calcular_precio_cliente(self):
		"""Customer price: the Viaje's accepted, submitted Cotizacion Flete, else the Viaje's precio_estimado
		(shown to the customer when requesting), else tarifa / (1 - unit margin)."""
		viaje = frappe.db.get_value(
			"Viaje", self.viaje, ["cotizacion_flete", "tipo_de_unidad", "precio_estimado"], as_dict=True
		)
		precio_flete = None
		if viaje and viaje.cotizacion_flete:
			flete = frappe.db.get_value(
				"Cotizacion Flete", viaje.cotizacion_flete, ["precio_sugerido", "estado", "docstatus"], as_dict=True
			)
			# drafts, rejected, expired or cancelled freight quotes never set the customer price
			if flete and flete.docstatus == 1 and flete.estado == "Aceptada":
				precio_flete = flete.precio_sugerido
		if precio_flete:
			self.precio_cliente = flt(precio_flete)
		elif viaje and flt(viaje.precio_estimado):
			self.precio_cliente = flt(viaje.precio_estimado)
		else:
			margen = flt(frappe.db.get_value("Tipo de Unidad", viaje.tipo_de_unidad, "margen_default")) if (
				viaje and viaje.tipo_de_unidad
			) else 0
			self.precio_cliente = flt(self.tarifa) / (1 - min(margen, 99) / 100)
		if flt(self.precio_cliente) < flt(self.tarifa):
			frappe.msgprint(_("El precio al cliente es menor que la tarifa del transportista."), indicator="orange")

	@frappe.whitelist()
	def aceptar(self):
		"""Accept this quote: assign the Viaje, reject the other open quotes, create the PO and SO."""
		if not self.flags.ignore_permissions:
			self.check_permission("write")

		# lock the trip row (SELECT ... FOR UPDATE) so two simultaneous acceptances serialize;
		# the second one waits, then sees the trip is no longer Abierto
		viaje = frappe.get_doc("Viaje", self.viaje, for_update=True)
		if viaje.status != "Abierto":
			frappe.throw(_("El viaje {0} ya no está abierto.").format(viaje.name))
		if frappe.db.get_value(self.doctype, self.name, "status", for_update=True) != "Enviada":
			frappe.throw(_("Solo se puede aceptar una cotización en estado Enviada."))

		self.db_set("status", "Aceptada")
		otras = frappe.get_all(
			"Cotizacion Transportista",
			filters={"viaje": self.viaje, "status": "Enviada", "name": ["!=", self.name]},
			pluck="name",
		)
		for name in otras:
			frappe.db.set_value("Cotizacion Transportista", name, "status", "Rechazada")

		viaje.cotizacion_aceptada = self.name
		viaje.status = "Asignado"
		viaje.flags.ignore_permissions = True
		viaje.flags.via_aceptar = True
		viaje.save()
		crear_ordenes(viaje, self)
