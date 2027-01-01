"""WhatsApp (Kapso) channel on the Frappe side (Spec v6 12): identity, the 9 endpoints of 12.1 and the carrier fan-out.

Identity (instructions-26121401): the Customer / Supplier linked to a Contact whose Contact Phone matches the caller,
digits only on both sides (+, spaces, dashes, dots and parentheses dropped). custom_whatsapp on Customer / Supplier,
when the field is installed, is the fallback. The caller's phone is read only
from the request root (`phone`, set by Kapso from the WhatsApp context), never from the agent's tool arguments
(`input`), so a model cannot act for another number.

Auth (K3): every endpoint needs a logged-in API user with the role ROL_BOT (header
`Authorization: token <api_key>:<api_secret>` of a dedicated user, which has no other role and no DocType
permission), plus, when ENFA Settings.whatsapp_secreto_firma is set, an HMAC-SHA256 signature of the body
(X-ENFA-Timestamp, X-ENFA-Signature). Endpoints act on the caller's own records only, with ignore_permissions.

Responses are plain JSON bodies (no Frappe "message" wrapper), as the Kapso workflows read them. Business errors
are HTTP 200 with {"error": "<code>", ...}; auth failures are HTTP 403.

Carriers report the operational state of an awarded trip with actualizar_estado_operativo_carrier (Task 4): the phone
identifies them, the state machine and the bitácora row are the portal's (api.transportista).

Fan-out: on_viaje_abierto (Viaje on_update) queues fanout_nueva_carga on the transition into Abierto. The messages
(template enfa_nueva_carga, parameters from parametros_nueva_carga) are sent by the sender registered with the
`enfa_whatsapp_sender` hook; until one is registered the fan-out only logs its recipients.
"""

import hashlib
import hmac
import json
import re
import time
import unicodedata

import frappe
import requests
from frappe import _
from frappe.utils import add_days, cint, cstr, flt, get_datetime, getdate, now_datetime, sbool, today
from werkzeug.wrappers import Response

from enfa_marketplace import alta_manual, bloqueados, canales, comisiones, referidos

E164 = re.compile(r"^\+[1-9]\d{7,14}$")
ROL_BOT = "ENFA WhatsApp Bot"
VENTANA_FIRMA_SEG = 300
ESTADOS_CARGA = ("Asignado", "En Transito")
ETAPA_COTIZAR = "Cotizar"  # Sales Stage of a WhatsApp lead's Opportunity (patch v1_2.etapa_venta_cotizar)


class ErrorCanal(Exception):
	"""A business error returned to the workflow as {"error": codigo, **datos} (HTTP 200)."""

	def __init__(self, codigo, **datos):
		super().__init__(codigo)
		self.datos = {"error": codigo, **datos}


# phone numbers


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


def variantes_telefono(telefono):
	"""Stored forms that match an incoming number. WhatsApp sends wa_id digits without the +; Mexican mobiles may
	arrive with or without the legacy 1 after +52 (+521XXXXXXXXXX / +52XXXXXXXXXX), both the same subscriber."""
	numero = normalizar_whatsapp(str(telefono or ""))
	if not numero:
		return []
	if not numero.startswith("+") and numero.isdigit():
		numero = "+" + numero
	if not E164.match(numero):
		return []
	variantes = [numero]
	if re.fullmatch(r"\+521\d{10}", numero):
		variantes.append("+52" + numero[4:])
	elif re.fullmatch(r"\+52\d{10}", numero):
		variantes.append("+521" + numero[3:])
	return variantes


def variantes_digitos(telefono):
	"""Digit-only forms of an incoming number, matched against digit-only Contact Phones: as sent, and for Mexico
	with or without the legacy 1 after 52 and the bare 10-digit national number (stored without country code)."""
	digitos = re.sub(r"\D", "", str(telefono or ""))
	if len(digitos) < 10 or len(digitos) > 15:
		return []
	variantes = {digitos}
	if re.fullmatch(r"521\d{10}", digitos):
		variantes |= {"52" + digitos[3:], digitos[3:]}
	elif re.fullmatch(r"52\d{10}", digitos):
		variantes |= {"521" + digitos[2:], digitos[2:]}
	elif len(digitos) == 10:
		variantes |= {"52" + digitos, "521" + digitos}
	return sorted(variantes)


def _sql_digitos(columna):
	"""A stored phone with +, spaces, dashes, dots and parentheses dropped (SQL side of the digit-only match)."""
	return f"replace(replace(replace(replace(replace(replace({columna}, '+', ''), ' ', ''), '-', ''), '.', ''), '(', ''), ')', '')"


_TELEFONO_LIMPIO = _sql_digitos("cp.phone")


def _parte_por_contacto(doctype, telefono):
	"""Enabled Customer / Supplier linked to a Contact with a matching Contact Phone. Several matches: the one whose
	matching number is the Contact's primary mobile, then the most recently changed Contact."""
	variantes = variantes_digitos(telefono)
	if not variantes:
		return None
	filas = frappe.db.sql(
		f"""
		select dl.link_name
		from `tabContact Phone` cp
		join `tabDynamic Link` dl
			on dl.parent = cp.parent and dl.parenttype = 'Contact' and dl.link_doctype = %(doctype)s
		join `tab{doctype}` parte on parte.name = dl.link_name and parte.disabled = 0
		where cp.parenttype = 'Contact' and {_TELEFONO_LIMPIO} in %(variantes)s
		order by cp.is_primary_mobile_no desc, cp.modified desc, dl.link_name
		limit 1
		""",
		{"doctype": doctype, "variantes": tuple(variantes)},
	)
	return filas[0][0] if filas else None


def _parte(doctype, telefono):
	parte = _parte_por_contacto(doctype, telefono)
	if parte or not frappe.db.has_column(doctype, "custom_whatsapp"):
		return parte
	variantes = variantes_telefono(telefono)
	if not variantes:
		return None
	return frappe.db.get_value(doctype, {"custom_whatsapp": ["in", variantes], "disabled": 0}, "name")


def conocido_como(telefono):
	"""How the system already knows a number: "cliente" (Customer), "transportista" (Supplier), "lead" (Lead) or
	"contacto" (any Contact Phone), else None. The one predicate for "new to the system": the referral promotion
	(decision 4) and the attempt policy of the number blocking (instructions-26122302) both use it."""
	if cliente_de(telefono):
		return "cliente"
	if transportista_de(telefono):
		return "transportista"
	if lead_de(telefono):
		return "lead"
	variantes = variantes_digitos(telefono)
	if variantes and frappe.db.sql(
		f"select 1 from `tabContact Phone` cp where cp.parenttype = 'Contact' and {_TELEFONO_LIMPIO} in %(variantes)s limit 1",
		{"variantes": tuple(variantes)},
	):
		return "contacto"
	return None


def lead_de(telefono):
	"""Lead of a caller (instructions-26121709): mobile_no / phone / whatsapp_no matching digit-only, else a Contact
	linked to a Lead with a matching Contact Phone. Several: the oldest."""
	variantes = variantes_digitos(telefono)
	if not variantes:
		return None
	campos = " or ".join(f"{_sql_digitos('l.' + c)} in %(variantes)s" for c in ("mobile_no", "phone", "whatsapp_no"))
	filas = frappe.db.sql(
		f"select l.name from `tabLead` l where {campos} order by l.creation, l.name limit 1",
		{"variantes": tuple(variantes)},
	) or frappe.db.sql(
		f"""
		select l.name
		from `tabContact Phone` cp
		join `tabDynamic Link` dl on dl.parent = cp.parent and dl.parenttype = 'Contact' and dl.link_doctype = 'Lead'
		join `tabLead` l on l.name = dl.link_name
		where cp.parenttype = 'Contact' and {_TELEFONO_LIMPIO} in %(variantes)s
		order by cp.is_primary_mobile_no desc, l.creation, l.name
		limit 1
		""",
		{"variantes": tuple(variantes)},
	)
	return filas[0][0] if filas else None


def cliente_de(telefono):
	return _parte("Customer", telefono)


def transportista_de(telefono):
	return _parte("Supplier", telefono)


# auth and plumbing


def firma_valida(secreto, timestamp, cuerpo, firma, ahora=None):
	"""HMAC-SHA256 hex of "<timestamp>.<body>" with the shared secret, within VENTANA_FIRMA_SEG of now."""
	try:
		ts = int(timestamp)
	except (TypeError, ValueError):
		return False
	if abs((ahora or time.time()) - ts) > VENTANA_FIRMA_SEG:
		return False
	if isinstance(cuerpo, str):
		cuerpo = cuerpo.encode()
	esperada = hmac.new(secreto.encode(), f"{ts}.".encode() + (cuerpo or b""), hashlib.sha256).hexdigest()
	return hmac.compare_digest(esperada, str(firma or ""))


def _autenticar():
	if frappe.session.user == "Guest" or ROL_BOT not in frappe.get_roles():
		raise frappe.PermissionError(_("Solo el usuario API de WhatsApp."))
	secreto = frappe.get_single("ENFA Settings").get_password("whatsapp_secreto_firma", raise_exception=False)
	if not secreto:
		return
	request = getattr(frappe, "request", None)
	if not request or not firma_valida(
		secreto,
		request.headers.get("X-ENFA-Timestamp"),
		request.get_data(),
		request.headers.get("X-ENFA-Signature"),
	):
		raise frappe.PermissionError(_("Firma de WhatsApp inválida."))


def _json(datos, status=200):
	return Response(json.dumps(datos, default=str, ensure_ascii=False), status=status, mimetype="application/json")


def _dict(valor):
	if isinstance(valor, str):
		try:
			valor = json.loads(valor)
		except ValueError:
			return {}
	return valor if isinstance(valor, dict) else {}


def telefono_del_cuerpo(cuerpo):
	"""The caller's phone from the request root, set by the workflow from the WhatsApp context: `phone`,
	`phone_number`, `context.phone_number` or `context.contact.wa_id` (instructions-26121404). Never from `input`."""
	contexto = _dict(cuerpo.get("context"))
	contacto = _dict(contexto.get("contact"))
	return cuerpo.get("phone") or cuerpo.get("phone_number") or contexto.get("phone_number") or contacto.get("wa_id")


def endpoint(fn):
	"""Whitelisted POST endpoint: auth, then fn(telefono, args) → dict. args = the body plus the agent's tool
	arguments (`input`); the caller's phone comes from the body root only."""

	def wrapper(**kwargs):
		try:
			_autenticar()
		except frappe.PermissionError as e:
			return _json({"error": "no_autorizado", "mensaje": str(e)}, status=403)
		kwargs.pop("cmd", None)
		entrada = kwargs.get("input")
		if isinstance(entrada, str):
			try:
				entrada = json.loads(entrada)
			except ValueError:
				entrada = None
		args = frappe._dict({k: v for k, v in kwargs.items() if k != "input"})
		if isinstance(entrada, dict):
			args.update({k: v for k, v in entrada.items() if k not in ("phone", "phone_number")})
		telefono = telefono_del_cuerpo(kwargs)
		# instructions-26122217: a blocked number gets nothing from this side (no Lead, no data, no notification); only
		# the block list lookup and the block endpoint stay reachable, so the router can check and act
		if fn.__name__ not in bloqueados.ENDPOINTS_PERMITIDOS and bloqueados.esta_bloqueado(telefono):
			return _json({"error": "numero_bloqueado"})
		frappe.db.savepoint("enfa_whatsapp")
		try:
			return _json(fn(telefono, args))
		except ErrorCanal as e:
			frappe.db.rollback(save_point="enfa_whatsapp")
			return _json(e.datos)
		except frappe.ValidationError as e:
			frappe.db.rollback(save_point="enfa_whatsapp")
			frappe.clear_last_message()
			return _json({"error": "no_procesado", "mensaje": frappe.utils.strip_html(str(e))})

	# name and docstring only: functools.wraps would set __wrapped__, and frappe.call reads the signature through
	# it, passing only (telefono, args) instead of the request body
	for attr in ("__module__", "__name__", "__qualname__", "__doc__"):
		setattr(wrapper, attr, getattr(fn, attr))
	return frappe.whitelist(methods=["POST"])(wrapper)


