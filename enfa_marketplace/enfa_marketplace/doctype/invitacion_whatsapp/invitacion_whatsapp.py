# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""WhatsApp invitation links and QR codes for the desk (instructions-26122203/04, channels 26122214/15/16): staff
creates an invitation (Proveedor / Cliente / Transportista / General) and on save it gets the wa.me link that opens the
platform's WhatsApp with the pre-filled text, a QR that decodes the same link, and a ready-to-share message
("Compartir por WhatsApp").

"General" (type or name) is the base link without a referral code; any other invitation needs a referrer (an enabled
Customer or Supplier, whose WhatsApp or primary contact gives the number) or a typed phone, and carries
" Ref: REF-<digits>" so the referred number's registration credits the referrer (enfa_marketplace.referidos).

The destination is a Canal WhatsApp row (`canal`, prefilled from ENFA Settings.canal_publico and changeable before
saving); the texts come from ENFA Settings. A blocked channel (inactive, without number, or productive and not approved)
refuses to save or regenerate and says why. Hybrid rule when a channel or a text changes: drafts (not published) are
regenerated at once; published invitations are marked Desactualizado, lose their QR file, operations is notified and
someone regenerates them with the form button; inactive invitations are only marked."""

import io
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, now_datetime

from enfa_marketplace import canales, referidos

GENERAL = "General"
TIPOS_REFERIDOR = ("Customer", "Supplier")
TEXTO_INVITACION_DEFAULT = "Hola, quiero cotizar un flete"
TEXTO_COMPARTIR_DEFAULT = "Regístrate y cotiza tu flete por WhatsApp con este enlace:"
CAMPOS_SETTINGS = ("mensaje_invitacion_whatsapp", "mensaje_compartir_invitacion")
VIGENTE, DESACTUALIZADO, BLOQUEADO = "Vigente", "Desactualizado", "Bloqueado"
DOCTYPE = "Invitacion WhatsApp"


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


def _borrar_qr(nombre):
	for archivo in frappe.get_all(
		"File", filters={"attached_to_doctype": DOCTYPE, "attached_to_name": nombre, "attached_to_field": "qr"}, pluck="name"
	):
		frappe.delete_doc("File", archivo, ignore_permissions=True, force=True)
	frappe.db.set_value(DOCTYPE, nombre, {"qr": None, "qr_enlace": None}, update_modified=False)


def _marcar(nombre, estado, motivo=None):
	frappe.db.set_value(DOCTYPE, nombre, {"estado_enlace": estado, "motivo_bloqueo": motivo}, update_modified=False)


def _notificar_desactualizadas(nombres, origen):
	"""Desk notification to the operations role (the one of the manual-onboarding bridge) listing the published
	invitations that need a confirmed regeneration."""
	from enfa_marketplace import alta_manual

	usuarios = alta_manual.usuarios_del_rol(alta_manual.config().rol)
	asunto = _("{0}: {1} invitación(es) publicada(s) quedaron desactualizadas ({2}). Regenéralas desde su formulario.").format(
		origen, len(nombres), ", ".join(nombres[:5]) + ("…" if len(nombres) > 5 else "")
	)
	for usuario in usuarios:
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": usuario,
				"type": "Alert",
				"document_type": DOCTYPE,
				"document_name": nombres[0],
				"subject": asunto,
				"from_user": frappe.session.user,
				"email_content": asunto,
			}
		).insert(ignore_permissions=True)


def aplicar_hibrido(filas, origen, canal_doc=None):
	"""The hybrid rule over invitation rows (name, destino, activo, publicado, estado_enlace): with a blocked channel
	every row is marked Bloqueado and loses its QR; otherwise active drafts are regenerated, published and inactive
	rows are marked Desactualizado (QR removed) and operations is told about the published ones."""
	bloqueado, motivo = canales.bloqueo(canal_doc) if canal_doc else (False, None)
	destino = canal_doc.digitos if canal_doc else None
	desactualizadas = []
	for fila in filas:
		if bloqueado:
			_marcar(fila.name, BLOQUEADO, motivo)
			_borrar_qr(fila.name)
			continue
		if canal_doc and fila.destino == destino and fila.estado_enlace == VIGENTE and origen == "canal":
			continue
		if fila.activo and not fila.publicado:
			doc = frappe.get_doc(DOCTYPE, fila.name)
			doc.flags.ignore_permissions = True
			doc.save()
			continue
		_marcar(fila.name, DESACTUALIZADO)
		_borrar_qr(fila.name)
		if fila.publicado:
			desactualizadas.append(fila.name)
	if desactualizadas:
		_notificar_desactualizadas(desactualizadas, _("Canal {0}").format(canal_doc.name) if canal_doc else _("Textos de invitación"))
	return desactualizadas


def _filas(filtros):
	return frappe.get_all(DOCTYPE, filters=filtros, fields=["name", "destino", "activo", "publicado", "estado_enlace"], order_by="name")


def al_cambiar_canal(canal_doc):
	"""A channel changed number, activity, approval or environment: apply the hybrid rule to its invitations."""
	return aplicar_hibrido(_filas({"canal": canal_doc.name}), "canal", canal_doc)


def al_cambiar_textos():
	"""ENFA Settings changed the invitation texts: the hybrid rule over every invitation (the text is in the link)."""
	return aplicar_hibrido(_filas({}), "textos")


@frappe.whitelist()
def regenerar(name):
	"""Form button: recompute link, texts and QR of one invitation with its current channel (write permission)."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	doc.save()
	return {"estado_enlace": doc.estado_enlace, "enlace": doc.enlace, "destino": doc.destino}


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
		canal_doc = self.canal_resuelto()
		bloqueado, motivo = canales.bloqueo(canal_doc)
		if bloqueado:
			frappe.throw(
				_("El canal {0} no puede emitir enlaces: {1}.").format(canal_doc.name if canal_doc else "-", canales.texto_motivo(motivo))
			)
		self.canal = canal_doc.name
		self.canal_entorno = canal_doc.entorno
		self.destino = canal_doc.digitos
		texto = frappe.db.get_single_value("ENFA Settings", "mensaje_invitacion_whatsapp") or TEXTO_INVITACION_DEFAULT
		self.enlace = enlace_whatsapp(self.destino, texto, self.codigo_referido)
		compartir = cstr(frappe.db.get_single_value("ENFA Settings", "mensaje_compartir_invitacion")).strip() or TEXTO_COMPARTIR_DEFAULT
		self.mensaje_compartir = f"{compartir}\n{self.enlace}"
		self.estado_enlace = VIGENTE
		self.motivo_bloqueo = None
		self.generado_en = now_datetime()

	def canal_resuelto(self):
		"""The invitation's channel row: the chosen one, else ENFA Settings.canal_publico; none → a clear error."""
		doc = canales.canal(self.canal) if self.canal else canales.canal_de(canales.PUNTERO_DEFAULT)
		if not doc:
			frappe.throw(_("Configure el canal público en ENFA Settings (Canales de WhatsApp) o elija un canal."))
		return doc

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
