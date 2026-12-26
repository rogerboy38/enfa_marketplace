"""Outbound WhatsApp through Kapso's Meta Cloud API proxy (instructions-26122010).

Everything that identifies the account lives in ENFA Settings (kapso_api_url, kapso_phone_number_id, kapso_api_key,
kapso_plantilla_aviso_transportista, kapso_plantilla_idioma): no constant here needs a deploy to change. The hook
`enfa_whatsapp_sender` (an adapter app) is preferred by the callers when registered; this module is the built-in
fallback and the only sender the sandbox has. Free-form text is accepted by Meta within 24 h of the recipient's last
message; outside that window a template is required, hence the optional template settings."""

import re

import frappe
import requests
from frappe import _
from frappe.utils import cstr

HTTP_TIMEOUT = 15
KAPSO_API_URL_DEFAULT = "https://api.kapso.ai/meta/whatsapp/v24.0"
IDIOMA_PLANTILLA_DEFAULT = "es_MX"


def ajustes():
	"""The Kapso settings as a dict, api_key decrypted; the URL and language fall back to the defaults. The sender's
	phone_number_id is the one of the channel ENFA Settings.canal_envios names (instructions-26122216: alerts never
	go out on the public number); the flat kapso_phone_number_id is read only while no channel row exists. A blocked
	channel (inactive, no number, productive without approval) leaves the sender unconfigured."""
	from enfa_marketplace import canales

	doc = frappe.get_single("ENFA Settings")
	canal = canales.canal_de("canal_envios")
	bloqueado = canales.bloqueo(canal)[0] if canal else False
	return frappe._dict(
		url=(cstr(doc.get("kapso_api_url")).strip() or KAPSO_API_URL_DEFAULT).rstrip("/"),
		phone_number_id=cstr(canal.phone_number_id if canal else doc.get("kapso_phone_number_id")).strip(),
		api_key=doc.get_password("kapso_api_key", raise_exception=False),
		plantilla=cstr(doc.get("kapso_plantilla_aviso_transportista")).strip(),
		idioma=cstr(doc.get("kapso_plantilla_idioma")).strip() or IDIOMA_PLANTILLA_DEFAULT,
		canal=canal.name if canal else None,
		bloqueado=bloqueado,
	)


def configurado(cfg=None):
	cfg = cfg or ajustes()
	return bool(cfg.phone_number_id and cfg.api_key and not cfg.get("bloqueado"))


def destinatario_meta(telefono):
	"""Meta addresses recipients by the E.164 digits without the +."""
	return re.sub(r"\D", "", cstr(telefono))


def enviar_texto(telefono, texto, cfg=None):
	"""Free-form text. Returns Meta's message id (or True when the answer carries none)."""
	return _enviar({"type": "text", "text": {"body": texto}}, telefono, cfg)


def enviar_plantilla(telefono, plantilla, parametros, idioma=None, cfg=None):
	"""An approved template with its body parameters, in order, as text."""
	cfg = cfg or ajustes()
	mensaje = {
		"type": "template",
		"template": {
			"name": plantilla,
			"language": {"code": idioma or cfg.idioma},
			"components": [
				{"type": "body", "parameters": [{"type": "text", "text": cstr(p)} for p in parametros]},
			],
		},
	}
	return _enviar(mensaje, telefono, cfg)


def bloquear_usuario(telefono, cfg=None):
	"""Meta's Block Users API through Kapso's proxy (POST /{phone_number_id}/block_users, instructions-26122217):
	Meta only accepts numbers that wrote within the last 24 h. Raises on HTTP errors or when Meta lists the user as
	failed; returns Meta's answer."""
	cfg = cfg or ajustes()
	if not configurado(cfg):
		frappe.throw(_("Kapso no está configurado en ENFA Settings (canal de envíos y API key)."))
	respuesta = requests.post(
		f"{cfg.url}/{cfg.phone_number_id}/block_users",
		json={"messaging_product": "whatsapp", "block_users": [{"user": "+" + destinatario_meta(telefono)}]},
		headers={"X-API-Key": cfg.api_key, "Content-Type": "application/json"},
		timeout=HTTP_TIMEOUT,
	)
	respuesta.raise_for_status()
	datos = respuesta.json() if respuesta.content else {}
	fallidos = ((datos or {}).get("block_users") or {}).get("failed_users") or []
	if fallidos:
		raise MetaBloqueoError(f"Meta no bloqueó el número: {fallidos}")
	return datos


class MetaBloqueoError(Exception):
	pass


def _enviar(mensaje, telefono, cfg=None):
	cfg = cfg or ajustes()
	if not configurado(cfg):
		frappe.throw(_("Kapso no está configurado en ENFA Settings (Phone Number ID y API key)."))
	cuerpo = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": destinatario_meta(telefono), **mensaje}
	respuesta = requests.post(
		f"{cfg.url}/{cfg.phone_number_id}/messages",
		json=cuerpo,
		headers={"X-API-Key": cfg.api_key, "Content-Type": "application/json"},
		timeout=HTTP_TIMEOUT,
	)
	respuesta.raise_for_status()
	datos = respuesta.json() if respuesta.content else {}
	mensajes = (datos or {}).get("messages") or []
	return (mensajes[0].get("id") if mensajes and isinstance(mensajes[0], dict) else None) or True