def _requerir(args, *campos):
	for campo in campos:
		if args.get(campo) in (None, ""):
			raise ErrorCanal("falta_campo", campo=campo)


def _cliente(telefono):
	cliente = cliente_de(telefono)
	if not cliente:
		raise ErrorCanal("no_autorizado")
	return cliente


def _transportista(telefono):
	transportista = transportista_de(telefono)
	if not transportista:
		raise ErrorCanal("no_autorizado")
	return transportista


def _viaje_del_cliente(cliente, viaje):
	"""The customer's own trip; anything else (missing or someone else's) is the same error, never a hint.
	Accepts a Viaje name, or a COT-/CPQ- reference resolved to its Viaje (instructions-26121904)."""
	ref = (viaje or "").strip()
	if ref and not frappe.db.exists("Viaje", ref):
		if ref.upper().startswith("COT-"):
			ref = frappe.db.get_value("Cotizacion Transportista", ref, "viaje") or ref
		elif ref.upper().startswith("CPQ-"):
			ref = frappe.db.get_value("Cotizacion Flete", ref, "viaje") or ref
	doc = frappe.get_doc("Viaje", ref) if ref and frappe.db.exists("Viaje", ref) else None
	if not doc or doc.cliente != cliente:
		raise ErrorCanal("viaje_no_encontrado")
	return doc


# formatting (template parameters are pre-formatted strings, never raw values)


def fmt_fecha(valor):
	return getdate(valor).strftime("%d/%m/%Y") if valor else ""


def fmt_fecha_hora(valor):
	return get_datetime(valor).strftime("%d/%m/%Y %H:%M") if valor else ""


def fmt_monto(valor):
	texto = f"{flt(valor):,.2f}"
	return texto[:-3] if texto.endswith(".00") else texto


def fmt_carga(viaje):
	"""Load text for carriers: weight in tonnes (peso_kg stores kilograms) plus the description."""
	partes = []
	if flt(viaje.peso_kg):
		partes.append(_("{0} toneladas").format(f"{flt(viaje.peso_kg) / 1000:,.1f}".removesuffix(".0")))
	if (viaje.carga or "").strip():
		partes.append(viaje.carga.strip())
	return ", ".join(partes) or _("Carga general")


def calificacion_transportista(transportista):
	"""Average Viaje.rating (stored 0-1) of the carrier's rated trips, on a 5-star scale; None without ratings."""
	promedio = frappe.db.sql(
		"select avg(rating) from `tabViaje` where transportista = %s and rating > 0", (transportista,)
	)[0][0]
	return round(flt(promedio) * 5, 1) if promedio else None


# 12.1 endpoints


@endpoint
def identify_contact(telefono, args):
	"""Router (W1): who is calling. role = customer | carrier | both | unknown; only the caller's own records.
	Always the same keys; customer / supplier / display_name are null when they do not apply."""
	cliente, transportista = cliente_de(telefono), transportista_de(telefono)
	datos = {
		"role": "unknown",
		"customer": cliente,
		"supplier": transportista,
		"display_name": None,
		# invitations are not tracked on this side yet: the workflow knows whether a W2 execution is waiting
		"open_bid_request": None,
		"open_viajes": [],
		"locale": None,
		# carrier additions (instructions-26121708): its public slug and the open trips it can bid on, as objects;
		# open_viajes above stays the customer's own trips as strings (existing prompts read it)
		"supplier_slug": None,
		"viajes_abiertos": [],
		# instructions-26121709: the caller's Lead, if any (registrar_lead_whatsapp creates one for an unknown
		# number); role stays "unknown" for a Lead, which is not a customer yet
		"lead": lead_de(telefono),
		"whatsapp_registered": False,
		# instructions-26122212: an open manual-onboarding request for this number (the router does not ask again)
		"alta_manual_pendiente": False,
	}
	if cliente and transportista:
		datos["role"] = "both"
	elif cliente or transportista:
		datos["role"] = "customer" if cliente else "carrier"
	if cliente:
		cli = frappe.db.get_value("Customer", cliente, ["customer_name", "language"], as_dict=True)
		abiertos = frappe.get_all(
			"Viaje",
			filters={"cliente": cliente, "status": "Abierto"},
			fields=["name", "origen", "destino", "fecha"],
			order_by="fecha asc",
		)
		datos.update(
			display_name=cli.customer_name,
			open_viajes=[f"{v.name} · {v.origen} → {v.destino} · {fmt_fecha(v.fecha)}" for v in abiertos],
			locale=cli.language,
		)
	if transportista:
		sup = frappe.db.get_value("Supplier", transportista, ["supplier_name", "language", "custom_slug"], as_dict=True)
		datos["display_name"] = datos["display_name"] or sup.supplier_name
		datos["locale"] = datos["locale"] or sup.language
		datos["supplier_slug"] = sup.custom_slug or None
		datos["viajes_abiertos"] = viajes_abiertos_para(transportista)
	datos["locale"] = datos["locale"] or frappe.db.get_single_value("System Settings", "language") or "es"
	datos["whatsapp_registered"] = bool(cliente or transportista or datos["lead"])
	datos["alta_manual_pendiente"] = alta_manual.solicitud_abierta(telefono) is not None
	return datos


@endpoint
def cotizar_y_crear_viaje(telefono, args):
	"""Customer: route + Cotizacion Flete engine → quote Enviada → published: its Viaje opens (Abierto, fans out to
	carriers). The price returned is an ESTIMATE; the final price is the accepted carrier bid's precio_cliente (K1).
	The quote is never accepted here (instructions-26121804): the first bid makes it Cotizada, and it becomes Aceptada
	only when the customer explicitly accepts a bid (listar_cotizaciones → aceptar_cotizacion)."""
	from enfa_marketplace import estimacion

	cliente = cliente_de(telefono)
	cliente_nuevo = None
	if not cliente:
		# instructions-26121711: a caller with a Lead becomes a Customer (Lead → Opportunity → Customer); rolled
		# back with the rest when the quote fails
		if not lead_de(telefono):
			raise ErrorCanal("no_autorizado")
		cliente_nuevo = convertir_a_customer(telefono)
		cliente = cliente_nuevo["customer"]
	_requerir(args, "origen", "destino")
	origen, destino = str(args.origen).strip(), str(args.destino).strip()
	if origen.casefold() == destino.casefold():
		raise ErrorCanal("origen_igual_destino")
	unidad = args.get("tipo_de_unidad") and frappe.db.get_value(
		"Tipo de Unidad", {"name": args.tipo_de_unidad, "activo": 1}, "name"
	)
	if not unidad:
		raise ErrorCanal(
			"falta_campo",
			campo="tipo_de_unidad",
			opciones=frappe.get_all("Tipo de Unidad", filters={"activo": 1}, pluck="name", order_by="name"),
		)
	_requerir(args, "fecha")
	try:
		fecha = getdate(args.fecha)
	except Exception:
		raise ErrorCanal("falta_campo", campo="fecha")
	if fecha < getdate(today()):
		raise ErrorCanal("fecha_pasada")
	peso_kg = flt(args.get("peso_kg"))
	if peso_kg < 0:
		raise ErrorCanal("peso_invalido")

	try:
		ruta = estimacion.calcular_ruta(origen, destino)
	except requests.RequestException as e:
		frappe.log_error(title="ENFA WhatsApp cotizar_y_crear_viaje: ruta", message=frappe.get_traceback())
		status = getattr(getattr(e, "response", None), "status_code", None)
		if status in (401, 403):
			# the routing provider refused the key (Google Routes API disabled or key restricted): retrying
			# will not help, staff must fix ENFA Settings
			raise ErrorCanal("ruta_no_configurada")
		raise ErrorCanal("ruta_demorada")
	if not ruta or not flt(ruta.distancia_km):
		raise ErrorCanal("ruta_no_encontrada")

	cf = frappe.get_doc(
		{
			"doctype": "Cotizacion Flete",
			"cliente": cliente,
			"company": comisiones.company_plataforma(),
			"custom_origen_publico": "WhatsApp",  # 2C (instructions-27010101): the channel stamp; registrar_lead_folio already assumed it
			"origen": origen,
			"destino": destino,
			"fecha_viaje": fecha,
			"tipo_de_unidad": unidad,
			"carga": args.get("carga"),
			"fuente_ruta": "Google Maps" if ruta.fuente == "Google Maps" else "Manual",
			"distancia_km": flt(ruta.distancia_km, 1),
			"duracion_horas": flt(ruta.duracion_horas, 2),
			"casetas_ida_api": flt(ruta.casetas_api, 2),
		}
	)
	cf.flags.ignore_permissions = True
	mute = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # no desk alerts in an API response
	try:
		cf.insert()
		if flt(cf.precio_sugerido) <= 0:
			raise ErrorCanal("sin_perfil_costos")
		cf.submit()  # Borrador → Enviada
		cf.flags.valores_viaje = {
			"peso_kg": peso_kg or None,
			"precio_estimado": flt(cf.precio_sugerido, 2),
			"fuente_estimado": ruta.fuente,
		}
		cf.publicar()  # opens the Viaje for carrier bids; the quote stays Enviada
	finally:
		frappe.flags.mute_messages = mute
	viaje = frappe.get_doc("Viaje", cf.viaje)
	viaje.add_comment("Info", _("Solicitado por WhatsApp ({0}).").format(variantes_telefono(telefono)[0]))
	if cliente_nuevo and cliente_nuevo["opportunity"]:
		frappe.get_doc("Opportunity", cliente_nuevo["opportunity"]).add_comment(
			"Info", _("Viaje {0} solicitado por WhatsApp.").format(viaje.name)
		)
	return {
		"ok": True,
		"viaje": viaje.name,
		"cotizacion_flete": cf.name,
		"estado": cf.estado,
		"customer": cliente,
		"customer_created": bool(cliente_nuevo and cliente_nuevo["created"]),
		"precio_sugerido": flt(cf.precio_sugerido, 2),
		"es_estimado": True,
		"moneda": cf.moneda,
		"distancia_km": round(flt(ruta.distancia_km)),
		"fuente_ruta": ruta.fuente,
		"fecha_limite_cotizacion": fmt_fecha_hora(viaje.fecha_limite_cotizacion),
		"nota": _("Precio estimado. El precio final es la cotización de transportista que usted acepte."),
	}


@endpoint
def listar_cotizaciones(telefono, args):
	"""Customer: the open bids on one of their trips, cheapest first. Only precio_cliente (+ informative IVA), the
	carrier's commercial name and rating: never tarifa, the commission or carrier contact data (Rule 7, K4)."""
	from enfa_marketplace.portal import con_iva, tasa_iva_informativa

	viaje = _viaje_del_cliente(_cliente(telefono), args.get("viaje"))
	if viaje.status != "Abierto":
		raise ErrorCanal("viaje_no_adjudicable", status=viaje.status)
	filas = frappe.get_all(
		"Cotizacion Transportista",
		filters={"viaje": viaje.name, "status": "Enviada"},
		fields=["name", "transportista", "precio_cliente", "moneda", "status"],
		order_by="precio_cliente asc, creation asc",
	)
	if not filas:
		raise ErrorCanal("sin_cotizaciones")
	tasa = tasa_iva_informativa()
	limite = min(max(cint(args.get("limite")) or 3, 1), 10)
	return {
		"viaje": viaje.name,
		"total_cotizaciones": len(filas),
		"cotizaciones": [
			{
				"cotizacion": f.name,
				"transportista": frappe.db.get_value("Supplier", f.transportista, "supplier_name"),
				"calificacion": calificacion_transportista(f.transportista),
				"precio_cliente": flt(f.precio_cliente),
				"moneda": f.moneda,
				"status": f.status,  # always Enviada (filter above); lets the agent check eligibility
				**con_iva(f.precio_cliente, tasa),
			}
			for f in filas[:limite]
		],
	}


