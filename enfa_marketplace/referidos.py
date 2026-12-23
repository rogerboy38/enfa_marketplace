"""Referral promotion (instructions-26122201/04): a new WhatsApp number that registers with a referrer's code credits
promotion days to the referrer.

Code: `REF-<digits>` with the referrer's WhatsApp number as WhatsApp sends it (wa_id: country code, no +), e.g.
REF-528714765066; the referral link pre-fills "... Ref: REF-528714765066". normalizar_codigo accepts the prefix in any
case, with or without a separator, the number with or without + (spaces, dashes and dots dropped) and the whole message
text ("Hola, quiero cotizar un flete Ref: REF-528714765066"); a bare number (+52..., 52...) counts only when passed as
codigo_referido, never from free text. Mexican numbers with or without the legacy 1 after 52 are the same referrer.

Rules (brief decisions 1, 4, 6; 26122204 §8): the credit happens once, when the referred number registers (Lead +
Contact); the number must not have existed before as a Customer, carrier, Lead or Contact Phone; one credit per
referred number; nobody refers their own number; the referrer must be an enabled Customer or Supplier (a Lead is not
one yet). Days per referral and an optional cap come from ENFA Settings (dias_promocion_por_referido,
tope_dias_promocion_referidos). Every attempt that carries a code leaves a Referido Promocion row (Acreditado, or
Rechazado with the motivo); a rejection or an unexpected error never fails the Lead intake, the response says why
(`motivo`).
"""

import re

import frappe
from frappe.utils import add_days, cint, cstr, getdate, now_datetime, today

PREFIJO = "REF"
ORIGEN_WHATSAPP = "WhatsApp link"
ACREDITADO, RECHAZADO = "Acreditado", "Rechazado"
CAMPO_COUNT = "custom_referidos_count"
CAMPO_DIAS = "custom_dias_promocion_acumulados"
CAMPO_HASTA = "custom_promocion_free_hasta"
# "Ref: REF-528714765066", "ref 52 871 476 5066", "REF-+528714765066": the prefix (not inside a word), an optional
# separator, an optional +, 10 to 15 digits with spaces, dashes or dots between them
PATRON_CODIGO = re.compile(
	rf"(?<![A-Za-z0-9]){PREFIJO}\s*[-_:#]?\s*\+?\s*(\d(?:[\s\-.]?\d){{9,14}})(?!\d)", re.IGNORECASE
)
PATRON_NUMERO = re.compile(r"\+?\d{10,15}")


def _digitos(valor):
	return re.sub(r"\D", "", cstr(valor))


def codigo_de(telefono):
	"""The code a number hands out: REF-<digits without +>; None for a number that is not 10-15 digits."""
	digitos = _digitos(telefono)
	return f"{PREFIJO}-{digitos}" if 10 <= len(digitos) <= 15 else None


def extraer_codigo(texto):
	"""The first REF-<number> inside free text (the message a referral link pre-fills), canonical; None when absent."""
	m = PATRON_CODIGO.search(cstr(texto))
	return codigo_de(m.group(1)) if m else None


def normalizar_codigo(valor):
	"""Canonical REF-<digits> from the code in any accepted spelling, a bare number, or a text that contains the code;
	None when nothing parses."""
	texto = cstr(valor).strip()
	if not texto:
		return None
	compacto = re.sub(r"[\s\-.()]", "", texto)
	if PATRON_NUMERO.fullmatch(compacto):
		return codigo_de(compacto)
	return extraer_codigo(texto)


def config():
	return frappe._dict(
		dias=cint(frappe.db.get_single_value("ENFA Settings", "dias_promocion_por_referido")),
		tope=cint(frappe.db.get_single_value("ENFA Settings", "tope_dias_promocion_referidos")),
	)


def referidor_de(digitos):
	"""("Customer" | "Supplier", name) of the enabled party whose WhatsApp is the code's number, else (None, None)."""
	from enfa_marketplace.api.whatsapp import cliente_de, transportista_de

	cliente = cliente_de(digitos)
	if cliente:
		return "Customer", cliente
	transportista = transportista_de(digitos)
	return ("Supplier", transportista) if transportista else (None, None)


def numero_registrado(telefono):
	"""Whether the number already exists as a Customer, carrier, Lead or any Contact Phone (decision 4: only a number
	new to the system counts as a referral)."""
	from enfa_marketplace.api.whatsapp import _TELEFONO_LIMPIO, cliente_de, lead_de, transportista_de, variantes_digitos

	if cliente_de(telefono) or transportista_de(telefono) or lead_de(telefono):
		return True
	variantes = variantes_digitos(telefono)
	if not variantes:
		return False
	return bool(
		frappe.db.sql(
			f"select 1 from `tabContact Phone` cp where cp.parenttype = 'Contact' and {_TELEFONO_LIMPIO} in %(variantes)s limit 1",
			{"variantes": tuple(variantes)},
		)
	)


def respuesta_sin_codigo():
	"""The referral keys every registrar_lead_whatsapp response carries, for a registration without a code."""
	return {
		"codigo_referido": None,
		"referido_por": None,
		"referidor_tipo": None,
		"promocion_aplicada": False,
		"dias_acreditados": 0,
		"motivo": "sin_codigo",
		"referido_promocion": None,
		"promocion_free_hasta": None,
	}


