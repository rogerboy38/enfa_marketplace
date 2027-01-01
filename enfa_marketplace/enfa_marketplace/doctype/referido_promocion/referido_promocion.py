# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Referral promotion ledger (instructions-26122201/04): one row per referral attempt that arrived with a code through
registrar_lead_whatsapp (enfa_marketplace.referidos writes it). Acreditado rows carry the days added to the referrer
(Customer or Supplier summary fields custom_referidos_count / custom_dias_promocion_acumulados /
custom_promocion_free_hasta); Rechazado rows keep the motivo. The desk reads and annotates (notas); a referred number
is credited once, which this controller also enforces."""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from enfa_marketplace import referidos

TIPOS_REFERIDOR = ("Customer", "Supplier")


class ReferidoPromocion(Document):
	def validate(self):
		from enfa_marketplace.api.whatsapp import variantes_digitos

		self.referido_telefono = re.sub(r"\D", "", self.referido_telefono or "")
		self.referidor_telefono = re.sub(r"\D", "", self.referidor_telefono or "") or None
		if not self.referido_telefono:
			frappe.throw(_("Falta el teléfono del referido."))
		if self.referidor_tipo and self.referidor_tipo not in TIPOS_REFERIDOR:
			frappe.throw(_("El referidor debe ser un Cliente (Customer) o un Transportista (Supplier)."))
		if self.estado != referidos.ACREDITADO:
			return
		if not (self.referidor_tipo and self.referidor):
			frappe.throw(_("Un referido acreditado necesita referidor."))
		if cint(self.dias_acreditados) <= 0:
			frappe.throw(_("Un referido acreditado necesita días acreditados."))
		otro = frappe.db.exists(
			"Referido Promocion",
			{
				"referido_telefono": ["in", variantes_digitos(self.referido_telefono) or [self.referido_telefono]],
				"estado": referidos.ACREDITADO,
				"name": ["!=", self.name or ""],
			},
		)
		if otro:
			frappe.throw(_("El número {0} ya tiene un referido acreditado ({1}).").format(self.referido_telefono, otro))