@endpoint
def aceptar_cotizacion(telefono, args):
	"""Customer: award the trip. Calls CotizacionTransportista.aceptar() (lock, model branch, documents), never a
	copy of it (K5); that also makes the trip's Cotizacion Flete Aceptada. The agent calls this only after the
	customer explicitly accepts an offer shown by listar_cotizaciones. Idempotent: accepting the already-accepted bid
	again returns the same result."""
	cliente = _cliente(telefono)
	_requerir(args, "cotizacion")
	if not frappe.db.exists("Cotizacion Transportista", args.cotizacion):
		raise ErrorCanal("cotizacion_no_encontrada")
	cot = frappe.get_doc("Cotizacion Transportista", args.cotizacion)
	viaje = _viaje_del_cliente(cliente, cot.viaje)
	if args.get("viaje") and args.viaje != viaje.name:
		raise ErrorCanal("cotizacion_no_encontrada")

	def resultado(aviso=None):
		return {
			"ok": True,
			"viaje": viaje.name,
			"cotizacion": cot.name,
			"transportista": frappe.db.get_value("Supplier", cot.transportista, "supplier_name"),
			"precio_cliente": flt(frappe.db.get_value("Viaje", viaje.name, "precio_cliente")),
			"moneda": cot.moneda,
			"aviso": aviso,
		}

	if cot.status == "Aceptada" and viaje.cotizacion_aceptada == cot.name:
		return resultado()
	if viaje.status != "Abierto":
		raise ErrorCanal("viaje_no_adjudicable", status=viaje.status)
	if cot.status != "Enviada":
		raise ErrorCanal("cotizacion_no_enviada", status=cot.status)
	cot.flags.ignore_permissions = True
	try:
		aviso = cot.aceptar()
	except frappe.ValidationError:
		# lost a race with another acceptance: report the state the trip and the bid are in now
		frappe.db.rollback(save_point="enfa_whatsapp")
		frappe.clear_last_message()
		estado = frappe.db.get_value("Viaje", viaje.name, "status")
		if estado != "Abierto":
			raise ErrorCanal("viaje_no_adjudicable", status=estado)
		raise ErrorCanal("cotizacion_no_enviada", status=frappe.db.get_value(cot.doctype, cot.name, "status"))
	frappe.get_doc("Viaje", viaje.name).add_comment(
		"Info", _("Cotización {0} aceptada por WhatsApp ({1}).").format(cot.name, variantes_telefono(telefono)[0])
	)
	return resultado(aviso)


def _normalizar_respuesta(texto):
	"""Lowercase, no accents, no punctuation, single spaces: "¡Sí, acepto!" → "si acepto"."""
	texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
	return " ".join(re.sub(r"[^a-z0-9 ]+", " ", texto).split())


def es_aceptacion(texto):
	"""True when the whole reply is one of ENFA Settings.palabras_aceptacion_cliente (instructions-26121805). The
	whole reply, so "no acepto" never accepts; an empty list accepts nothing."""
	palabras = frappe.db.get_single_value("ENFA Settings", "palabras_aceptacion_cliente") or ""
	validas = {
		_normalizar_respuesta(linea) for linea in palabras.splitlines() if linea.strip() and not linea.strip().startswith("#")
	}
	respuesta = _normalizar_respuesta(texto)
	return bool(respuesta) and respuesta in validas


@endpoint
def confirmar_aceptacion_cliente(telefono, args):
	"""Customer: explicit acceptance of an offer (instructions-26121805). Call it with the customer's own reply in
	`respuesta`; only a reply listed in ENFA Settings (Aceptada, Acepto, Sí acepto, Aceptar) accepts. `viaje` or
	`cotizacion_flete` names the quote; `cotizacion` (a bid from listar_cotizaciones) is optional, empty = the best
	offer. Cotizada → Aceptada and the trip is awarded (CotizacionTransportista.aceptar). Idempotent."""
	from enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete import cotizacion_flete as cf_mod

	cliente = _cliente(telefono)
	_requerir(args, "respuesta")
	if not es_aceptacion(args.respuesta):
		raise ErrorCanal("respuesta_no_es_aceptacion")
	nombre_viaje = args.get("viaje")
	if not nombre_viaje and args.get("cotizacion_flete"):
		nombre_viaje = frappe.db.get_value("Cotizacion Flete", args.cotizacion_flete, "viaje")
	if not nombre_viaje and not args.get("cotizacion_flete"):
		raise ErrorCanal("falta_campo", campo="viaje")
	viaje = _viaje_del_cliente(cliente, nombre_viaje)  # viaje_no_encontrado for another customer's trip
	cf = frappe.db.get_value("Cotizacion Flete", {"viaje": viaje.name, "docstatus": 1}, ["name", "estado"], as_dict=True)
	if not cf or (args.get("cotizacion_flete") and args.cotizacion_flete != cf.name):
		raise ErrorCanal("cotizacion_no_encontrada")
	bid = args.get("cotizacion") or None
	datos_bid = bid and frappe.db.get_value("Cotizacion Transportista", bid, ["viaje", "status"], as_dict=True)
	if bid and (not datos_bid or datos_bid.viaje != viaje.name):
		raise ErrorCanal("cotizacion_no_encontrada")
	if cf.estado == "Aceptada":
		if not viaje.cotizacion_aceptada or (bid and bid != viaje.cotizacion_aceptada):
			raise ErrorCanal("cotizacion_ya_aceptada", cotizacion=viaje.cotizacion_aceptada)
	elif cf.estado != "Cotizada":
		raise ErrorCanal("sin_cotizaciones" if cf.estado == "Enviada" else "cotizacion_no_aceptable", estado=cf.estado)
	elif bid and datos_bid.status != "Enviada":
		raise ErrorCanal("cotizacion_no_enviada", status=datos_bid.status)
	try:
		r = cf_mod.confirmar_aceptacion_cliente(cf.name, bid)
	except frappe.ValidationError:
		# lost a race with another acceptance: report the state the trip is in now
		frappe.db.rollback(save_point="enfa_whatsapp")
		frappe.clear_last_message()
		raise ErrorCanal("viaje_no_adjudicable", status=frappe.db.get_value("Viaje", viaje.name, "status"))
	if r.cotizacion != viaje.cotizacion_aceptada:  # newly accepted (not the idempotent repeat)
		frappe.get_doc("Viaje", viaje.name).add_comment(
			"Info",
			_("Oferta {0} aceptada por el cliente por WhatsApp ({1}): «{2}».").format(
				r.cotizacion, variantes_telefono(telefono)[0], str(args.respuesta)[:60]
			),
		)
	transportista = frappe.db.get_value("Cotizacion Transportista", r.cotizacion, "transportista")
	return {
		"ok": True,
		"cotizacion_flete": r.cotizacion_flete,
		"estado": r.estado,
		"viaje": r.viaje,
		"cotizacion": r.cotizacion,
		"transportista": frappe.db.get_value("Supplier", transportista, "supplier_name"),
		"precio_cliente": flt(frappe.db.get_value("Viaje", viaje.name, "precio_cliente")),
		"moneda": frappe.db.get_value("Cotizacion Transportista", r.cotizacion, "moneda"),
		"aviso": r.aviso,
	}


@endpoint
def estado_viaje(telefono, args):
	"""Customer (own or consolidated trip) or carrier (awarded or with a bid on it): status and dates."""
	viaje = args.get("viaje")
	doc = frappe.get_doc("Viaje", viaje) if viaje and frappe.db.exists("Viaje", viaje) else None
	cliente, transportista = cliente_de(telefono), transportista_de(telefono)
	puede_ver = bool(doc) and (
		(cliente and (doc.cliente == cliente or frappe.db.exists(
			"Sales Order", {"custom_viaje": doc.name, "customer": cliente, "docstatus": ["<", 2]}
		)))
		or (transportista and (doc.transportista == transportista or frappe.db.exists(
			"Cotizacion Transportista", {"viaje": doc.name, "transportista": transportista}
		)))
	)
	if not puede_ver:
		return {"puede_ver": False}
	return {
		"puede_ver": True,
		"viaje": doc.name,
		"status": doc.status,
		"origen": doc.origen,
		"destino": doc.destino,
		"fecha": fmt_fecha(doc.fecha),
		"fecha_limite_cotizacion": fmt_fecha_hora(doc.fecha_limite_cotizacion),
		"cotizaciones_cerradas": doc.status != "Abierto" or doc.cotizaciones_cerradas(),
		"fecha_entrega": fmt_fecha(doc.fecha_entrega),
		"fecha_cierre": fmt_fecha(doc.fecha_cierre),
	}


def _adjudicada(viaje):
	"""The trip's accepted bid (Cotizacion Transportista.status = Aceptada) as {name, transportista}, or None."""
	return frappe.db.get_value(
		"Cotizacion Transportista", {"viaje": viaje, "status": "Aceptada"}, ["name", "transportista"], as_dict=True
	)


MENSAJE_ESTADO_NEUTRAL = "Estamos revisando el estado de tu viaje. Te avisamos en cuanto haya novedades."


def mensaje_estado(estado, transportista):
	"""Customer text for an estado_operativo, from ENFA Settings.mensajes_estado_operativo ("Estado | mensaje" per
	line, {transportista} replaced; instructions-26121903). Empty or unconfigured state → a neutral message."""
	texto = frappe.db.get_single_value("ENFA Settings", "mensajes_estado_operativo") or ""
	for linea in texto.splitlines():
		clave, sep, mensaje = linea.partition("|")
		if sep and not clave.strip().startswith("#") and estado and clave.strip() == estado and mensaje.strip():
			return mensaje.strip().replace("{transportista}", transportista or "el transportista")
	return MENSAJE_ESTADO_NEUTRAL


def _estado_operativo(doc, cot, completo):
	"""Customer-authorized fields only: never tarifa, commission, financial states or other pricing."""
	ultimo = doc.bitacora_operativa[-1].fecha if doc.get("bitacora_operativa") else doc.modified
	transportista = frappe.db.get_value("Supplier", cot.transportista, "supplier_name")
	datos = {
		"viaje": doc.name,
		"estado_operativo": doc.estado_operativo,
		"fecha_actualizacion": get_datetime(ultimo).strftime("%Y-%m-%d %H:%M:%S"),
		"transportista": transportista,
		"mensaje_estado": mensaje_estado(doc.estado_operativo, transportista),
	}
	if completo:
		datos["cotizacion_flete"] = doc.cotizacion_flete or frappe.db.get_value(
			"Cotizacion Flete", {"viaje": doc.name, "docstatus": 1}, "name"
		)
		datos["cotizacion"] = cot.name
	return datos


DIAS_ENTREGADOS_DEFAULT = 30  # ENFA Settings.dias_viajes_entregados_en_estado when it was never set
MAX_VIAJES_ESTADO_DEFAULT = 10  # ENFA Settings.estado_operativo_max_viajes when never set or 0


def _ajuste_entero(campo, predeterminado):
	"""An ENFA Settings integer from its raw Singles row: no row or an empty value → `predeterminado`.
	Not frappe.db.get_single_value: it casts an unset Int to 0, and 0 has a meaning of its own for the days window."""
	valor = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
	return predeterminado if valor in (None, "") else cint(valor)


def _fecha_entregado(doc):
	"""When the trip was delivered: its bitácora's Entregado entry; else fecha_entrega (older status path, backfilled
	trips); else modified."""
	fechas = [fila.fecha for fila in doc.get("bitacora_operativa") or [] if fila.estado_nuevo == "Entregado" and fila.fecha]
	return get_datetime(max(fechas) if fechas else doc.fecha_entrega or doc.modified)


def _con_adjudicacion(nombres):
	"""[(Viaje, accepted bid)] for the trips that do have an accepted bid, in the given order."""
	pares = ((frappe.get_doc("Viaje", nombre), _adjudicada(nombre)) for nombre in nombres)
	return [(doc, cot) for doc, cot in pares if cot]


