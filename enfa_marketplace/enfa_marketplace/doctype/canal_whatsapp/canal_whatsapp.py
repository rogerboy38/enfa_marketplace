# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""One WhatsApp channel of the platform (instructions-26122215/16): identifier (immutable, the record name), E.164
number with +, Meta ids, entorno, activo, aprobado. Saving a change of number, activity, approval or environment
re-evaluates the invitations that point at the channel (hybrid rule in invitacion_whatsapp.al_cambiar_canal)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr, today

from enfa_marketplace import canales


class CanalWhatsApp(Document):
	def before_naming(self):
		# the record name is the identifier (autoname field:canal), so normalise it before Frappe names the row
		self.canal = cstr(self.canal).strip().lower()

	def validate(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

		self.canal = cstr(self.canal).strip().lower()
		if not canales.IDENTIFICADOR.match(self.canal):
			frappe.throw(_("Identificador de canal inválido: use minúsculas, dígitos y guiones bajos (2 a 40 caracteres)."))
		numero = normalizar_whatsapp(self.numero) or ""
		if numero.isdigit():
			numero = "+" + numero
		if numero and not E164.match(numero):
			frappe.throw(_("Número inválido: use E.164 con +, por ejemplo +15559020200."))
		self.numero = numero or None
		self.digitos = canales.digitos(numero) or None
		self.phone_number_id = cstr(self.phone_number_id).strip() or None
		self.waba_id = cstr(self.waba_id).strip() or None
		if cint(self.aprobado) and not self.numero:
			frappe.throw(_("Un canal aprobado necesita número."))
		if cint(self.aprobado) and not self.fecha_aprobacion:
			self.fecha_aprobacion = today()
		if not cint(self.aprobado):
			self.fecha_aprobacion = None
		if self.numero and self.phone_number_id:
			for otro in frappe.get_all(
				canales.DOCTYPE, filters={"numero": self.numero, "name": ["!=", self.name or ""]}, fields=["name", "phone_number_id"]
			):
				if otro.phone_number_id and otro.phone_number_id != self.phone_number_id:
					frappe.throw(
						_("El número {0} ya está en el canal {1} con otro Phone Number ID ({2}).").format(
							self.numero, otro.name, otro.phone_number_id
						)
					)
		if self.entorno == canales.PRODUCCION and not self.phone_number_id:
			frappe.msgprint(_("Canal productivo sin Phone Number ID de Meta."), indicator="orange", alert=True)

	def on_update(self):
		antes = self.get_doc_before_save()
		if not antes:
			return
		cambio = any(
			(antes.get(campo) or "") != (self.get(campo) or "") for campo in ("numero", "entorno")
		) or any(cint(antes.get(campo)) != cint(self.get(campo)) for campo in ("activo", "aprobado"))
		if cambio:
			from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import al_cambiar_canal

			al_cambiar_canal(self)
