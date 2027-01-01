"""WhatsApp channels (instructions-26122214/15/16): every number the platform exposes or sends from is a row of the
DocType Canal WhatsApp (identifier, E.164 number, Meta phone_number_id / waba_id, entorno sandbox | produccion,
activo, aprobado), and ENFA Settings says which row each use takes:

- `canal_publico`: the link / QR / share text of Invitacion WhatsApp and the number Kapso reads (endpoint canal_whatsapp)
- `canal_envios`: the bot's outbound sender and alerts (kapso.py), never the public number
- `canal_cotizador`: the "Quiero que me atiendan por WhatsApp" CTA of the widget / public quote form and the fallback of a
  carrier's public page
- `canal_sandbox`: tests

Nothing is hardcoded: no row or an empty pointer means "canal no configurado". A channel is blocked (emits no link, sends
nothing) when it is inactive, has no number, or is `produccion` without approval; `sandbox` needs no approval. Changing
ENFA Settings never moves Kapso's trigger, which is bound to Meta's phone_number_id on Kapso's side. The flat legacy
fields (whatsapp_plataforma, whatsapp_invitaciones, kapso_phone_number_id) stay read-only until a later commit."""

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr

DOCTYPE = "Canal WhatsApp"
PUNTEROS = ("canal_publico", "canal_envios", "canal_cotizador", "canal_sandbox")
PUNTERO_DEFAULT = "canal_publico"
SANDBOX, PRODUCCION = "sandbox", "produccion"
IDENTIFICADOR = re.compile(r"^[a-z0-9_]{2,40}$")
MOTIVOS = {
	"canal_no_configurado": _("no hay canal configurado"),
	"inactivo": _("canal inactivo"),
	"sin_numero": _("canal sin número"),
	"no_aprobado": _("número productivo no aprobado por Meta"),
}


def digitos(numero):
	return re.sub(r"\D", "", cstr(numero))


def canal(nombre):
	"""The channel row, or None."""
	nombre = cstr(nombre).strip()
	return frappe.get_doc(DOCTYPE, nombre) if nombre and frappe.db.exists(DOCTYPE, nombre) else None


def canal_de(puntero):
	"""The row an ENFA Settings pointer (canal_publico, canal_envios, canal_cotizador, canal_sandbox) names, or None."""
	if puntero not in PUNTEROS:
		return None
	return canal(frappe.db.get_single_value("ENFA Settings", puntero))


def resolver(valor=None):
	"""A pointer name, a channel identifier, or nothing (the public channel)."""
	valor = cstr(valor).strip().lower()
	if not valor:
		return canal_de(PUNTERO_DEFAULT)
	if valor in PUNTEROS:
		return canal_de(valor)
	return canal(valor)


def bloqueo(doc):
	"""(bloqueado, motivo) for a channel row: inactive, without number, or productive and not approved."""
	if not doc:
		return True, "canal_no_configurado"
	if not cint(doc.activo):
		return True, "inactivo"
	if not doc.numero:
		return True, "sin_numero"
	if doc.entorno == PRODUCCION and not cint(doc.aprobado):
		return True, "no_aprobado"
	return False, None


def texto_motivo(motivo):
	return MOTIVOS.get(motivo, motivo or "")


def numero_para(puntero):
	"""E.164 number of the channel a pointer names, or None when it is missing or blocked (no CTA is shown)."""
	doc = canal_de(puntero)
	return None if bloqueo(doc)[0] else doc.numero


def datos_publicos(doc):
	"""What Kapso (or a form) needs to know about a channel; the base link only when the channel can emit one."""
	from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import (
		TEXTO_INVITACION_DEFAULT,
		enlace_whatsapp,
	)

	bloqueado, motivo = bloqueo(doc)
	numeros = digitos(doc.numero)
	texto = frappe.db.get_single_value("ENFA Settings", "mensaje_invitacion_whatsapp") or TEXTO_INVITACION_DEFAULT
	return {
		"canal": doc.name,
		"descripcion": doc.descripcion,
		"numero": doc.numero,
		"digitos": numeros or None,
		"phone_number_id": doc.phone_number_id or None,
		"waba_id": doc.waba_id or None,
		"entorno": doc.entorno,
		"activo": bool(cint(doc.activo)),
		"aprobado": bool(cint(doc.aprobado)),
		"fecha_aprobacion": cstr(doc.fecha_aprobacion) or None,
		"bloqueado": bloqueado,
		"motivo_bloqueo": motivo,
		"enlace_base": enlace_whatsapp(numeros, texto) if numeros and not bloqueado else None,
	}