@endpoint
def estado_operativo_viaje(telefono, args):
	"""Customer: operational state of an awarded trip, without having to give the VIA-... (instructions-26121902).
	With `viaje`: that trip, if it is the customer's own and awarded. Without it (option C, instructions-26121908):
	the customer's awarded trips in progress (not Entregado, not Cancelado) first, then the ones delivered in the last
	ENFA Settings.dias_viajes_entregados_en_estado days (0 = none), most recent first, estado_operativo_max_viajes in
	all: one → that trip; several → a short list to ask which; none → sin_viaje_adjudicado."""
	cliente = _cliente(telefono)
	if args.get("viaje"):
		doc = _viaje_del_cliente(cliente, args.viaje)
		cot = _adjudicada(doc.name)
		if not cot:
			raise ErrorCanal("viaje_no_adjudicado", estado=doc.status)
		return _estado_operativo(doc, cot, completo=True)

	dias = _ajuste_entero("dias_viajes_entregados_en_estado", DIAS_ENTREGADOS_DEFAULT)
	maximo = _ajuste_entero("estado_operativo_max_viajes", 0)
	if maximo <= 0:
		maximo = MAX_VIAJES_ESTADO_DEFAULT
	adjudicados = {"cliente": cliente, "cotizacion_aceptada": ["is", "set"], "status": ["!=", "Cancelado"]}
	viajes = _con_adjudicacion(
		frappe.get_all(
			"Viaje",
			filters={**adjudicados, "estado_operativo": ["!=", "Entregado"]},
			pluck="name",
			order_by="fecha asc, creation asc",
			limit=maximo,
		)
	)
	if dias > 0 and len(viajes) < maximo:
		corte = add_days(now_datetime(), -dias)
		# modified is never earlier than the delivery itself: a cheap superset, refined with the exact date below
		entregados = _con_adjudicacion(
			frappe.get_all(
				"Viaje",
				filters={**adjudicados, "estado_operativo": "Entregado", "modified": [">=", add_days(corte, -1)]},
				pluck="name",
				order_by="modified desc",
			)
		)
		entregados = [(doc, cot) for doc, cot in entregados if _fecha_entregado(doc) >= corte]
		entregados.sort(key=lambda par: (_fecha_entregado(par[0]), par[0].modified), reverse=True)
		viajes += entregados[: maximo - len(viajes)]
	if not viajes:
		raise ErrorCanal("sin_viaje_adjudicado")
	if len(viajes) == 1:
		return _estado_operativo(*viajes[0], completo=True)
	return {"viajes": [_estado_operativo(doc, cot, completo=False) for doc, cot in viajes]}


def _estado_canonico(texto, estados):
	"""The canonical state a carrier's text names: case, accents and extra spaces do not matter ("en camino a
	recoleccion" → "En camino a recolección"); None when it is none of them."""
	buscado = _normalizar_respuesta(texto)
	return next((estado for estado in estados if _normalizar_respuesta(estado) == buscado), None) if buscado else None


def _siguiente(estados, actual):
	"""The state after `actual`, or None at the end of the lifecycle."""
	indice = estados.index(actual) + 1
	return estados[indice] if indice < len(estados) else None


@endpoint
def actualizar_estado_operativo_carrier(telefono, args):
	"""Carrier (WhatsApp): report the operational state of its awarded trip (Task 4, instructions-26122004). The phone
	identifies the carrier; `estado` is matched without regard to case or accents; the guards, the forward-only
	machine and the bitácora row are the portal's (api.transportista.avanzar_estado_operativo), the row's origen
	being "WhatsApp <phone>" since the user is the bot. Same state → ok without a new row. Response
	{ok, viaje, estado, siguiente}; never a price. transicion_invalida adds `siguientes`, the states still allowed."""
	from enfa_marketplace.api.transportista import ErrorEstado, avanzar_estado_operativo, viaje_del_transportista

	transportista = _transportista(telefono)
	_requerir(args, "viaje", "estado")
	try:
		doc = viaje_del_transportista(cstr(args.viaje).strip(), transportista)
		estados = doc.estados_operativos()
		estado = _estado_canonico(args.estado, estados)
		if not estado:
			raise ErrorCanal("estado_invalido", estado=args.estado, estados=estados)
		avanzar_estado_operativo(doc, estado, args.get("nota"), origen=f"WhatsApp {cstr(telefono).strip()}")
	except ErrorEstado as e:
		datos = dict(e.datos)
		codigo = datos.pop("error")
		if codigo == "transicion_invalida":
			datos["siguientes"] = [] if doc.status == "Cancelado" else estados[estados.index(datos["estado_actual"]) + 1 :]
		raise ErrorCanal(codigo, **datos) from None
	actual = doc.estado_operativo or estados[0]
	return {"ok": True, "viaje": doc.name, "estado": actual, "siguiente": _siguiente(estados, actual)}


# role disambiguation: a customer's number that also stands for a carrier (instructions-26122010)

ORIGEN_AVISO_CLIENTE = "Aviso cliente WhatsApp {telefono}"
PLANTILLA_AVISO_TRANSPORTISTA = "enfa_aviso_cliente_estado"  # name the enfa_whatsapp_sender hook receives
MENSAJE_AVISO_TRANSPORTISTA_DEFAULT = (
	"Aviso de cliente · {cliente} reporta sobre el viaje {viaje} ({origen} → {destino}). "
	"Estado actual: {estado_actual}.{reporte} "
	"Si el estado cambió, responde con el nuevo estado ({siguientes}); si no, ignora este mensaje."
)


def _texto_corto(valor, maximo=40):
	"""Free text from the channel, one line and bounded (display names and reported phrases go into messages)."""
	texto = " ".join(cstr(valor).split())
	return texto[:maximo] or None


def _nombre_viaje(referencia):
	"""A Viaje name, or a COT-/CPQ- reference resolved to its Viaje; anything else is returned as given."""
	ref = cstr(referencia).strip()
	if ref and not frappe.db.exists("Viaje", ref):
		if ref.upper().startswith("COT-"):
			return frappe.db.get_value("Cotizacion Transportista", ref, "viaje") or ref
		if ref.upper().startswith("CPQ-"):
			return frappe.db.get_value("Cotizacion Flete", ref, "viaje") or ref
	return ref


def _usuario_transportista(telefono):
	"""The carrier of an enabled Transportista Admin user (User.custom_transportista) whose mobile or phone is this
	number; None when the custom field is not installed or nobody matches."""
	if not frappe.db.has_column("User", "custom_transportista"):
		return None
	variantes = variantes_digitos(telefono)
	if not variantes:
		return None
	filas = frappe.db.sql(
		f"""
		select u.custom_transportista
		from `tabUser` u
		join `tabSupplier` s on s.name = u.custom_transportista and s.disabled = 0
		where u.enabled = 1
			and ({_sql_digitos('u.mobile_no')} in %(variantes)s or {_sql_digitos('u.phone')} in %(variantes)s)
		order by u.modified desc
		limit 1
		""",
		{"variantes": tuple(variantes)},
	)
	return filas[0][0] if filas else None


def transportista_vinculado(telefono):
	"""(carrier, vinculo) for a number that stands for a carrier: the carrier's own line (Contact Phone or
	custom_whatsapp) → "whatsapp"; an enabled Transportista Admin user with this mobile → "usuario"; the carrier
	whose commission customer (Supplier.custom_cliente_comision) is the caller's Customer → "cliente_comision".
	(None, None) when the number stands for no carrier. The data defines the link, not a list in the code."""
	transportista = transportista_de(telefono)
	if transportista:
		return transportista, "whatsapp"
	transportista = _usuario_transportista(telefono)
	if transportista:
		return transportista, "usuario"
	cliente = cliente_de(telefono)
	if cliente and frappe.db.has_column("Supplier", "custom_cliente_comision"):
		transportista = frappe.db.get_value("Supplier", {"custom_cliente_comision": cliente, "disabled": 0}, "name")
		if transportista:
			return transportista, "cliente_comision"
	return None, None


@endpoint
def rol_de_contacto(telefono, args):
	"""Which roles the caller's number stands for, so the workflow knows when a status phrase needs the second cycle
	(instructions-26122010): {cliente, carrier, transportista, vinculo}. Only the caller's own links, never another
	party's data; existing endpoints are unchanged."""
	transportista, vinculo = transportista_vinculado(telefono)
	return {
		"cliente": bool(cliente_de(telefono)),
		"carrier": bool(transportista),
		"transportista": transportista,
		"vinculo": vinculo,
	}


@endpoint
def rol_viaje_para_telefono(telefono, args):
	"""Read-only lookup for the router's second cycle (instructions-26122011): how the caller's number relates to
	one trip. Returns {viaje, es_viaje_del_cliente, asignado_al_transportista_vinculado, transportista,
	estado_operativo, siguientes}: the trip is the caller's own as a customer, and/or its awarded carrier is the
	carrier the number stands for (transportista_vinculado). `transportista` is the trip's awarded carrier (null
	until awarded), `estado_operativo` null until awarded, `siguientes` the forward states still allowed ([] when
	delivered or cancelled). A number that is neither a customer nor linked to a carrier, or related to the trip in
	neither way, gets no_autorizado and learns nothing. `viaje` may be a VIA-, COT- or CPQ- reference. Nothing is
	written or locked."""
	from enfa_marketplace.api.transportista import transportista_adjudicado

	_requerir(args, "viaje")
	cliente = cliente_de(telefono)
	vinculado, _vinculo = transportista_vinculado(telefono)
	if not cliente and not vinculado:
		raise ErrorCanal("no_autorizado")
	nombre = _nombre_viaje(args.viaje)
	if not nombre or not frappe.db.exists("Viaje", nombre):
		raise ErrorCanal("viaje_no_encontrado")
	doc = frappe.get_doc("Viaje", nombre)
	adjudicado = transportista_adjudicado(doc.name)
	es_del_cliente = bool(cliente) and doc.cliente == cliente
	asignado = bool(vinculado) and adjudicado == vinculado
	if not (es_del_cliente or asignado):
		raise ErrorCanal("no_autorizado")
	estados = doc.estados_operativos()
	actual = (doc.estado_operativo or estados[0]) if adjudicado else None
	siguientes = [] if not actual or doc.status == "Cancelado" else estados[estados.index(actual) + 1 :]
	return {
		"viaje": doc.name,
		"es_viaje_del_cliente": es_del_cliente,
		"asignado_al_transportista_vinculado": asignado,
		"transportista": adjudicado,
		"estado_operativo": actual,
		"siguientes": siguientes,
	}


def _nombre_para_saludo(args, cliente):
	"""The WhatsApp display name the workflow passes (`nombre_cliente` / `display_name`, or the WhatsApp context's
	contact name), else the Customer's name. Messages greet by the display name; logs keep the Customer (E7)."""
	contexto = _dict(args.get("context"))
	contacto = _dict(contexto.get("contact"))
	perfil = _dict(contacto.get("profile"))
	nombre = _texto_corto(
		args.get("nombre_cliente")
		or args.get("display_name")
		or contacto.get("name")
		or perfil.get("name")
		or contexto.get("profile_name")
	)
	if nombre:
		return nombre
	return frappe.db.get_value("Customer", cliente, "customer_name") if cliente else None


def mensaje_aviso_transportista(doc, nombre_cliente, estado_actual, estado_reportado, siguientes):
	"""Carrier text from ENFA Settings.mensaje_aviso_cliente_transportista, placeholders {cliente} {viaje} {origen}
	{destino} {estado_actual} {estado_reportado} {reporte} {siguientes}; the default text when the setting is empty.
	Unknown placeholders are left as written."""
	plantilla = (
		frappe.db.get_single_value("ENFA Settings", "mensaje_aviso_cliente_transportista") or ""
	).strip() or MENSAJE_AVISO_TRANSPORTISTA_DEFAULT
	valores = {
		"cliente": nombre_cliente or _("Un cliente"),
		"viaje": doc.name,
		"origen": doc.origen or "",
		"destino": doc.destino or "",
		"estado_actual": estado_actual,
		"estado_reportado": estado_reportado or "",
		"reporte": _(" El cliente indica: «{0}».").format(estado_reportado) if estado_reportado else "",
		"siguientes": ", ".join(siguientes) if siguientes else _("sin estados siguientes"),
	}
	return re.sub(r"\{(\w+)\}", lambda m: cstr(valores.get(m.group(1), m.group(0))), plantilla)