def procesar_referido(codigo, telefono_referido, era_nuevo, lead=None, contacto=None, origen=ORIGEN_WHATSAPP, codigo_crudo=None):
	"""One referral attempt for the number that just registered. `codigo` is the canonical code (normalizar_codigo /
	extraer_codigo) or None when what arrived parses to nothing (`codigo_crudo` keeps it for the record). `era_nuevo`
	says whether the number was unknown before the registration. Writes a Referido Promocion row and, when credited,
	the referrer's summary fields; returns the response keys. Never raises: an unexpected error is rolled back to this
	call's savepoint, logged, and answered as motivo error_referido."""
	resultado = respuesta_sin_codigo()
	resultado.update(codigo_referido=codigo, motivo=None)
	frappe.db.savepoint("enfa_referido")
	try:
		return _procesar(resultado, codigo, codigo_crudo, telefono_referido, era_nuevo, lead, contacto, origen)
	except Exception:
		frappe.db.rollback(save_point="enfa_referido")
		frappe.log_error(title=f"ENFA referido {codigo or cstr(codigo_crudo)[:40]}", message=frappe.get_traceback())
		resultado.update(
			promocion_aplicada=False, dias_acreditados=0, motivo="error_referido", referido_promocion=None, promocion_free_hasta=None
		)
		return resultado


def _procesar(resultado, codigo, codigo_crudo, telefono_referido, era_nuevo, lead, contacto, origen):
	from enfa_marketplace.api.whatsapp import lead_de, variantes_digitos

	referido = _digitos(telefono_referido)
	registro = frappe._dict(
		codigo_referido=codigo or cstr(codigo_crudo).strip()[:140] or "-",
		referido_telefono=referido,
		referido_lead=lead,
		referido_contact=contacto,
		origen=origen,
	)

	def rechazo(motivo):
		resultado.update(motivo=motivo, referido_promocion=_guardar(registro, estado=RECHAZADO, motivo=motivo))
		return resultado

	if not codigo:
		return rechazo("codigo_invalido")
	digitos_referidor = codigo.split("-", 1)[1]
	registro.referidor_telefono = digitos_referidor
	tipo, referidor = referidor_de(digitos_referidor)
	registro.update(referidor_tipo=tipo, referidor=referidor)
	resultado.update(referidor_tipo=tipo, referido_por=referidor)
	if not referidor:
		return rechazo("referidor_no_valido" if lead_de(digitos_referidor) else "referidor_no_encontrado")
	if set(variantes_digitos(digitos_referidor)) & set(variantes_digitos(referido)):
		return rechazo("auto_referido")
	previo = frappe.db.get_value(
		"Referido Promocion",
		{"referido_telefono": ["in", variantes_digitos(referido) or [referido]], "estado": ACREDITADO},
		["name", "referidor_tipo", "referidor", "dias_acreditados", "promocion_free_hasta"],
		as_dict=True,
	)
	if previo:
		if (previo.referidor_tipo, previo.referidor) == (tipo, referidor):
			# the same registration reported again (a retry): the credit stands, nothing is added
			resultado.update(
				promocion_aplicada=True,
				dias_acreditados=cint(previo.dias_acreditados),
				motivo="ya_acreditado",
				referido_promocion=previo.name,
				promocion_free_hasta=cstr(previo.promocion_free_hasta) or None,
			)
			return resultado
		return rechazo("referido_duplicado")
	if not era_nuevo:
		return rechazo("referido_existente")
	cfg = config()
	if cfg.dias <= 0:
		return rechazo("promocion_desactivada")
	resumen = frappe.db.get_value(tipo, referidor, [CAMPO_COUNT, CAMPO_DIAS, CAMPO_HASTA], as_dict=True)
	acumulados = cint(resumen.get(CAMPO_DIAS))
	dias = cfg.dias if cfg.tope <= 0 else min(cfg.dias, cfg.tope - acumulados)
	if dias <= 0:
		return rechazo("tope_alcanzado")
	hoy = getdate(today())
	base = max(hoy, getdate(resumen.get(CAMPO_HASTA))) if resumen.get(CAMPO_HASTA) else hoy
	hasta = add_days(base, dias)
	# counters only: no validate, no modified bump (a desk user editing the party must not hit a timestamp conflict)
	frappe.db.set_value(
		tipo,
		referidor,
		{CAMPO_COUNT: cint(resumen.get(CAMPO_COUNT)) + 1, CAMPO_DIAS: acumulados + dias, CAMPO_HASTA: hasta},
		update_modified=False,
	)
	nombre = _guardar(
		registro, estado=ACREDITADO, dias_acreditados=dias, fecha_acreditacion=now_datetime(), promocion_free_hasta=hasta
	)
	resultado.update(
		promocion_aplicada=True, dias_acreditados=dias, motivo=None, referido_promocion=nombre, promocion_free_hasta=cstr(hasta)
	)
	return resultado


def _guardar(registro, **valores):
	doc = frappe.get_doc({"doctype": "Referido Promocion", **registro, **valores})
	doc.insert(ignore_permissions=True)
	return doc.name
