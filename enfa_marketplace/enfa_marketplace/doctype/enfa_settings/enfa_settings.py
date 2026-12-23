# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ENFASettings(Document):
	def validate(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

		for campo, etiqueta in (
			("whatsapp_plataforma", _("WhatsApp de la plataforma")),
			("whatsapp_invitaciones", _("WhatsApp destino de las invitaciones")),
			("whatsapp_aviso_alta_manual", _("WhatsApp del administrador para avisos de alta manual")),
		):
			numero = normalizar_whatsapp(self.get(campo))
			if numero and not E164.match(numero):
				frappe.throw(_("{0}: use formato E.164 con +, por ejemplo +5215512345678.").format(etiqueta))
			self.set(campo, numero)

	def on_update(self):
		"""instructions-26122203: a new destination or text for the invitation links regenerates the active
		Invitacion WhatsApp rows (link, share text, QR), so the move to the production line is one settings change."""
		from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import (
			CAMPOS_SETTINGS,
			regenerar_activas,
		)

		antes = self.get_doc_before_save()
		if antes and any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_SETTINGS):
			regenerar_activas()