def enviar_aviso_transportista(doc, destinatario, texto, parametros):
	"""Deliver a carrier notice: the registered enfa_whatsapp_sender hook first (the fan-out's call shape, with the
	text among the variables), else Kapso's Cloud API from ENFA Settings (the configured template, else free text).
	Returns (notificado, canal, motivo); raises what the sender raises."""
	from enfa_marketplace import kapso

	senders = frappe.get_hooks("enfa_whatsapp_sender")
	if senders:
		frappe.get_attr(senders[-1])(
			viaje=doc,
			destinatario=destinatario,
			plantilla=PLANTILLA_AVISO_TRANSPORTISTA,
			parametros=parametros,
			variables={"viaje": doc.name, "transportista": destinatario.name, "texto": texto},
		)
		return True, "hook", None
	cfg = kapso.ajustes()
	if not kapso.configurado(cfg):
		frappe.logger("enfa_whatsapp").info(f"aviso {doc.name} → {destinatario.name}: sin canal de salida (hook ni Kapso)")
		return False, None, "sin_canal_salida"
	if cfg.plantilla:
		kapso.enviar_plantilla(destinatario.custom_whatsapp, cfg.plantilla, parametros, cfg=cfg)
	else:
		kapso.enviar_texto(destinatario.custom_whatsapp, texto, cfg=cfg)
	return True, "kapso", None


def _registrar_aviso(doc, telefono, cliente, nombre, reportado, nota, notificado, transportista):
	"""Traceability on the Viaje: a bitácora row that changes no state (origen "Aviso cliente WhatsApp <phone>",
	correccion 0) and a Comment with the same text. The Customer's name goes to the log, the display name only when
	there is no Customer."""
	cliente_nombre = frappe.db.get_value("Customer", cliente, "customer_name") if cliente else None
	partes = [_("Aviso del cliente {0} por WhatsApp").format(cliente_nombre or nombre or _("desconocido"))]
	if reportado:
		partes.append(_("estado reportado: {0}").format(reportado))
	if cstr(nota).strip():
		partes.append(_("nota: {0}").format(_texto_corto(nota, 200)))
	partes.append(
		_("transportista {0} notificado").format(transportista)
		if notificado
		else _("transportista {0} no notificado").format(transportista)
	)
	resumen = "; ".join(partes)
	estado = doc.estado_operativo or doc.estados_operativos()[0]
	doc.append(
		"bitacora_operativa",
		{
			"fecha": now_datetime(),
			"estado_anterior": estado,
			"estado_nuevo": estado,
			"usuario": frappe.session.user,
			"nota": resumen,
			"origen": ORIGEN_AVISO_CLIENTE.format(telefono=cstr(telefono).strip()),
			"correccion": 0,
		},
	)
	doc.flags.ignore_permissions = True
	doc.save()
	doc.add_comment("Comment", resumen)
	return resumen


@endpoint
def notificar_cambio_estado_transportista(telefono, args):
	"""Second cycle of a double-role number (instructions-26122010): a customer whose number also stands for a
	carrier wrote a status phrase about one of that carrier's trips and answered "No" to reporting it itself. The
	carrier gets a WhatsApp notice (hook, else Kapso) with the customer's display name, the trip, its current state,
	the reported state and how to reply; the Viaje keeps a Comment and a bitácora row with no state change. The
	caller is the body-root `phone` (phone_cliente in the brief); `viaje` may be a VIA-, COT- or CPQ- reference.
	Returns {ok, viaje, transportista, notificado, estado_actual, canal, motivo}. Errors: falta_campo,
	no_autorizado (the number stands for no carrier, or the trip is not that carrier's awarded trip),
	viaje_no_encontrado, transportista_sin_whatsapp."""
	from enfa_marketplace.api.transportista import ErrorEstado, viaje_del_transportista

	_requerir(args, "viaje")
	transportista, _vinculo = transportista_vinculado(telefono)
	if not transportista:
		raise ErrorCanal("no_autorizado")
	try:
		doc = viaje_del_transportista(_nombre_viaje(args.viaje), transportista)
	except ErrorEstado as e:
		raise ErrorCanal(e.datos["error"]) from None
	destinatario = frappe.db.get_value(
		"Supplier", transportista, ["name", "supplier_name", "custom_whatsapp"], as_dict=True
	)
	if not destinatario.custom_whatsapp:
		raise ErrorCanal("transportista_sin_whatsapp", transportista=transportista)
	estados = doc.estados_operativos()
	estado_actual = doc.estado_operativo or estados[0]
	siguientes = [] if doc.status == "Cancelado" else estados[estados.index(estado_actual) + 1 :]
	reportado = _estado_canonico(args.get("estado_reportado"), estados) or _texto_corto(args.get("estado_reportado"), 80)
	cliente = cliente_de(telefono)
	nombre = _nombre_para_saludo(args, cliente)
	texto = mensaje_aviso_transportista(doc, nombre, estado_actual, reportado, siguientes)
	parametros = [nombre or _("Un cliente"), doc.name, estado_actual, reportado or "-"]
	try:
		notificado, canal, motivo = enviar_aviso_transportista(doc, destinatario, texto, parametros)
	except Exception:
		frappe.log_error(title=f"ENFA aviso {doc.name} → {transportista}", message=frappe.get_traceback())
		notificado, canal, motivo = False, None, "error_envio"
	_registrar_aviso(doc, telefono, cliente, nombre, reportado, args.get("nota"), notificado, transportista)
	return {
		"ok": True,
		"viaje": doc.name,
		"transportista": transportista,
		"notificado": notificado,
		"estado_actual": estado_actual,
		"canal": canal,
		"motivo": motivo,
	}


@endpoint
def registrar_cotizacion(telefono, args):
	"""Carrier: record (or update) its bid on an open trip. tarifa is stored NET: with tarifa_incluye_iva it is
	divided by (1 + porcentaje_iva_informativo / 100). The vehicle must be the carrier's own (11.2)."""
	from enfa_marketplace.portal import tasa_iva_informativa

	transportista = _transportista(telefono)
	_requerir(args, "viaje", "tarifa", "vehiculo")
	if not frappe.db.exists("Viaje", args.viaje):
		raise ErrorCanal("viaje_no_encontrado")
	viaje = frappe.get_doc("Viaje", args.viaje)
	if viaje.status != "Abierto":
		raise ErrorCanal("viaje_no_abierto", status=viaje.status)
	if viaje.cotizaciones_cerradas():
		raise ErrorCanal("cotizaciones_cerradas", fecha_limite=fmt_fecha_hora(viaje.fecha_limite_cotizacion))
	tarifa = flt(args.tarifa)
	if tarifa <= 0:
		raise ErrorCanal("tarifa_invalida")
	if frappe.db.get_value("Vehicle", args.vehiculo, "custom_transportista") != transportista:
		raise ErrorCanal("vehiculo_ajeno")
	if sbool(args.get("tarifa_incluye_iva")):
		tarifa = tarifa / (1 + tasa_iva_informativa() / 100)
	tarifa = flt(tarifa, 2)

	existente = frappe.db.get_value(
		"Cotizacion Transportista", {"viaje": viaje.name, "transportista": transportista, "status": "Enviada"}
	)
	cot = frappe.get_doc("Cotizacion Transportista", existente) if existente else frappe.new_doc("Cotizacion Transportista")
	cot.update({"viaje": viaje.name, "transportista": transportista, "vehiculo": args.vehiculo, "tarifa": tarifa})
	if args.get("observaciones"):
		cot.observaciones = args.observaciones
	cot.flags.ignore_permissions = True
	cot.save()
	datos = {
		"ok": True,
		"cotizacion": cot.name,
		"viaje": viaje.name,
		"actualizada": bool(existente),
		"tarifa": cot.tarifa,
		"tarifa_texto": fmt_monto(cot.tarifa),
		"moneda": cot.moneda,
		"vehiculo": cot.vehiculo,
		"modelo": viaje.tier,
	}
	if viaje.tier == comisiones.TIER_MARKETPLACE and comisiones.mostrar_comision_transportista():
		# the carrier's own fee on its own bid (as on the portal, when shown to carriers); none on Reseller trips (K6)
		datos["comision_estimada"] = flt(cot.comision_estimada)
	return datos


@endpoint
def datos_carga(telefono, args):
	"""Awarded carrier only (W3): pickup data, pre-formatted server-side so no model rewrites it. Exact addresses,
	times and contacts belong to Carta Porte, which this app does not hold yet (11.3): existe = false."""
	transportista = _transportista(telefono)
	viaje = frappe.get_doc("Viaje", args.viaje) if args.get("viaje") and frappe.db.exists("Viaje", args.viaje) else None
	if (
		not viaje
		or viaje.transportista != transportista
		or viaje.status not in ESTADOS_CARGA
		or (args.get("cotizacion") and args.cotizacion != viaje.cotizacion_aceptada)
	):
		raise ErrorCanal("no_autorizado")
	vehiculo = viaje.vehiculo or ""
	if vehiculo:
		marca = frappe.db.get_value("Vehicle", vehiculo, ["make", "model"], as_dict=True) or {}
		vehiculo = " ".join(filter(None, [vehiculo, "·", marca.get("make"), marca.get("model")]))
	mensaje = "\n".join(
		[
			f"📍 {viaje.origen} → {viaje.destino}",
			_("📅 Carga: {0}").format(fmt_fecha(viaje.fecha)),
			_("🚛 Unidad: {0}").format(" · ".join(filter(None, [viaje.tipo_de_unidad, vehiculo])) or "-"),
			f"📦 {fmt_carga(viaje)}",
			"",
			_("Todavía estamos preparando la dirección, el horario y el contacto de carga de {0}. Te los mandamos antes de la fecha de carga.").format(viaje.name),
		]
	)
	return {"existe": False, "viaje": viaje.name, "mensaje": mensaje}


@endpoint
def mis_vehiculos(telefono, args):
	"""Carrier: its own vehicles (Vehicle.custom_transportista) as {value, label}; needed before every bid."""
	transportista = _transportista(telefono)
	filas = frappe.get_all(
		"Vehicle", filters={"custom_transportista": transportista}, fields=["name", "make", "model"], order_by="name"
	)
	if not filas:
		raise ErrorCanal("sin_vehiculos")
	return {
		"vehiculos": [
			{"value": f.name, "label": " ".join(filter(None, [f.name, "·", f.make, f.model]))} for f in filas
		]
	}


def viajes_abiertos_para(transportista, tipo_de_unidad=None, limite=10):
	"""Open trips still taking bids (same rule as the portal's Viajes Abiertos: status Abierto, deadline not passed),
	soonest deadline first (trips without a deadline last), pre-formatted like the new-load template."""
	from enfa_marketplace.portal import cotizaciones_cerradas

	filters = {"status": "Abierto"}
	if tipo_de_unidad:
		filters["tipo_de_unidad"] = tipo_de_unidad
	filas = [
		v
		for v in frappe.get_all(
			"Viaje",
			filters=filters,
			fields=["name", "origen", "destino", "tipo_de_unidad", "fecha", "fecha_limite_cotizacion", "status",
			        "distancia_km", "carga", "peso_kg"],
			order_by="fecha asc",
		)
		if not cotizaciones_cerradas(v.fecha_limite_cotizacion)
	]
	filas.sort(key=lambda v: (v.fecha_limite_cotizacion is None, str(v.fecha_limite_cotizacion or v.fecha or "")))
	filas = filas[: max(1, min(cint(limite) or 10, 50))]
	cotizados = set(
		frappe.get_all(
			"Cotizacion Transportista",
			filters={"transportista": transportista, "status": "Enviada", "viaje": ["in", [v.name for v in filas] or [""]]},
			pluck="viaje",
		)
	)
	return [
		{
			"name": v.name,
			"origen": v.origen or "",
			"destino": v.destino or "",
			"tipo_de_unidad": v.tipo_de_unidad or "",
			"fecha": fmt_fecha(v.fecha),
			"fecha_limite_cotizacion": fmt_fecha_hora(v.fecha_limite_cotizacion),
			"status": v.status,
			"distancia_km": f"{round(flt(v.distancia_km)):,}" if flt(v.distancia_km) else "",
			"carga": fmt_carga(v),
			"ya_cotizado": v.name in cotizados,
		}
		for v in filas
	]


