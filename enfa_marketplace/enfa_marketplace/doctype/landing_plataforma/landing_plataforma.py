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
