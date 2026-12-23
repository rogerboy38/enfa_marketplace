# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Local block list of WhatsApp numbers (instructions-26122217/18; enfa_marketplace.bloqueados). A row is the number
in E.164 (the record name), why, when and who, how many attempts led to it; Activo unchecked = unblocked. The desk
button "Bloquear en Meta" tries Meta's Block Users API through Kapso for a number that wrote within the last 24 hours
(needs ENFA Settings.bloqueo_meta_habilitado)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from enfa_marketplace import bloqueados


class NumeroBloqueado(Document):
	def before_naming(self):
		self.numero = self._normalizado()

	def validate(self):
		from enfa_marketplace.api.whatsapp import variantes_telefono

		self.numero = self._normalizado()
		self.digitos = self.numero.lstrip("+")
		if bloqueados.es_numero_de_canal(self.numero):
			frappe.throw(_("{0} es un número de la plataforma (Canal WhatsApp) y no puede bloquearse.").format(self.numero))
		otro = frappe.db.exists(
			bloqueados.DOCTYPE, {"numero": ["in", variantes_telefono(self.numero)], "name": ["!=", self.name or ""]}
		)
		if otro:
			frappe.throw(_("El número {0} ya está en la lista ({1}).").format(self.numero, otro))
		if self.is_new():
			self.fecha_bloqueo = self.fecha_bloqueo or now_datetime()
			self.bloqueado_por = self.bloqueado_por or frappe.session.user
			self.origen = self.origen or bloqueados.ORIGEN_DESK
		antes = self.get_doc_before_save()
		if antes and antes.activo and not self.activo:
			self.fecha_desbloqueo = now_datetime()
		if antes and not antes.activo and self.activo:
			self.fecha_bloqueo = now_datetime()
			self.bloqueado_por = frappe.session.user
			self.fecha_desbloqueo = None

	def _normalizado(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp

		numero = normalizar_whatsapp(self.numero) or ""
		if numero.isdigit():
			numero = "+" + numero
		if not E164.match(numero):
			frappe.throw(_("Número inválido: use E.164 con +, por ejemplo +5215512345678."))
		return numero


@frappe.whitelist()
def bloquear_en_meta(name):
	"""Desk button: Meta's Block Users API for an existing row (the number must have written within 24 h and
	ENFA Settings.bloqueo_meta_habilitado must be on)."""
	doc = frappe.get_doc(bloqueados.DOCTYPE, name)
	doc.check_permission("write")
	bloqueado, motivo = bloqueados.bloquear_en_meta(doc, escribio_24h=True)
	return {"bloqueado_meta": bloqueado, "motivo_meta": motivo, "respuesta_meta": frappe.db.get_value(bloqueados.DOCTYPE, name, "respuesta_meta")}