@endpoint
def viajes_abiertos_transportista(telefono, args):
	"""Carrier: open trips it can still bid on (optional tipo_de_unidad, limite 1-50, default 10). None → []."""
	transportista = _transportista(telefono)
	return {"viajes": viajes_abiertos_para(transportista, args.get("tipo_de_unidad"), args.get("limite") or 10)}


@endpoint
def registrar_lead_folio(telefono, args):
	"""Lead for the caller of a public quote folio: attach to the Lead with the same phone, else create one. The
	carrier slug and the origin come from the folio's quote, never from the caller."""
	from enfa_marketplace.api.public import FOLIO

	_requerir(args, "folio")
	folio = str(args.folio).strip().upper()
	cf = (
		frappe.db.get_value(
			"Cotizacion Flete",
			{"custom_folio_publico": folio, "docstatus": ["<", 2]},
			["name", "custom_transportista_slug", "custom_origen_publico"],
			as_dict=True,
		)
		if FOLIO.match(folio)
		else None
	)
	if not cf:
		raise ErrorCanal("folio_no_encontrado", folio=folio)
	variantes = variantes_telefono(telefono)
	if not variantes:
		raise ErrorCanal("falta_campo", campo="phone")
	valores = {
		"custom_folio_cotizacion": folio,
		"custom_origen_widget": cf.custom_origen_publico or "WhatsApp",
		"custom_transportista_slug": cf.custom_transportista_slug,
	}
	nombre = (args.get("nombre") or "").strip()[:100]
	lead = frappe.db.get_value("Lead", {"mobile_no": ["in", variantes]}, ["name", "lead_name"], as_dict=True) or frappe.db.get_value(
		"Lead", {"whatsapp_no": ["in", variantes]}, ["name", "lead_name"], as_dict=True
	)
	if lead:
		if nombre and (lead.lead_name or "").startswith(_("Prospecto")):
			valores.update(first_name=nombre, lead_name=nombre)  # replace the placeholder name from the public form
		frappe.db.set_value("Lead", lead.name, valores)
		return {"ok": True, "lead": lead.name, "created": False, "cotizacion": cf.name, "folio": folio}
	doc = frappe.get_doc(
		{
			"doctype": "Lead",
			"first_name": nombre or _("Prospecto {0}").format(folio),
			"mobile_no": variantes[0],
			"whatsapp_no": variantes[0],
			**valores,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return {"ok": True, "lead": doc.name, "created": True, "cotizacion": cf.name, "folio": folio}


ORIGENES_LEAD = ("Widget", "WhatsApp", "Portal")  # Lead.custom_origen_widget options
NOMBRE_PERSONA = re.compile(r"[^\W\d_]+(?:[ '.-]+[^\W\d_]+)*")  # letters (accents included), spaces, ' . -
NOMBRE_AUTO_WHATSAPP = re.compile(r"WhatsApp \d{4}")


def nombre_persona(valor):
	nombre = " ".join(str(valor or "").split())
	return nombre if 2 <= len(nombre) <= 120 and NOMBRE_PERSONA.fullmatch(nombre) else None


def nombre_automatico(nombre):
	"""Names this side makes up: "WhatsApp 4810" (registrar_lead_whatsapp), "Prospecto KOR-..." (public form)."""
	nombre = (nombre or "").strip()
	return not nombre or bool(NOMBRE_AUTO_WHATSAPP.fullmatch(nombre)) or nombre.startswith(_("Prospecto"))


def _empresa_por_defecto():
	return frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_single_value(
		"Configuracion Plataforma", "company_plataforma"
	)


def _contacto_del_lead(lead, telefono, nombre_anterior=None):
	"""Contact linked to the Lead with the caller's phone, so identity also resolves through Contact Phone.
	Returns (contact, changed). Adds the phone to an existing linked Contact; renames a made-up first name."""
	digitos = set(variantes_digitos(telefono))
	contactos = frappe.get_all(
		"Dynamic Link",
		filters={"parenttype": "Contact", "link_doctype": "Lead", "link_name": lead.name},
		pluck="parent",
		order_by="creation asc",
	)
	for nombre in contactos:
		c = frappe.get_doc("Contact", nombre)
		if any(re.sub(r"\D", "", p.phone or "") in digitos for p in c.phone_nos):
			cambio = bool(nombre_anterior) and c.first_name == nombre_anterior and lead.lead_name != nombre_anterior
			if cambio:
				c.update({"first_name": lead.first_name or lead.lead_name, "last_name": None})
				c.flags.ignore_permissions = True
				c.save()
			return c.name, cambio
	if contactos:
		c = frappe.get_doc("Contact", contactos[0])
		c.append("phone_nos", {"phone": telefono, "is_primary_mobile_no": 0 if c.mobile_no else 1})
		c.flags.ignore_permissions = True
		c.save()
		return c.name, True
	c = frappe.get_doc(
		{
			"doctype": "Contact",
			"first_name": lead.first_name or lead.lead_name,
			"phone_nos": [{"phone": telefono, "is_primary_mobile_no": 1}],
			"links": [{"link_doctype": "Lead", "link_name": lead.name}],
		}
	)
	c.insert(ignore_permissions=True)
	return c.name, True


@endpoint
def registrar_lead_whatsapp(telefono, args):
	"""Lead for an unknown WhatsApp number (instructions-26121709). Idempotent: the caller's existing Lead (lead_de)
	only gets its empty fields filled and a made-up name replaced. Optional nombre, folio, transportista_slug,
	origen (default WhatsApp), mensaje (first message, kept as a comment on a new Lead). An unknown folio or slug is
	ignored (folio_error), never an error. A referral code (`codigo_referido`, or "Ref: REF-<telefono>" inside
	`mensaje`) credits the referrer's promotion days when this number is new (instructions-26122201, referidos.py);
	the response always carries the referral keys, with `motivo` when nothing was credited."""
	variantes = variantes_telefono(telefono)
	if not variantes:
		raise ErrorCanal("falta_campo", campo="phone")
	try:
		return _registrar_lead_whatsapp(variantes[0], args)
	except ErrorCanal:
		raise
	except Exception:
		frappe.db.rollback(save_point="enfa_whatsapp")
		frappe.clear_last_message()
		frappe.log_error(title="registrar_lead_whatsapp")
		return {"error": "no_procesado"}


def _registrar_lead_whatsapp(telefono, args):
	from enfa_marketplace.api.public import FOLIO, supplier_por_slug

	folio = str(args.get("folio") or "").strip().upper() or None
	cf = (
		frappe.db.get_value(
			"Cotizacion Flete",
			{"custom_folio_publico": folio, "docstatus": ["<", 2]},
			["name", "custom_transportista_slug"],
			as_dict=True,
		)
		if folio and FOLIO.match(folio)
		else None
	)
	folio_error = "folio_no_encontrado" if folio and not cf else None
	folio = folio if cf else None
	slug = str(args.get("transportista_slug") or "").strip().lower()
	slug = (slug if supplier_por_slug(slug) else None) or (cf.custom_transportista_slug if cf else None)
	origen = args.get("origen") if args.get("origen") in ORIGENES_LEAD else "WhatsApp"
	nombre = nombre_persona(args.get("nombre"))
	# instructions-26122201: a referral code (clean `codigo_referido`, else "Ref: REF-…" inside the first message)
	# credits the referrer only when this number is new to the system, so that is checked before anything is written
	codigo_crudo = args.get("codigo_referido")
	codigo = referidos.normalizar_codigo(codigo_crudo) or referidos.extraer_codigo(args.get("mensaje"))
	con_codigo = bool(codigo or cstr(codigo_crudo).strip())
	era_nuevo = con_codigo and not referidos.numero_registrado(telefono)

	nombre_lead = lead_de(telefono)
	if not nombre_lead and folio:
		# the public form's Lead for this folio, when it has no phone yet (never someone else's number)
		nombre_lead = frappe.db.get_value(
			"Lead",
			{"custom_folio_cotizacion": folio, "mobile_no": ["is", "not set"], "phone": ["is", "not set"],
			 "whatsapp_no": ["is", "not set"]},
			"name",
		)
	created = not nombre_lead
	nombre_anterior = None
	cambios = {}
	if created:
		lead = frappe.get_doc(
			{
				"doctype": "Lead",
				"first_name": nombre or f"WhatsApp {telefono[-4:]}",
				"mobile_no": telefono,
				"phone": telefono,
				"whatsapp_no": telefono,
				"status": "Open",
				"company": _empresa_por_defecto(),
				"utm_source": "WhatsApp" if frappe.db.exists("UTM Source", "WhatsApp") else None,
				"custom_origen_widget": origen,
				"custom_folio_cotizacion": folio,
				"custom_transportista_slug": slug,
			}
		)
		lead.insert(ignore_permissions=True)
		mensaje = str(args.get("mensaje") or "").strip()
		if mensaje:
			lead.add_comment("Comment", frappe.utils.escape_html(_("Primer mensaje por WhatsApp: {0}").format(mensaje[:1000])))
	else:
		lead = frappe.get_doc("Lead", nombre_lead)
		if nombre and nombre != lead.lead_name and nombre_automatico(lead.lead_name):
			nombre_anterior = lead.first_name or lead.lead_name
			cambios.update(first_name=nombre, middle_name=None, last_name=None, lead_name=nombre)
		for campo, valor in (
			("mobile_no", telefono),
			("whatsapp_no", telefono),
			("custom_origen_widget", origen),
			("custom_folio_cotizacion", folio),
			("custom_transportista_slug", slug),
		):
			if valor and not lead.get(campo):
				cambios[campo] = valor
		if cambios:
			lead.update(cambios)
			lead.flags.ignore_permissions = True
			lead.save()
	contacto, contacto_cambio = _contacto_del_lead(lead, telefono, nombre_anterior)
	respuesta = {
		"ok": True,
		"lead": lead.name,
		"created": created,
		"updated": not created and bool(cambios or contacto_cambio),
		"contact": contacto,
		"lead_name": lead.lead_name,
		"folio": folio,
		"folio_error": folio_error,
		"cotizacion": cf.name if cf else None,
		"origen_widget": lead.custom_origen_widget,
		"transportista_slug": lead.custom_transportista_slug,
	}
	if con_codigo:
		respuesta.update(
			referidos.procesar_referido(codigo, telefono, era_nuevo, lead=lead.name, contacto=contacto, codigo_crudo=codigo_crudo)
		)
	else:
		respuesta.update(referidos.respuesta_sin_codigo())
	return respuesta


CAMPOS_LEAD_PUBLICOS = ("lead_name", "email_id", "custom_folio_cotizacion", "custom_origen_widget",
                        "custom_transportista_slug")


@endpoint
def actualizar_lead_whatsapp(telefono, args):
	"""The caller's own Lead, data they give in the chat ("Quiero darte mis datos", instructions-26121710): `nombre`
	replaces any name, `email` (or `email_id`) sets the email. Unlike registrar_lead_whatsapp this overwrites.
	No Lead yet: one is created first (as registrar_lead_whatsapp). The linked Contact follows."""
	variantes = variantes_telefono(telefono)
	if not variantes:
		raise ErrorCanal("falta_campo", campo="phone")
	nombre_dado = str(args.get("nombre") or "").strip()
	email = str(args.get("email") or args.get("email_id") or "").strip().lower()
	if not nombre_dado and not email:
		raise ErrorCanal("falta_campo", campo="nombre")
	nombre = nombre_persona(nombre_dado) if nombre_dado else None
	if nombre_dado and not nombre:
		raise ErrorCanal("nombre_invalido")
	if email and not frappe.utils.validate_email_address(email):
		raise ErrorCanal("email_invalido")
	try:
		return _actualizar_lead_whatsapp(variantes[0], nombre, email)
	except ErrorCanal:
		raise
	except Exception:
		frappe.db.rollback(save_point="enfa_whatsapp")
		frappe.clear_last_message()
		frappe.log_error(title="actualizar_lead_whatsapp")
		return {"error": "no_procesado"}


def _actualizar_lead_whatsapp(telefono, nombre, email):
	nombre_lead = lead_de(telefono)
	created = not nombre_lead
	if created:
		nombre_lead = _registrar_lead_whatsapp(telefono, frappe._dict(nombre=nombre))["lead"]
	lead = frappe.get_doc("Lead", nombre_lead)
	if email and email != (lead.email_id or "").lower() and not frappe.db.get_single_value(
		"CRM Settings", "allow_lead_duplication_based_on_emails"
	):
		if frappe.db.exists("Lead", {"email_id": email, "name": ["!=", lead.name]}):
			raise ErrorCanal("email_en_uso")
	nombre_anterior = lead.first_name or lead.lead_name
	cambios = {}
	if nombre and nombre != lead.lead_name:
		cambios.update(first_name=nombre, middle_name=None, last_name=None, lead_name=nombre)
	if email and email != (lead.email_id or "").lower():
		cambios["email_id"] = email
	if cambios:
		lead.update(cambios)
		lead.flags.ignore_permissions = True
		lead.save()
	contacto, contacto_cambio = _contacto_del_lead(lead, telefono, nombre_anterior if "lead_name" in cambios else None)
	if email:
		c = frappe.get_doc("Contact", contacto)
		if email not in [(e.email_id or "").lower() for e in c.email_ids]:
			for e in c.email_ids:
				e.is_primary = 0
			c.append("email_ids", {"email_id": email, "is_primary": 1})
			c.flags.ignore_permissions = True
			c.save()
			contacto_cambio = True
	return {
		"ok": True,
		"lead": lead.name,
		"created": created,
		"updated": not created and bool(cambios or contacto_cambio),
		"contact": contacto,
		"lead_name": lead.lead_name,
		"email_id": lead.email_id or None,
	}


@endpoint
def get_lead_por_telefono(telefono, args):
	"""The caller's own Lead (lead_de) with its public fields; no Lead → {"lead": null}. Never another number's."""
	nombre = lead_de(telefono)
	if not nombre:
		return {"lead": None}
	datos = frappe.db.get_value("Lead", nombre, ("name",) + CAMPOS_LEAD_PUBLICOS, as_dict=True)
	return {"lead": {"name": datos.pop("name"), **{k: datos.get(k) or None for k in CAMPOS_LEAD_PUBLICOS}}}


# Lead → Opportunity → Customer (instructions-26121711, ENFA CRM flow D1/D2). The customer's quote stays Cotizacion
# Flete + Viaje and carriers keep bidding with Cotizacion Transportista; Buying > Request for Quotation is not used.


@endpoint
def solicitar_alta_manual(telefono, args):
	"""Bridge while onboarding is manual (instructions-26122212/13): files, or updates, the caller's Solicitud Alta
	Manual, alerts operations (desk always; WhatsApp to the admin number when enabled) and returns the text the bot
	gives the person (`mensaje_usuario`). `motivo` is required (rol_ambiguo | transportista_sin_contrato |
	canal_no_habilitado | error_endpoint | datos_incompletos | otro; anything else becomes otro); optional
	`rol_declarado` (cliente | transportista), `nombre_perfil` (else the WhatsApp context name), `mensaje`,
	`codigo_referido` and `crear_lead` (default 1: a number that is not a customer or carrier yet gets its Lead +
	Contact, crediting a referral exactly as registrar_lead_whatsapp does). One open request per phone: a second
	message updates it (intentos, mensaje) and sends no second alert; the hourly job re-alerts."""
	_requerir(args, "motivo")
	variantes = variantes_telefono(telefono)
	if not variantes:
		raise ErrorCanal("falta_campo", campo="phone")
	numero = variantes[0]
	motivo = alta_manual.motivo_canonico(args.motivo)
	rol = alta_manual.rol_canonico(args.get("rol_declarado"))
	nombre = _texto_corto(args.get("nombre_perfil") or _nombre_para_saludo(args, None), 100)
	mensaje = _texto_corto(args.get("mensaje"), 1000)
	cliente, transportista = cliente_de(numero), transportista_de(numero)
	lead = contacto = referido = None
	respuesta_referido = {}
	if sbool(args.get("crear_lead", 1)) and not (cliente or transportista):
		r = _registrar_lead_whatsapp(
			numero, frappe._dict(nombre=nombre, mensaje=mensaje, codigo_referido=args.get("codigo_referido"))
		)
		lead, contacto, referido = r["lead"], r["contact"], r.get("referido_promocion")
		respuesta_referido = {k: r[k] for k in referidos.respuesta_sin_codigo()}
	else:
		lead = lead_de(numero)
	codigo = referidos.normalizar_codigo(args.get("codigo_referido")) or respuesta_referido.get("codigo_referido")
	doc, created = alta_manual.registrar(
		numero, motivo, rol, nombre, mensaje, codigo=codigo, lead=lead, contacto=contacto, referido=referido,
		cliente=cliente, transportista=transportista,
	)
	aviso = alta_manual.avisar(doc) if created else {"panel": False, "whatsapp": None, "motivo": "solicitud_existente"}
	return {
		"ok": True,
		"solicitud": doc.name,
		"created": created,
		"estado": doc.estado,
		"intentos": doc.intentos,
		"lead": lead,
		"contact": contacto,
		"cliente": cliente,
		"transportista": transportista,
		"aviso_admin": aviso,
		"mensaje_usuario": alta_manual.texto_usuario(),
		**respuesta_referido,
	}


@endpoint
def canal_whatsapp(telefono, args):
	"""Read-only (instructions-26122215/16): the WhatsApp channel the workflow should use, so no number is hardcoded in
	Kapso. `canal` is optional: an ENFA Settings pointer (canal_publico | canal_envios | canal_cotizador |
	canal_sandbox) or a Canal WhatsApp identifier; default canal_publico. Returns {canal, descripcion, numero (+E.164),
	digitos, phone_number_id, waba_id, entorno, activo, aprobado, fecha_aprobacion, bloqueado, motivo_bloqueo,
	enlace_base}; `enlace_base` is null while the channel is blocked (inactive, no number, or productive and not
	approved). Changing ENFA Settings never moves Kapso's trigger. No caller phone is needed."""
	pedido = cstr(args.get("canal")).strip().lower()
	doc = canales.resolver(pedido)
	if not doc:
		if not pedido or pedido in canales.PUNTEROS:
			raise ErrorCanal("canal_no_configurado", canal=pedido or canales.PUNTERO_DEFAULT)
		raise ErrorCanal("canal_no_encontrado", canal=pedido)
	return canales.datos_publicos(doc)


def _objetivo_bloqueo(telefono, args):
	"""The number an anti-abuse endpoint acts on: `numero` when given, else the caller; E.164 or falta_campo."""
	numero = bloqueados.normalizar(args.get("numero") or telefono)
	if not numero:
		raise ErrorCanal("falta_campo", campo="numero")
	return numero


@endpoint
def esta_bloqueado(telefono, args):
	"""Read-only (instructions-26122218): is this number blocked? The router asks before processing any inbound;
	when `bloqueado` is true it creates nothing, answers nothing and notifies nobody. `numero` optional (default:
	the caller). Returns {bloqueado, numero, motivo, fecha_bloqueo, bloqueado_meta}."""
	return bloqueados.datos(bloqueados.esta_bloqueado(_objetivo_bloqueo(telefono, args)))


@endpoint
def registrar_intento_whatsapp(telefono, args):
	"""The inbound that opened a new run, once per run (instructions-26122218, policy of 26122302): already blocked →
	{bloqueado: true, accion: "ignorar", numero, motivo, bloqueado_meta, umbral}; a number the system already knows
	(Customer, Supplier, Lead, Contact) while ENFA Settings.intentos_solo_numeros_desconocidos is on → {bloqueado:
	false, accion: "omitir", motivo: "numero_conocido", conocido_como, intentos, umbral, ventana_horas, repetido,
	agrupado} without a row; otherwise the attempt is recorded (Intento Numero WhatsApp; the same `message_id` never
	counts twice; a message inside minutos_agrupacion_intentos of the last counted one is stored as agrupado and
	does not count) and, on reaching intentos_bloqueo_whatsapp attempts inside ventana_intentos_bloqueo_horas, the
	number is blocked, Meta included when bloqueo_meta_habilitado is on → {bloqueado: true, accion: "bloquear",
	bloqueado_meta, motivo, motivo_meta, intentos, umbral, registro}; below the threshold → {bloqueado: false, accion:
	"contar", numero, intentos, umbral, ventana_horas, repetido, agrupado}. The router continues on omitir / contar and
	ends silently on ignorar / bloquear. Optional `run_id`, `message_id`, `origen`, `numero` (default: the caller)."""
	numero = _objetivo_bloqueo(telefono, args)
	if bloqueados.es_numero_de_canal(numero):
		raise ErrorCanal("numero_protegido", numero=numero)
	return bloqueados.registrar_intento(
		numero,
		origen=args.get("origen") if args.get("origen") in (bloqueados.ORIGEN_BOT, bloqueados.ORIGEN_API, bloqueados.ORIGEN_DESK) else bloqueados.ORIGEN_BOT,
		run_id=args.get("run_id"),
		message_id=args.get("message_id"),
	)


@endpoint
def bloquear_numero_whatsapp(telefono, args):
	"""Block a number now (instructions-26122217/18): the local list (reason, notes, who, when) and, when ENFA
	Settings.bloqueo_meta_habilitado is on and the number wrote within the last 24 h, Meta's Block Users API through
	Kapso. `numero` optional (default: the caller, i.e. the sender being handled, which counts as "wrote within 24 h"
	unless `escribio_24h` says otherwise); `motivo`, `notas`, `escribio_24h` (0/1), `via_meta` (0/1 overrides the
	switch). Returns {ok, numero, bloqueado: true, bloqueado_meta, motivo, motivo_meta (null when Meta blocked, else
	meta_deshabilitado | fuera_de_24h | kapso_no_configurado | error_meta | ya_bloqueado_meta), creado, registro}.
	A platform channel number → numero_protegido."""
	numero = _objetivo_bloqueo(telefono, args)
	propio = bloqueados.normalizar(telefono)
	escribio = args.get("escribio_24h")
	escribio_24h = sbool(escribio) if escribio not in (None, "") else (propio == numero)
	via_meta = args.get("via_meta")
	resultado = bloqueados.bloquear(
		numero,
		motivo=_texto_corto(args.get("motivo"), 500),
		notas=_texto_corto(args.get("notas"), 500),
		origen=bloqueados.ORIGEN_BOT,
		escribio_24h=escribio_24h,
		via_meta=sbool(via_meta) if via_meta not in (None, "") else None,
	)
	return {"ok": True, **resultado}


@endpoint
def desbloquear_numero_whatsapp(telefono, args):
	"""Unblock a number (instructions-26122218): activo = 0 on the row, the reason kept in its notes, and the attempt
	count starts again. `numero` optional (default: the caller), `motivo`. Returns {ok, numero, bloqueado: false,
	desbloqueado (false when it was not blocked), registro}."""
	numero = _objetivo_bloqueo(telefono, args)
	return {"ok": True, **bloqueados.desbloquear(numero, motivo=_texto_corto(args.get("motivo"), 500))}


def oportunidad_de_lead(lead):
	"""The Lead's open Opportunity (status Quotation, Sales Stage Cotizar), made with ERPNext's Lead → Opportunity
	mapping when there is none. An Open one is moved to Quotation. Returns (name, created)."""
	from erpnext.crm.doctype.lead.lead import _set_missing_values
	from frappe.model.mapper import get_mapped_doc

	etapa = ETAPA_COTIZAR if frappe.db.exists("Sales Stage", ETAPA_COTIZAR) else None
	existente = frappe.db.get_value(
		"Opportunity",
		{"opportunity_from": "Lead", "party_name": lead.name, "status": ["not in", ("Lost", "Closed")]},
		["name", "status"],
		as_dict=True,
		order_by="creation desc",
	)
	if existente:
		if existente.status == "Open":
			frappe.db.set_value("Opportunity", existente.name, {"status": "Quotation", "sales_stage": etapa})
		return existente.name, False
	# erpnext.crm.doctype.lead.lead.make_opportunity's mapping, without its read-permission check on the Lead
	op = get_mapped_doc(
		"Lead",
		lead.name,
		{
			"Lead": {
				"doctype": "Opportunity",
				"field_map": {
					"doctype": "opportunity_from",
					"name": "party_name",
					"lead_name": "contact_display",
					"company_name": "customer_name",
					"email_id": "contact_email",
					"mobile_no": "contact_mobile",
					"lead_owner": "opportunity_owner",
					"notes": "notes",
				},
			}
		},
		None,
		lambda source, target: _set_missing_values(source, target),
		ignore_permissions=True,
	)
	op.update(
		{
			"status": "Quotation",
			"sales_stage": etapa,
			"opportunity_type": "Sales" if frappe.db.exists("Opportunity Type", "Sales") else None,
			"company": lead.company or _empresa_por_defecto(),
			"contact_mobile": lead.mobile_no,
			"whatsapp": lead.whatsapp_no or lead.mobile_no,
			"utm_source": lead.utm_source,
		}
	)
	op.flags.ignore_permissions = True
	op.insert()
	return op.name, True


def _lead_del_llamante(telefono):
	nombre = lead_de(telefono)
	if not nombre:
		raise ErrorCanal("lead_no_encontrado")
	return frappe.get_doc("Lead", nombre)


def convertir_a_customer(telefono, oportunidad=None):
	"""Customer for the caller's Lead: the one already made from it (Customer.lead_name), else ERPNext's Lead →
	Customer mapping with opportunity_name, custom_whatsapp and the platform's default group / territory. The Lead's
	Contact (with the caller's Contact Phone) is linked to the Customer by ERPNext, so identify_contact sees a
	customer from then on. `oportunidad`, when given, must be the caller's Lead's."""
	from erpnext.crm.doctype.lead.lead import _make_customer

	from enfa_marketplace.comisiones import _grupo_clientes, _hoja

	lead = _lead_del_llamante(telefono)
	if oportunidad:
		if frappe.db.get_value("Opportunity", oportunidad, ["opportunity_from", "party_name"]) != ("Lead", lead.name):
			raise ErrorCanal("oportunidad_no_encontrada")
		op_nombre = oportunidad
	else:
		op_nombre = oportunidad_de_lead(lead)[0]
	numero = variantes_telefono(telefono)[0]
	_contacto_del_lead(lead, numero)
	cliente = frappe.db.get_value("Customer", {"lead_name": lead.name, "disabled": 0}, "name", order_by="creation")
	created = not cliente
	if created:
		customer = _make_customer(lead.name, ignore_permissions=True)
		ocupado = frappe.db.exists("Customer", {"custom_whatsapp": ["in", variantes_telefono(telefono)]})
		customer.update(
			{
				"opportunity_name": op_nombre,
				"customer_group": customer.customer_group or _grupo_clientes(),
				"territory": customer.territory
				or frappe.db.get_single_value("Selling Settings", "territory")
				or _hoja("Territory"),
				"custom_whatsapp": None if ocupado else numero,
			}
		)
		customer.flags.ignore_permissions = True
		primarios = _separar_primarios(customer)
		customer.insert()
		_restaurar_primarios(customer, primarios)
		cliente = customer.name
	return {"ok": True, "customer": cliente, "created": created, "lead": lead.name, "opportunity": op_nombre}


CAMPOS_PRIMARIOS = ("customer_primary_contact", "customer_primary_address")


def _separar_primarios(customer):
	"""instructions-26122519: ERPNext's _make_customer copies the Lead's default Contact / Address into
	customer_primary_contact / customer_primary_address, and Customer.on_update then "ensures" is_primary_contact /
	is_primary_address through frappe.set_value, that is a Contact / Address save as the session user with the usual
	permission checks. The bot role holds no DocType rights on purpose and the role All lost Contact write
	(v1_4.contacto_permiso_rol_all), so that save raised PermissionError and a Lead-only caller could no longer become a
	Customer (nor get a quote). The primary links leave the document for the insert, so on_update has nothing to
	ensure, and _restaurar_primarios writes them back itself. Returns {field: value} for that call."""
	primarios = {campo: customer.get(campo) for campo in CAMPOS_PRIMARIOS}
	for campo in CAMPOS_PRIMARIOS:
		customer.set(campo, None)
	return primarios


def _restaurar_primarios(customer, primarios):
	"""The writes ERPNext would have done, on the Lead's own Contact / Address only and without a permission-checked
	save: the is_primary flags, the Customer's primary links and what a save with the links in place fills in (the
	fetched mobile_no / email_id, the address display). No permission is granted to the bot role or to anyone."""
	contacto = primarios.get("customer_primary_contact")
	if contacto:
		frappe.db.set_value("Contact", contacto, "is_primary_contact", 1)
		datos = frappe.db.get_value("Contact", contacto, ["mobile_no", "email_id"], as_dict=True) or frappe._dict()
		customer.db_set({"customer_primary_contact": contacto, "mobile_no": datos.mobile_no, "email_id": datos.email_id})
	direccion = primarios.get("customer_primary_address")
	if direccion:
		from frappe.contacts.doctype.address.address import render_address

		frappe.db.set_value("Address", direccion, "is_primary_address", 1)
		customer.db_set(
			{"customer_primary_address": direccion, "primary_address": render_address(direccion, check_permissions=False)}
		)


@endpoint
def convertir_lead_a_oportunidad(telefono, args):
	"""The caller's Lead → Opportunity (Quotation / Cotizar). Idempotent: an open Opportunity is returned."""
	lead = _lead_del_llamante(telefono)
	nombre, created = oportunidad_de_lead(lead)
	op = frappe.db.get_value("Opportunity", nombre, ["status", "sales_stage"], as_dict=True)
	return {
		"ok": True,
		"lead": lead.name,
		"opportunity": nombre,
		"created": created,
		"status": op.status,
		"sales_stage": op.sales_stage,
		"customer": frappe.db.get_value("Customer", {"lead_name": lead.name, "disabled": 0}, "name"),
	}


@endpoint
def oportunidad_a_customer(telefono, args):
	"""The caller's Lead (and Opportunity, optional `opportunity`) → Customer. Idempotent. A caller who already is a
	customer gets that Customer back (created false, lead / opportunity null when not from a Lead)."""
	existente = cliente_de(telefono)
	if existente:
		lead = frappe.db.get_value("Customer", existente, "lead_name")
		op = lead and frappe.db.get_value(
			"Opportunity", {"opportunity_from": "Lead", "party_name": lead, "status": ["not in", ("Lost", "Closed")]},
			"name", order_by="creation desc",
		)
		return {"ok": True, "customer": existente, "created": False, "lead": lead or None, "opportunity": op or None}
	if not variantes_telefono(telefono):
		raise ErrorCanal("falta_campo", campo="phone")
	return convertir_a_customer(telefono, args.get("opportunity"))


@endpoint
def baja_notificaciones(telefono, args):
	"""Carrier: stop (or, with reactivar, resume) new-load invitations. Honours the template footer: the fan-out
	excludes Suppliers with custom_whatsapp_opt_out = 1. Idempotent."""
	transportista = _transportista(telefono)
	if args.get("supplier") and args.supplier != transportista:
		raise ErrorCanal("no_autorizado")
	opt_out = 0 if sbool(args.get("reactivar")) else 1
	frappe.db.set_value("Supplier", transportista, "custom_whatsapp_opt_out", opt_out)
	nota = _("WhatsApp: avisos de cargas desactivados.") if opt_out else _("WhatsApp: avisos de cargas reactivados.")
	if args.get("motivo"):
		nota += " " + _("Motivo: {0}").format(frappe.utils.escape_html(str(args.motivo))[:500])
	frappe.get_doc("Supplier", transportista).add_comment("Info", nota)
	return {
		"supplier": transportista,
		"whatsapp_opt_out": bool(opt_out),
		"efectivo_desde": now_datetime().isoformat(timespec="seconds"),
	}


# carrier fan-out (template enfa_nueva_carga)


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
	"""Active carriers (Configuracion Plataforma.grupo_transportistas) with a WhatsApp number that did not opt out."""
	grupo = frappe.db.get_single_value("Configuracion Plataforma", "grupo_transportistas")
	filters = {"disabled": 0, "custom_whatsapp": ["is", "set"], "custom_whatsapp_opt_out": 0}
	if grupo:
		filters["supplier_group"] = grupo
	return frappe.get_all("Supplier", filters=filters, fields=["name", "supplier_name", "custom_whatsapp"])


def parametros_nueva_carga(viaje):
	"""Body parameters {{1}}..{{7}} of template enfa_nueva_carga, in order, pre-formatted:
	origen, destino, distancia_km (whole km), tipo_de_unidad, carga (tonnes + description), fecha (dd/mm/yyyy),
	fecha_limite_cotizacion (dd/mm/yyyy HH:mm; the bid deadline, Spec v6 K2)."""
	return [
		viaje.origen or "",
		viaje.destino or "",
		f"{round(flt(viaje.distancia_km)):,}" if flt(viaje.distancia_km) else "-",
		viaje.tipo_de_unidad or "-",
		fmt_carga(viaje),
		fmt_fecha(viaje.fecha),
		fmt_fecha_hora(viaje.fecha_limite_cotizacion) or _("Sin fecha límite"),
	]


def variables_nueva_carga(viaje, destinatario):
	"""Variables of one W2 (enfa-carrier-bid) execution. segundos_para_cierre sizes the wait node to the deadline."""
	params = parametros_nueva_carga(viaje)
	segundos = None
	if viaje.fecha_limite_cotizacion:
		segundos = max(int((get_datetime(viaje.fecha_limite_cotizacion) - now_datetime()).total_seconds()), 0)
	return {
		"viaje": viaje.name,
		"origen": params[0],
		"destino": params[1],
		"distancia_km": params[2],
		"tipo_de_unidad": params[3],
		"carga": params[4],
		"peso_kg": flt(viaje.peso_kg),
		"fecha": params[5],
		"fecha_limite_cotizacion": params[6],
		"segundos_para_cierre": segundos,
		"transportista": destinatario.name,
	}


def fanout_nueva_carga(viaje):
	"""Background job: invite every carrier to bid on a new open trip through the registered WhatsApp sender,
	called as sender(viaje=doc, destinatario=row, plantilla, parametros, variables)."""
	doc = frappe.get_doc("Viaje", viaje)
	if doc.status != "Abierto" or doc.cotizaciones_cerradas():  # awarded, cancelled or past the deadline
		return
	destinatarios = destinatarios_nueva_carga(doc)
	senders = frappe.get_hooks("enfa_whatsapp_sender")
	if not senders:
		frappe.logger("enfa_whatsapp").info(
			f"fanout {viaje}: sin enfa_whatsapp_sender; {len(destinatarios)} destinatarios no notificados"
		)
		return
	enviar = frappe.get_attr(senders[-1])
	parametros = parametros_nueva_carga(doc)
	for destinatario in destinatarios:
		try:
			enviar(
				viaje=doc,
				destinatario=destinatario,
				plantilla="enfa_nueva_carga",
				parametros=parametros,
				variables=variables_nueva_carga(doc, destinatario),
			)
		except Exception:
			frappe.log_error(title=f"ENFA fanout {viaje} → {destinatario.name}", message=frappe.get_traceback())
