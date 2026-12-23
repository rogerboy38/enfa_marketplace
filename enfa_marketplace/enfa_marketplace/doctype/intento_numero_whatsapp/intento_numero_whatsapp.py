# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""One unwanted inbound registered by the router (instructions-26122218; enfa_marketplace.bloqueados): the number
(normalised E.164), when, origin, Kapso run / message ids and the result (contado, bloqueado, ignorado). Attempts
inside the configured window count towards the block threshold."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class IntentoNumeroWhatsApp(Document):
	def validate(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

		numero = normalizar_whatsapp(self.numero) or ""
		if numero.isdigit():
			numero = "+" + numero
		if not E164.match(numero):
			frappe.throw(_("Número inválido: use E.164 con +, por ejemplo +5215512345678."))
		self.numero = numero
		self.digitos = numero.lstrip("+")
		self.fecha_intento = self.fecha_intento or now_datetime()
