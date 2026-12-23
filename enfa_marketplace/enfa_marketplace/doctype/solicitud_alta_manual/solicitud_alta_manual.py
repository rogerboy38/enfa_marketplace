# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Manual-onboarding request filed by the WhatsApp bot (instructions-26122212/13; enfa_marketplace.alta_manual
writes it through solicitar_alta_manual). Operations works the queue in the desk: En proceso, Resuelta (with the
Customer / Supplier created, or a note) or Descartada; who resolved and when is recorded. One open request per
phone, enforced here too."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr, now_datetime

from enfa_marketplace import alta_manual


class SolicitudAltaManual(Document):
	def validate(self):
		from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp, variantes_telefono

		numero = normalizar_whatsapp(self.telefono) or ""
		if numero.isdigit():
			numero = "+" + numero
		if not E164.match(numero):
			frappe.throw(_("Teléfono inválido: use E.164 con +, por ejemplo +5215512345678."))
		self.telefono = numero
		if self.rol_declarado not in (alta_manual.ROL_DESCONOCIDO, *alta_manual.ROLES.values()):
			self.rol_declarado = alta_manual.ROL_DESCONOCIDO
		if self.is_new():
			self.fecha_solicitud = self.fecha_solicitud or now_datetime()
			self.ultimo_contacto = self.ultimo_contacto or self.fecha_solicitud
			self.intentos = cint(self.intentos) or 1
		if self.estado in alta_manual.ABIERTAS:
			otra = frappe.db.exists(
				alta_manual.DOCTYPE,
				{
					"telefono": ["in", variantes_telefono(numero)],
					"estado": ["in", alta_manual.ABIERTAS],
					"name": ["!=", self.name or ""],
				},
			)
			if otra:
				frappe.throw(_("Ya hay una solicitud abierta para {0} ({1}).").format(numero, otra))
		antes = self.get_doc_before_save()
		if antes and antes.estado != self.estado:
			if self.estado in (alta_manual.RESUELTA, alta_manual.DESCARTADA):
				self.atendido_por = frappe.session.user
				self.fecha_resolucion = now_datetime()
			elif self.estado == alta_manual.EN_PROCESO and not self.atendido_por:
				self.atendido_por = frappe.session.user
		if self.estado == alta_manual.RESUELTA and not (self.cliente or self.transportista or cstr(self.notas).strip()):
			frappe.throw(_("Para marcar Resuelta indique el cliente o transportista dado de alta, o una nota."))


@frappe.whitelist()
def cambiar_estado(name, estado, nota=None, cliente=None, transportista=None):
	"""Desk buttons: En proceso / Resuelta / Descartada on a request the user may write. Resolving or discarding
	closes the open assignments."""
	if estado not in (alta_manual.EN_PROCESO, alta_manual.RESUELTA, alta_manual.DESCARTADA):
		frappe.throw(_("Estado no permitido: {0}").format(estado))
	doc = frappe.get_doc(alta_manual.DOCTYPE, name)
	doc.check_permission("write")
	if nota:
		doc.notas = (cstr(doc.notas).strip() + "\n" if cstr(doc.notas).strip() else "") + cstr(nota).strip()
	if cliente:
		doc.cliente = cliente
	if transportista:
		doc.transportista = transportista
	doc.estado = estado
	doc.save()
	if estado in (alta_manual.RESUELTA, alta_manual.DESCARTADA):
		from frappe.desk.form.assign_to import clear

		clear(doc.doctype, doc.name, ignore_permissions=True)
	return {"estado": doc.estado, "atendido_por": doc.atendido_por, "fecha_resolucion": doc.fecha_resolucion}
