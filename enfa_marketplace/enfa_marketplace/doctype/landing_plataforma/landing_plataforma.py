# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing de la plataforma (Single; Landing P1, instructions-26122401): colores, textos, menú, pasos, servicios,
clientes, caso de éxito, menciones, cifras mínimas y datos legales. Configuracion Plataforma no se toca."""

import frappe
from frappe import _
from frappe.model.document import Document

from enfa_marketplace.landing import colores


class LandingPlataforma(Document):
	def validate(self):
		try:
			colores.resolver(
				{
					"primario": self.color_primario,
					"secundario": self.color_secundario,
					"fondo": self.color_fondo,
					"texto": self.color_texto,
				}
			)
		except ValueError as e:
			frappe.throw(str(e), frappe.ValidationError)
		if self.whatsapp_asesor:
			# same rule as Customer / Supplier custom_whatsapp: separators dropped, E.164 with the + required
			from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

			numero = normalizar_whatsapp(self.whatsapp_asesor)
			if not numero or not E164.match(numero):
				frappe.throw(
					_("WhatsApp del asesor {0} no es válido: use formato E.164 con +, por ejemplo +5215512345678.").format(
						self.whatsapp_asesor
					),
					frappe.ValidationError,
				)
			self.whatsapp_asesor = numero
		for row in self.redes or []:
			# spec 3.2: social links are https only (S3, instructions-26122408)
			if row.url and not row.url.startswith("https://"):
				frappe.throw(_("Las redes sociales deben ser enlaces https://."), frappe.ValidationError)
		if self.invitacion_transportista:
			# spec 3.2: only invitations of tipo Transportista (S4, instructions-26122408); exact DocType name "Invitacion WhatsApp"
			tipo = frappe.db.get_value("Invitacion WhatsApp", self.invitacion_transportista, "tipo")
			if tipo != "Transportista":
				frappe.throw(_("La invitación debe ser de tipo Transportista."), frappe.ValidationError)
