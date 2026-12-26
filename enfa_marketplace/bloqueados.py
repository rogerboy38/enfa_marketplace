"""Blocking of unwanted WhatsApp numbers in two layers, with an attempt threshold (instructions-26122217/18).

Layer 1, the local list: DocType Numero Bloqueado (E.164 number with +, reason, when, who, origin, Meta status,
previous attempts). The router registers the inbound that opens every new run with `registrar_intento_whatsapp`,
once per run and before any branch (a resumed wait only asks `esta_bloqueado`); the policy in ENFA Settings decides
what counts (instructions-26122302, policy A, because the router cannot classify an inbound as unwanted): with
intentos_solo_numeros_desconocidos on (default) a number the system already knows (Customer, Supplier, Lead or any
Contact Phone: `whatsapp.conocido_como`, the referral promotion's predicate) is omitted, never counted nor blocked;
a message inside minutos_agrupacion_intentos (default 10) of the last counted attempt is stored as `agrupado` and
does not count, so a burst is one attempt; the rest are counted (Intento Numero WhatsApp) and when the number reaches
intentos_bloqueo_whatsapp attempts (default 3) within ventana_intentos_bloqueo_horas (default 24 h) it is blocked
locally. A blocked number is ignored at once: the router gets accion "ignorar" from `registrar_intento_whatsapp`
(or asks `esta_bloqueado`) and creates nothing, answers nothing, notifies nobody; the `@endpoint` wrapper enforces
the same on this side with {"error": "numero_bloqueado"} on every other endpoint.

Layer 2, Meta: when ENFA Settings.bloqueo_meta_habilitado is on (off until Meta approves the number) and the number
wrote within the last 24 h (the only case Meta's Block Users API accepts), the block also calls Meta through Kapso's
proxy (POST /{phone_number_id}/block_users on the sending channel). A Meta failure is recorded and never undoes the
local block. `desbloquear_numero_whatsapp` sets activo = 0 and resets the attempt count (attempts before the unblock no
longer count). The platform's own channel numbers can never be blocked. Numbers are grouped by their normalised
E.164 form (Mexican 52 / 521 variants are one number)."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, get_datetime, now_datetime

from enfa_marketplace import kapso

DOCTYPE = "Numero Bloqueado"
INTENTOS = "Intento Numero WhatsApp"
ENDPOINTS_PERMITIDOS = ("esta_bloqueado", "registrar_intento_whatsapp", "bloquear_numero_whatsapp", "desbloquear_numero_whatsapp")
ORIGEN_BOT, ORIGEN_DESK, ORIGEN_API = "WhatsApp bot", "Desk", "API"
CONTADO, BLOQUEADO, IGNORADO, AGRUPADO = "contado", "bloqueado", "ignorado", "agrupado"
UMBRAL_DEFAULT, VENTANA_DEFAULT = 3, 24
SOLO_DESCONOCIDOS_DEFAULT, MINUTOS_AGRUPACION_DEFAULT = 1, 10


def config():
	def leer(campo):
		return frappe.db.get_single_value("ENFA Settings", campo)

	def leer_o(campo, semilla):
		"""The stored value, or the seed while the row is still empty (a site migrated before the patch ran): the
		fail-safe side of each policy knob is its default; a 0 staff set is kept."""
		valor = leer(campo)
		return semilla if valor in (None, "") else cint(valor)

	return frappe._dict(
		umbral=cint(leer("intentos_bloqueo_whatsapp")) or UMBRAL_DEFAULT,
		ventana=cint(leer("ventana_intentos_bloqueo_horas")) or VENTANA_DEFAULT,
		meta_habilitado=bool(cint(leer("bloqueo_meta_habilitado"))),
		solo_desconocidos=bool(leer_o("intentos_solo_numeros_desconocidos", SOLO_DESCONOCIDOS_DEFAULT)),
		minutos_agrupacion=max(leer_o("minutos_agrupacion_intentos", MINUTOS_AGRUPACION_DEFAULT), 0),
	)


def conocido_como(telefono):
	"""cliente | transportista | lead | contacto when the system already knows the number, else None."""
	from enfa_marketplace.api.whatsapp import conocido_como as _conocido_como

	return _conocido_como(telefono)


def normalizar(telefono):
	"""E.164 with + (the first stored variant), or None when the value is not a phone number."""
	from enfa_marketplace.api.whatsapp import variantes_telefono

	variantes = variantes_telefono(telefono)
	return variantes[0] if variantes else None


def _variantes(telefono):
	from enfa_marketplace.api.whatsapp import variantes_telefono

	return variantes_telefono(telefono)


def canonico(telefono):
	"""One stored form per subscriber: the number already used by its block row or its attempts (any 52 / 521
	variant), else the incoming E.164 form. Keeps every row of a number under the same `numero`."""
	variantes = _variantes(telefono)
	if not variantes:
		return None
	previo = frappe.db.get_value(DOCTYPE, {"numero": ["in", variantes]}, "numero") or frappe.db.get_value(
		INTENTOS, {"numero": ["in", variantes]}, "numero", order_by="creation desc"
	)
	return previo or variantes[0]


def fila_bloqueo(telefono, solo_activa=True):
	"""The block row of a number (any stored variant), active ones only by default, or None."""
	variantes = _variantes(telefono)
	if not variantes:
		return None
	filtros = {"numero": ["in", variantes]}
	if solo_activa:
		filtros["activo"] = 1
	return frappe.db.get_value(
		DOCTYPE,
		filtros,
		["name", "numero", "motivo", "fecha_bloqueo", "fecha_desbloqueo", "bloqueado_meta", "origen", "intentos_previos", "activo"],
		as_dict=True,
	)


def esta_bloqueado(telefono):
	return fila_bloqueo(telefono)


def es_numero_de_canal(telefono):
	variantes = _variantes(telefono)
	return bool(variantes) and bool(frappe.db.exists("Canal WhatsApp", {"numero": ["in", variantes]}))


def bloquear_en_meta(doc, escribio_24h, via_meta=None):
	"""Meta's Block Users API for a row, when allowed: via_meta None = ENFA Settings.bloqueo_meta_habilitado.
	Records the outcome on the row; returns (bloqueado_meta, motivo_meta)."""
	if via_meta is None:
		via_meta = config().meta_habilitado
	if not via_meta:
		return False, "meta_deshabilitado"
	if not escribio_24h:
		return False, "fuera_de_24h"
	if not kapso.configurado():
		return False, "kapso_no_configurado"
	try:
		kapso.bloquear_usuario(doc.numero)
		doc.db_set({"bloqueado_meta": 1, "fecha_bloqueo_meta": now_datetime(), "respuesta_meta": None}, update_modified=False)
		return True, None
	except Exception as e:
		frappe.log_error(title=f"ENFA bloqueo Meta {doc.numero}", message=frappe.get_traceback())
		doc.db_set({"respuesta_meta": cstr(e)[:500]}, update_modified=False)
		return False, "error_meta"


def bloquear(telefono, motivo=None, notas=None, origen=ORIGEN_BOT, escribio_24h=False, via_meta=None, intentos_previos=None):
	"""Local block (create, or reactivate / annotate the existing row) plus the optional Meta block. Returns
	{numero, bloqueado, bloqueado_meta, motivo, motivo_meta, creado, registro}."""
	variantes = _variantes(telefono)
	numero = canonico(telefono)
	if es_numero_de_canal(numero):
		from enfa_marketplace.api.whatsapp import ErrorCanal

		raise ErrorCanal("numero_protegido", numero=numero)
	existente = frappe.db.get_value(DOCTYPE, {"numero": ["in", variantes]}, "name")
	creado = not existente
	if existente:
		doc = frappe.get_doc(DOCTYPE, existente)
		if motivo and motivo != doc.motivo:
			doc.motivo = f"{doc.motivo}\n{motivo}" if doc.motivo else motivo
		if notas:
			doc.notas = f"{doc.notas}\n{notas}" if doc.notas else notas
		if not doc.activo:
			doc.fecha_bloqueo = now_datetime()
			doc.bloqueado_por = frappe.session.user
			doc.fecha_desbloqueo = None
		doc.activo = 1
		doc.origen = origen
		if intentos_previos is not None:
			doc.intentos_previos = cint(intentos_previos)
		doc.flags.ignore_permissions = True
		doc.save()
	else:
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"numero": numero,
				"motivo": motivo,
				"notas": notas,
				"origen": origen,
				"activo": 1,
				"intentos_previos": cint(intentos_previos) if intentos_previos is not None else 0,
			}
		)
		doc.insert(ignore_permissions=True)
	if doc.bloqueado_meta:
		bloqueado_meta, motivo_meta = True, "ya_bloqueado_meta"
	else:
		bloqueado_meta, motivo_meta = bloquear_en_meta(doc, escribio_24h, via_meta)
	return {
		"numero": doc.numero,
		"bloqueado": True,
		"bloqueado_meta": bloqueado_meta,
		"motivo": doc.motivo,
		"motivo_meta": motivo_meta,
		"creado": creado,
		"registro": doc.name,
	}


def desbloquear(telefono, motivo=None):
	"""activo = 0 on the row (Meta's unblock is not automated); attempts before now stop counting."""
	fila = fila_bloqueo(telefono, solo_activa=False)
	if not fila:
		return {"numero": normalizar(telefono), "bloqueado": False, "desbloqueado": False, "registro": None}
	doc = frappe.get_doc(DOCTYPE, fila.name)
	estaba = bool(doc.activo)
	if estaba:
		doc.activo = 0
		doc.fecha_desbloqueo = now_datetime()
		nota = _("Desbloqueado por {0}").format(frappe.session.user) + (f": {motivo}" if motivo else "")
		doc.notas = f"{doc.notas}\n{nota}" if doc.notas else nota
		doc.flags.ignore_permissions = True
		doc.save()
	return {"numero": doc.numero, "bloqueado": False, "desbloqueado": estaba, "registro": doc.name}


def _intento(numero, origen, run_id, message_id, resultado, motivo=None):
	doc = frappe.get_doc(
		{
			"doctype": INTENTOS,
			"numero": numero,
			"fecha_intento": now_datetime(),
			"origen": origen or ORIGEN_BOT,
			"run_id": cstr(run_id)[:140] or None,
			"message_id": cstr(message_id)[:140] or None,
			"resultado": resultado,
			"motivo": cstr(motivo)[:140] or None,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def contar(telefono, ventana_horas, desde=None):
	"""Attempts of the number (any variant) inside the window, not counting ignored ones nor those before `desde`
	(the last unblock)."""
	variantes = _variantes(telefono)
	limite = add_to_date(now_datetime(), hours=-ventana_horas)
	if desde and get_datetime(desde) > limite:
		limite = get_datetime(desde)
	return frappe.db.count(
		INTENTOS, {"numero": ["in", variantes], "fecha_intento": [">", limite], "resultado": ["in", [CONTADO, BLOQUEADO]]}
	)


def _contado_hace_poco(telefono, minutos, desde=None):
	"""Whether a counted attempt of the number (any variant) exists inside the last `minutos`, not before `desde`."""
	limite = add_to_date(now_datetime(), minutes=-minutos)
	if desde and get_datetime(desde) > limite:
		limite = get_datetime(desde)
	return bool(
		frappe.db.exists(
			INTENTOS,
			{"numero": ["in", _variantes(telefono)], "fecha_intento": [">", limite], "resultado": ["in", [CONTADO, BLOQUEADO]]},
		)
	)


def registrar_intento(telefono, origen=ORIGEN_BOT, run_id=None, message_id=None):
	"""The inbound that opened a new run: ignored when the number is already blocked; omitted when the system knows
	the number and the policy counts unknown numbers only; otherwise counted (a message inside the grouping minutes
	of the last counted attempt is stored as agrupado and does not count), and the number is blocked (Meta too when
	enabled: the attempt itself is within 24 h) on reaching the threshold inside the window. The same message_id is
	never counted twice."""
	numero = canonico(telefono)
	cfg = config()
	fila = esta_bloqueado(numero)
	if fila:
		_intento(numero, origen, run_id, message_id, IGNORADO, motivo="numero_bloqueado")
		return {
			"bloqueado": True,
			"accion": "ignorar",
			"numero": numero,
			"motivo": fila.motivo,
			"bloqueado_meta": bool(fila.bloqueado_meta),
			"umbral": cfg.umbral,
		}
	inactiva = fila_bloqueo(numero, solo_activa=False)
	desde = inactiva.fecha_desbloqueo if inactiva else None
	respuesta = {
		"bloqueado": False,
		"accion": "contar",
		"numero": numero,
		"intentos": 0,
		"umbral": cfg.umbral,
		"ventana_horas": cfg.ventana,
		"repetido": False,
		"agrupado": False,
	}
	if cfg.solo_desconocidos:
		tipo = conocido_como(numero)
		if tipo:
			respuesta.update(accion="omitir", motivo="numero_conocido", conocido_como=tipo, intentos=contar(numero, cfg.ventana, desde))
			return respuesta
	repetido = bool(message_id) and bool(frappe.db.exists(INTENTOS, {"message_id": cstr(message_id)[:140]}))
	agrupado = False
	if not repetido:
		agrupado = cfg.minutos_agrupacion > 0 and _contado_hace_poco(numero, cfg.minutos_agrupacion, desde)
		intento = _intento(
			numero,
			origen,
			run_id,
			message_id,
			AGRUPADO if agrupado else CONTADO,
			motivo=_("Menos de {0} min desde el intento anterior").format(cfg.minutos_agrupacion) if agrupado else None,
		)
	n = contar(numero, cfg.ventana, desde)
	if n >= cfg.umbral and not repetido and not agrupado:
		r = bloquear(
			numero,
			motivo=_("{0} intentos en {1} h").format(n, cfg.ventana),
			origen=origen or ORIGEN_BOT,
			escribio_24h=True,
			intentos_previos=n,
		)
		intento.db_set(
			{"resultado": BLOQUEADO, "bloqueado_meta": 1 if r["bloqueado_meta"] else 0,
			 "fecha_bloqueo_meta": now_datetime() if r["bloqueado_meta"] else None},
			update_modified=False,
		)
		return {
			"bloqueado": True,
			"accion": "bloquear",
			"numero": numero,
			"bloqueado_meta": r["bloqueado_meta"],
			"motivo": r["motivo"],
			"motivo_meta": r["motivo_meta"],
			"intentos": n,
			"umbral": cfg.umbral,
			"registro": r["registro"],
		}
	respuesta.update(intentos=n, repetido=repetido, agrupado=agrupado)
	return respuesta


def datos(fila):
	"""The lookup answer for a block row (None → not blocked)."""
	if not fila:
		return {"bloqueado": False, "numero": None, "motivo": None, "fecha_bloqueo": None, "bloqueado_meta": False}
	return {
		"bloqueado": True,
		"numero": fila.numero,
		"motivo": fila.motivo,
		"fecha_bloqueo": cstr(fila.fecha_bloqueo) or None,
		"bloqueado_meta": bool(fila.bloqueado_meta),
	}
