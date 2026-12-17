# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ENFASettings(Document):
	def validate(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

		numero = normalizar_whatsapp(self.whatsapp_plataforma)
		if numero and not E164.match(numero):
			frappe.throw(_("WhatsApp de la plataforma: use formato E.164 con +, por ejemplo +5215512345678."))
		self.whatsapp_plataforma = numero
