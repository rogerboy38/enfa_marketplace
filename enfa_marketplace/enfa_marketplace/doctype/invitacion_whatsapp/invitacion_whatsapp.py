# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""WhatsApp invitation links and QR codes for the desk (instructions-26122203/04): staff creates an invitation
(Proveedor / Cliente / Transportista / General), and on save it gets the wa.me link that opens the platform's WhatsApp
with the pre-filled text, a QR that decodes the same link, and a ready-to-share message ("Compartir por WhatsApp").

"General" (type or name) is the base link without a referral code; any other invitation needs a referrer (an enabled
Customer or Supplier, whose WhatsApp or primary contact gives the number) or a typed phone, and carries
" Ref: REF-<digits>" so the referred number's registration credits the referrer (enfa_marketplace.referidos).

Everything that changes with the environment lives in ENFA Settings: `whatsapp_invitaciones` (the destination, the
Meta sandbox today, the production line when Meta confirms), `mensaje_invitacion_whatsapp` (the pre-filled text) and
`mensaje_compartir_invitacion` (the share text). Saving ENFA Settings with a change in any of them regenerates the
link, text and QR of every active invitation (regenerar_activas)."""

import io
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, now_datetime

from enfa_marketplace import referidos

GENERAL = "General"
TIPOS_REFERIDOR = ("Customer", "Supplier")
TEXTO_INVITACION_DEFAULT = "Hola, quiero cotizar un flete"
TEXTO_COMPARTIR_DEFAULT = "Regístrate y cotiza tu flete por WhatsApp con este enlace:"
CAMPOS_SETTINGS = ("whatsapp_invitaciones", "mensaje_invitacion_whatsapp", "mensaje_compartir_invitacion")


def destino_invitaciones():
	"""Digits of ENFA Settings.whatsapp_invitaciones (wa.me takes the number without +); never another number."""
	digitos = re.sub(r"\D", "", cstr(frappe.db.get_single_value("ENFA Settings", "whatsapp_invitaciones")))
	if not 10 <= len(digitos) <= 15:
		frappe.throw(_("Configure el WhatsApp destino de las invitaciones en ENFA Settings (E.164, p. ej. +15559020200)."))
	return digitos


def enlace_whatsapp(destino, texto, codigo=None):
	"""https://wa.me/<digits>?text=<text[ Ref: REF-…]> with the text URL-encoded the way the brief shows it
	(space %20, comma %2C, colon %3A; letters, digits and - untouched)."""
	mensaje = " ".join(cstr(texto).split())
	if codigo:
		mensaje = f"{mensaje} Ref: {codigo}".strip()
	return f"https://wa.me/{destino}?text={quote(mensaje, safe='')}"


def telefono_de_parte(tipo, nombre):
	"""The party's WhatsApp (custom_whatsapp), else its mobile, else its primary Contact's mobile."""
	from frappe.contacts.doctype.contact.contact import get_default_contact

	campos = ["mobile_no"] + (["custom_whatsapp"] if frappe.db.has_column(tipo, "custom_whatsapp") else [])
	valores = frappe.db.get_value(tipo, nombre, campos, as_dict=True) or {}
	telefono = valores.get("custom_whatsapp") or valores.get("mobile_no")
	if telefono:
		return telefono
	contacto = get_default_contact(tipo, nombre)
	return frappe.db.get_value("Contact", contacto, "mobile_no") if contacto else None


def regenerar_activas():
	"""Recompute link, share text and QR of every active invitation; returns how many. Called by ENFA Settings when
	the destination or the texts change."""
	nombres = frappe.get_all("Invitacion WhatsApp", filters={"activo": 1}, pluck="name")
	for nombre in nombres:
		doc = frappe.get_doc("Invitacion WhatsApp", nombre)
		doc.flags.ignore_permissions = True
		doc.save()
	return len(nombres)


class InvitacionWhatsApp(Document):
	def validate(self):
		self.nombre = " ".join(cstr(self.nombre).split())
		if self.referidor_tipo and self.referidor_tipo not in TIPOS_REFERIDOR:
			frappe.throw(_("El referidor debe ser un Cliente (Customer) o un Transportista (Supplier)."))
		if self.referidor and not self.referidor_tipo:
			frappe.throw(_("Indique el tipo de referidor."))
		es_general = self.tipo == GENERAL or self.nombre.casefold() == GENERAL.casefold()
		telefono = None if es_general else self.telefono_del_referidor()
		self.codigo_referido = referidos.codigo_de(telefono) if telefono else None
		if telefono and not self.codigo_referido:
			frappe.throw(_("Teléfono del referidor inválido: use E.164 (10 a 15 dígitos)."))
		if not es_general and not self.codigo_referido:
			frappe.throw(_("Una invitación con nombre necesita referidor o teléfono del referidor; use «General» para el enlace base."))
		self.telefono_referidor = f"+{self.codigo_referido.split('-', 1)[1]}" if self.codigo_referido else None
		self.destino = destino_invitaciones()
		texto = frappe.db.get_single_value("ENFA Settings", "mensaje_invitacion_whatsapp") or TEXTO_INVITACION_DEFAULT
		self.enlace = enlace_whatsapp(self.destino, texto, self.codigo_referido)
		compartir = cstr(frappe.db.get_single_value("ENFA Settings", "mensaje_compartir_invitacion")).strip() or TEXTO_COMPARTIR_DEFAULT
		self.mensaje_compartir = f"{compartir}\n{self.enlace}"
		self.generado_en = now_datetime()

	def telefono_del_referidor(self):
		if cstr(self.telefono_referidor).strip():
			return self.telefono_referidor
		if self.referidor:
			telefono = telefono_de_parte(self.referidor_tipo, self.referidor)
			if not telefono:
				frappe.throw(_("{0} {1} no tiene WhatsApp ni teléfono: capture el teléfono del referidor.").format(_(self.referidor_tipo), self.referidor))
			return telefono
		return None

	def on_update(self):
		self.generar_qr()

	def generar_qr(self):
		"""Public PNG attached to `qr` that encodes `enlace`; only regenerated when the link changed, replacing the
		previous file."""
		if self.qr and self.qr_enlace == self.enlace:
			return
		import qrcode

		for archivo in frappe.get_all(
			"File", filters={"attached_to_doctype": self.doctype, "attached_to_name": self.name, "attached_to_field": "qr"}, pluck="name"
		):
			frappe.delete_doc("File", archivo, ignore_permissions=True, force=True)
		buffer = io.BytesIO()
		qrcode.make(self.enlace).get_image().save(buffer, format="PNG")
		archivo = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{frappe.scrub(self.name)}-qr.png",
				"attached_to_doctype": self.doctype,
				"attached_to_name": self.name,
				"attached_to_field": "qr",
				"is_private": 0,
				"content": buffer.getvalue(),
			}
		)
		archivo.insert(ignore_permissions=True)
		self.db_set({"qr": archivo.file_url, "qr_enlace": self.enlace}, update_modified=False)
