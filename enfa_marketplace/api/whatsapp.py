"""WhatsApp (Kapso) integration points on the Frappe side.

- custom_whatsapp on Customer / Supplier is the lookup key for identify_contact: E.164 with the + (+5215512345678),
  matched exactly. validar_whatsapp normalizes spacing and enforces the format.
- on_viaje_abierto (Viaje on_update) detects the transition into Abierto and queues the carrier fan-out after the
  transaction commits. The message itself (template enfa_nueva_carga) is sent by the WhatsApp sender registered
  with the `enfa_whatsapp_sender` hook; until one is registered the fan-out only logs its recipients.
"""

import re

import frappe
from frappe import _

E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalizar_whatsapp(numero):
	"""Drop spaces, dashes, dots and parentheses; keep the leading +. Never guesses a missing country code."""
	return re.sub(r"[\s\-().]", "", numero or "") or None


def validar_whatsapp(doc, method=None):
	"""Customer / Supplier validate: custom_whatsapp must be E.164 with the + (unique per DocType)."""
	numero = normalizar_whatsapp(doc.get("custom_whatsapp"))
	if numero and not E164.match(numero):
		frappe.throw(
			_("WhatsApp {0} no es válido: use formato E.164 con +, por ejemplo +5215512345678.").format(
				doc.get("custom_whatsapp")
			)
		)
	doc.custom_whatsapp = numero


def on_viaje_abierto(doc, method=None):
	"""Viaje on_update: a trip that just became Abierto (new, or reopened) fans out to the carriers once."""
	if doc.status != "Abierto":
		return
	before = doc.get_doc_before_save()
	if before and before.status == "Abierto":
		return
	frappe.enqueue(
		"enfa_marketplace.api.whatsapp.fanout_nueva_carga",
		queue="short",
		viaje=doc.name,
		enqueue_after_commit=True,
		job_id=f"enfa_fanout_{doc.name}",
		deduplicate=True,
	)


def destinatarios_nueva_carga(viaje):
	"""Active carriers (Configuracion Plataforma.grupo_transportistas) that have a WhatsApp number."""
	grupo = frappe.db.get_single_value("Configuracion Plataforma", "grupo_transportistas")
	filters = {"disabled": 0, "custom_whatsapp": ["is", "set"]}
	if grupo:
		filters["supplier_group"] = grupo
	return frappe.get_all("Supplier", filters=filters, fields=["name", "supplier_name", "custom_whatsapp"])


def fanout_nueva_carga(viaje):
	"""Background job: notify every carrier of a new open trip through the registered WhatsApp sender."""
	doc = frappe.get_doc("Viaje", viaje)
	if doc.status != "Abierto":  # awarded or cancelled before the job ran
		return
	destinatarios = destinatarios_nueva_carga(doc)
	senders = frappe.get_hooks("enfa_whatsapp_sender")
	if not senders:
		frappe.logger("enfa_whatsapp").info(
			f"fanout {viaje}: sin enfa_whatsapp_sender; {len(destinatarios)} destinatarios no notificados"
		)
		return
	enviar = frappe.get_attr(senders[-1])
	for destinatario in destinatarios:
		try:
			enviar(viaje=doc, destinatario=destinatario)
		except Exception:
			frappe.log_error(title=f"ENFA fanout {viaje} → {destinatario.name}", message=frappe.get_traceback())
