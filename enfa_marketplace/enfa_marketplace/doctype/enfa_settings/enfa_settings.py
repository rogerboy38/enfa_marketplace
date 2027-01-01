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
		from enfa_marketplace import conductores

		conductores.estampar_exigencia(self)  # P7: exigir_conductor_desde follows the checkbox

	def on_update(self):
		"""instructions-26122203/16: a new text for the invitation links applies the hybrid rule to the Invitacion WhatsApp
		rows (drafts regenerate, published ones are marked and regenerated on confirmation). The destination now lives in
		the Canal WhatsApp rows, whose own controller applies the rule when a channel changes."""
		from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import (
			CAMPOS_SETTINGS,
			al_cambiar_textos,
		)

		antes = self.get_doc_before_save()
		if antes and any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_SETTINGS):
			al_cambiar_textos()
