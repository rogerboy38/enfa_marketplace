# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier costs and profitability, Phase 2B-1 (instructions-26123009; decisions Phase 1 v2 / Phase 2B) with the fixes
of Comet's PR #21 review and the owner's rulings (instructions-26123010: D1 fee exposure, D3 amounts, Rulings 2 and 5).

Two levels, both captured by the carrier from its workspace and never prefilled:

- fixed monthly costs of the carrier: `Supplier.custom_gastos_fijos` (child `Gasto Fijo Transportista`: seguro, pagos,
  permisos, depreciación, otro; importe mensual) plus the payroll part, `Gasto Nomina Transportista` (salario, IMSS
  base), a DocType of its own whose only permission is System Manager (Ruling 5, option C: Operaciones reads the
  Supplier and its other fixed costs but never a salary; the carrier reads and writes its own rows through api.gastos
  with ignore_permissions). The catalogue the carrier sees is still the seven concepts: the split is storage only.
- variable and operator costs of one trip: `Viaje.gastos` (child `Gasto Viaje`: llantas, mantenimiento, refacciones,
  combustible, casetas, viáticos, comidas, otro; a mode per entry: Subestimado / Realista (recomendado) / Conservador /
  Exacto, "Tengo el número exacto").

Profitability of a trip (Ruling 1; documented here, no dashboard block yet):

	rentabilidad = ingreso − variable − fijo_prorrateado

- ingreso is what the carrier earns, labelled "Ingreso por viaje": `tarifa − comision_monto` on a Marketplace trip,
  `tarifa` on a Reseller trip. While Configuracion Plataforma.mostrar_comision_transportista is off (the default) the
  carrier-facing figures carry only the net: neither `tarifa` nor `comision_monto` leaves this module (D1); when it is
  on, the detail adds both, as the carrier's trip list does. `precio_cliente` is never the carrier's revenue.
- variable is the sum of the trip's `gastos`; fijo_prorrateado prorates the fixed monthly total: by days when the
  trip has `fecha` and `fecha_entrega` (set when it reaches Entregado), `fijos / 30 × días`; only when the days are
  missing, by distance, `fijos / 30 × distancia_km / km_por_dia`, flagged "estimado por km; faltan fechas"; nothing
  when neither is known. km_por_dia is inherited (Ruling 2): the user's Portal User row on the Supplier, else the
  Supplier, else ENFA Settings.km_por_dia_default (500 while the setting is empty).
- captured (D3): a row counts only when its amount is greater than zero. The Currency columns are NOT NULL, so a
  blank amount is stored as 0 and counts as nothing (the same as an explicit 0); a non-numeric, NaN, infinite,
  negative or oversized amount is refused with a 400 before anything is saved. The result is None until something is
  captured: "Rentabilidad only if Gastos filled". The platform's own pricing inputs (Tipo de Unidad costs, ENFA
  Settings cost defaults, Cotizacion Flete costo_*, Viaje.costo_cotizado / precio_cotizado) are never read here.

Operational dates of a trip (2B-1): `Viaje.fecha_carga_hora` / `fecha_descarga_hora`, else the trip's Carta Porte
(`carga_fecha` + `carga_hora`, `descarga_fecha` + `descarga_hora`) when one exists."""

import math
import re
from datetime import datetime

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, getdate

from enfa_marketplace import comisiones
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos

CONCEPTOS_FIJOS = ("Seguro", "Pagos", "Permisos", "Depreciación", "Salario", "IMSS base", "Otro")  # the carrier's catalogue
CONCEPTOS_NOMINA = ("Salario", "IMSS base")  # Ruling 5: stored in Gasto Nomina Transportista, System Manager only
CONCEPTOS_FIJOS_GENERALES = tuple(c for c in CONCEPTOS_FIJOS if c not in CONCEPTOS_NOMINA)  # the Supplier table
CONCEPTOS_VIAJE = ("Llantas", "Mantenimiento", "Refacciones", "Combustible", "Casetas", "Viáticos", "Comidas", "Otro")
MODOS = ("Subestimado", "Realista", "Conservador", "Exacto")  # Realista = recomendado; Exacto = "Tengo el número exacto"
MODO_DEFAULT = "Realista"
DIAS_MES = 30
KM_POR_DIA_DEFAULT = 500  # what ENFA Settings.km_por_dia_default means while empty (Ruling 2)
KM_POR_DIA_MAX = 5000
MAX_IMPORTE = 100_000_000  # D3: above this an amount is a typing error, not a cost
MAX_DIGITOS = 40  # N3: longer numeric or date-time text is refused before it is parsed
CAMPO_FIJOS = "custom_gastos_fijos"
CAMPO_KM = "custom_km_por_dia"  # on Supplier and on the Portal User row (Ruling 2)
DOCTYPE_NOMINA = "Gasto Nomina Transportista"
ETIQUETA_INGRESO = "Ingreso por viaje"
NOTA_KM = "estimado por km; faltan fechas"
FUENTES_KM = ("fila", "transportista", "plataforma")
_NUMERO = re.compile(r"^-?\d+(\.\d+)?$")


# --- validation of what the carrier types (D3) ----------------------------------------------------------------------


def _numero_invalido(etiqueta, valor):
	frappe.throw(_("El {0} no es un número válido: {1}.").format(_(etiqueta), cstr(valor)[:40] or "—"), DatosInvalidos)


def codificable(valor, etiqueta="texto"):
	"""R2 (instructions-26123102): a string with a lone surrogate (a broken JSON escape such as \\ud800) can neither be
	stored by MariaDB nor echoed by the JSON encoder; it is refused here with a 400 instead of a 500 further down."""
	try:
		valor.encode("utf-8")
	except UnicodeEncodeError:
		frappe.throw(_("El campo {0} contiene caracteres no válidos.").format(_(etiqueta)), DatosInvalidos)
	return valor


def texto(valor, maximo, etiqueta="texto"):
	"""A text parameter as typed: None or empty → None; a string, trimmed and cut at `maximo` characters; anything else
	(numbers, booleans, lists, objects) → 400 (N3, instructions-26123011) instead of an AttributeError further down; a
	string that is not valid Unicode → 400 (R2)."""
	if valor is None:
		return None
	if isinstance(valor, bool) or not isinstance(valor, str):
		frappe.throw(_("El campo {0} debe ser texto.").format(_(etiqueta)), DatosInvalidos)
	return codificable(valor, etiqueta).strip()[:maximo] or None


def importe_valido(valor, etiqueta="importe"):
	"""None for a blank amount; the amount for a well-formed, finite, non-negative number up to MAX_IMPORTE; a 400
	(DatosInvalidos) for anything else: text, booleans, NaN, infinity, exponents, negatives, oversized values and
	integers too large for a float (N3: an OverflowError is a 400 here, not a 500)."""
	if valor is None or (isinstance(valor, str) and not valor.strip()):
		return None
	if isinstance(valor, bool):
		_numero_invalido(etiqueta, valor)
	if isinstance(valor, str):
		codificable(valor, etiqueta)  # R2: a broken string is refused before the message would echo it
	try:
		if isinstance(valor, (int, float)):
			numero = float(valor)
		elif isinstance(valor, str) and len(valor.strip()) <= MAX_DIGITOS and _NUMERO.match(valor.strip()):
			numero = float(valor.strip())
		else:
			_numero_invalido(etiqueta, valor)
	except (OverflowError, ValueError):
		_numero_invalido(etiqueta, valor)
	if math.isnan(numero) or math.isinf(numero):
		_numero_invalido(etiqueta, valor)
	if numero < 0:
		frappe.throw(_("El {0} no puede ser negativo.").format(_(etiqueta)), DatosInvalidos)
	if numero > MAX_IMPORTE:
		frappe.throw(_("El {0} supera el máximo permitido ({1}).").format(_(etiqueta), f"{MAX_IMPORTE:,}"), DatosInvalidos)
	return flt(numero, 2)


def fecha_valida(valor, etiqueta="fecha"):
	"""None for an empty value; a naive datetime for a local date-time string (`AAAA-MM-DD HH:MM:SS`, `T` accepted) or
	object; a 400 for anything else, including a date-time that carries a timezone (N3: the API takes local naive
	date-times; a client must not send `toISOString()`'s `Z`)."""
	if valor is None or (isinstance(valor, str) and not valor.strip()):
		return None
	if isinstance(valor, datetime):
		fecha = valor
	elif not isinstance(valor, str) or len(valor.strip()) > MAX_DIGITOS:
		frappe.throw(_("La {0} no es válida: {1}.").format(_(etiqueta), cstr(valor)[:40]), DatosInvalidos)
	else:
		codificable(valor, etiqueta)  # R2
		try:
			fecha = get_datetime(valor.strip())
		except Exception:
			fecha = None
		if fecha is None:
			# R1 (instructions-26123102): Frappe answers None, not an error, for 0000-00-00 / 0001-01-01 and the like
			frappe.throw(_("La {0} no es válida: {1}.").format(_(etiqueta), valor.strip()[:40]), DatosInvalidos)
	if fecha.tzinfo is not None:
		frappe.throw(
			_("La {0} debe enviarse sin zona horaria, como fecha y hora locales (AAAA-MM-DD HH:MM:SS).").format(_(etiqueta)),
			DatosInvalidos,
		)
	return fecha


def km_por_dia_valido(valor):
	"""None to inherit (empty or 0); an integer 1..KM_POR_DIA_MAX to set; a 400 for text, decimals, booleans, negative
	values (N2, instructions-26123011) and values above the maximum (Ruling 2)."""
	if valor is None or (isinstance(valor, str) and not valor.strip()):
		return None
	if isinstance(valor, str):
		codificable(valor, "km por día")  # R2
	es_entero = isinstance(valor, int) and not isinstance(valor, bool)
	es_texto_entero = isinstance(valor, str) and len(valor.strip()) <= MAX_DIGITOS and re.fullmatch(r"-?\d+", valor.strip())
	if not (es_entero or es_texto_entero):
		frappe.throw(_("Los km por día deben ser un número entero: {0}.").format(cstr(valor)[:40]), DatosInvalidos)
	km = valor if es_entero else int(valor.strip())
	if km == 0:
		return None
	if km < 0:
		frappe.throw(_("Los km por día no pueden ser negativos."), DatosInvalidos)
	if km > KM_POR_DIA_MAX:
		frappe.throw(_("Los km por día superan el máximo permitido ({0}).").format(KM_POR_DIA_MAX), DatosInvalidos)
	return km


def validar_fila_fija(fila):
	concepto = texto(fila.get("concepto"), 60, "concepto") or ""
	if concepto not in CONCEPTOS_FIJOS:
		frappe.throw(_("Concepto de gasto fijo no válido: {0}.").format(concepto or "—"), DatosInvalidos)
	return {
		"concepto": concepto,
		"descripcion": texto(fila.get("descripcion"), 140, "descripción"),
		"importe_mensual": importe_valido(fila.get("importe_mensual"), "importe mensual"),
		"notas": texto(fila.get("notas"), 500, "notas"),
	}


def validar_fila_viaje(fila):
	concepto = texto(fila.get("concepto"), 60, "concepto") or ""
	if concepto not in CONCEPTOS_VIAJE:
		frappe.throw(_("Concepto de gasto del viaje no válido: {0}.").format(concepto or "—"), DatosInvalidos)
	modo = texto(fila.get("modo"), 60, "modo") or MODO_DEFAULT
	if modo not in MODOS:
		frappe.throw(_("Modo de captura no válido: {0}.").format(modo), DatosInvalidos)
	return {
		"concepto": concepto,
		"modo": modo,
		"importe": importe_valido(fila.get("importe"), "importe"),
		"notas": texto(fila.get("notas"), 500, "notas"),
	}


def es_nomina(concepto):
	return concepto in CONCEPTOS_NOMINA


def separar_fijos(filas):
	"""(general rows for the Supplier table, payroll rows for Gasto Nomina Transportista), Ruling 5."""
	return [f for f in filas if not es_nomina(f["concepto"])], [f for f in filas if es_nomina(f["concepto"])]


# --- dates and km/day ------------------------------------------------------------------------------------------------


def fechas_operativas(viaje):
	"""{"carga", "descarga", "fuente"}: the trip's own fecha_carga_hora / fecha_descarga_hora, else the latest Carta
	Porte of the trip (date + time), else None. `viaje` is a Viaje document or name."""
	doc = viaje if hasattr(viaje, "name") else frappe.get_doc("Viaje", viaje)
	carga = get_datetime(doc.get("fecha_carga_hora")) if doc.get("fecha_carga_hora") else None
	descarga = get_datetime(doc.get("fecha_descarga_hora")) if doc.get("fecha_descarga_hora") else None
	fuente = "viaje" if (carga or descarga) else None
	if not (carga and descarga):
		carta = frappe.get_all(
			"Carta Porte",
			filters={"viaje": doc.name},
			fields=["carga_fecha", "carga_hora", "descarga_fecha", "descarga_hora"],
			order_by="creation desc",
			limit=1,
		)
		if carta:
			c = carta[0]
			if not carga and c.carga_fecha:
				carga = get_datetime(f"{c.carga_fecha} {c.carga_hora or '00:00:00'}")
				fuente = fuente or "carta_porte"
			if not descarga and c.descarga_fecha:
				descarga = get_datetime(f"{c.descarga_fecha} {c.descarga_hora or '00:00:00'}")
				fuente = fuente or "carta_porte"
	return {"carga": carga, "descarga": descarga, "fuente": fuente}


def km_por_dia(supplier, user=None):
	"""{"valor", "fuente"}: the km of distance that stand for one day of fixed costs (Ruling 2). The user's Portal
	User row on the Supplier when set ("fila"), else the Supplier's value ("transportista"), else ENFA
	Settings.km_por_dia_default, 500 while empty ("plataforma"). Sites not yet migrated to the fields answer 500."""
	user = user or frappe.session.user
	if supplier and user and user != "Guest" and frappe.db.has_column("Portal User", CAMPO_KM):
		fila = cint(
			frappe.db.get_value("Portal User", {"parenttype": "Supplier", "parent": supplier, "user": user}, CAMPO_KM)
		)
		if fila > 0:
			return {"valor": fila, "fuente": "fila"}
	if supplier and frappe.db.has_column("Supplier", CAMPO_KM):
		propio = cint(frappe.db.get_value("Supplier", supplier, CAMPO_KM))
		if propio > 0:
			return {"valor": propio, "fuente": "transportista"}
	plataforma = cint(frappe.db.get_single_value("ENFA Settings", "km_por_dia_default"))
	return {"valor": plataforma if plataforma > 0 else KM_POR_DIA_DEFAULT, "fuente": "plataforma"}


# --- the two stores of fixed costs (Ruling 5) -------------------------------------------------------------------------


def filas_fijas(supplier):
	"""The carrier's fixed costs as one list: the Supplier table rows, then the payroll rows (name, concepto,
	descripcion, importe_mensual, notas). Reads bypass DocType permissions: callers check ownership first."""
	if not supplier:
		return []
	campos = ["name", "concepto", "descripcion", "importe_mensual", "notas"]
	filas = []
	if frappe.db.has_column("Gasto Fijo Transportista", "importe_mensual"):
		filas += frappe.get_all(
			"Gasto Fijo Transportista",
			filters={"parenttype": "Supplier", "parent": supplier, "parentfield": CAMPO_FIJOS},
			fields=campos,
			order_by="idx asc",
		)
	if frappe.db.table_exists(DOCTYPE_NOMINA):
		filas += frappe.get_all(DOCTYPE_NOMINA, filters={"transportista": supplier}, fields=campos, order_by="creation asc, name asc")
	return filas


def fijos_mensuales(supplier):
	"""Sum of the carrier's fixed monthly costs, both stores (0 when nothing captured)."""
	return flt(sum(flt(f.importe_mensual) for f in filas_fijas(supplier)), 2)


def sincronizar_nomina(supplier, filas):
	"""Make the payroll rows of the Supplier equal to `filas` (validated dicts): existing documents are updated in
	place, missing ones inserted, surplus ones deleted. ignore_permissions: the caller checked ownership."""
	existentes = frappe.get_all(DOCTYPE_NOMINA, filters={"transportista": supplier}, pluck="name", order_by="creation asc, name asc")
	for i, fila in enumerate(filas):
		valores = {**fila, "importe_mensual": fila.get("importe_mensual") or 0}
		if i < len(existentes):
			doc = frappe.get_doc(DOCTYPE_NOMINA, existentes[i])
			doc.update(valores)
			doc.flags.ignore_permissions = True
			doc.save()
		else:
			frappe.get_doc({"doctype": DOCTYPE_NOMINA, "transportista": supplier, **valores}).insert(ignore_permissions=True)
	for nombre in existentes[len(filas) :]:
		frappe.delete_doc(DOCTYPE_NOMINA, nombre, ignore_permissions=True, force=True)


# --- profitability ----------------------------------------------------------------------------------------------------


def variable_viaje(doc):
	return flt(sum(flt(g.importe) for g in (doc.get("gastos") or [])), 2)


def capturado_viaje(doc):
	"""D3: a per-trip row counts only with an amount above zero (a blank amount is stored as 0)."""
	return any(flt(g.importe) > 0 for g in (doc.get("gastos") or []))


def ingreso_transportista(doc, mostrar_comision=None):
	"""(amount, detail) of what the carrier earns on the trip, "Ingreso por viaje"; None until a bid is accepted.
	Never precio_cliente. D1: `tarifa` and `comision_monto` appear in the detail only while the platform fee is shown
	to carriers (Configuracion Plataforma.mostrar_comision_transportista); off, the detail says only "ingreso"."""
	if mostrar_comision is None:
		mostrar_comision = comisiones.mostrar_comision_transportista()
	detalle = {"etiqueta": ETIQUETA_INGRESO, "mostrar_comision": bool(mostrar_comision), "base": None}
	if not doc.get("cotizacion_aceptada") or doc.get("tarifa") in (None, ""):
		return None, detalle
	tarifa = flt(doc.tarifa)
	marketplace = doc.get("tier") == comisiones.TIER_MARKETPLACE
	comision = flt(doc.get("comision_monto")) if marketplace else 0.0
	detalle["base"] = "ingreso"
	if mostrar_comision:
		detalle.update({"base": "tarifa − comision_monto" if marketplace else "tarifa", "tarifa": tarifa, "comision_monto": comision})
	return flt(tarifa - comision, 2), detalle


def dias_viaje(doc):
	"""Days the trip took, from `fecha` to `fecha_entrega` inclusive; None until delivered."""
	if not (doc.get("fecha") and doc.get("fecha_entrega")):
		return None
	return max(1, (getdate(doc.fecha_entrega) - getdate(doc.fecha)).days + 1)


def prorrateo_fijos(doc, fijos, km_dia=KM_POR_DIA_DEFAULT):
	"""(amount, base, days, note) of the fixed costs that belong to the trip: by days; only when the days are missing,
	by distance with the note "estimado por km; faltan fechas"; else None."""
	fijos = flt(fijos)
	dias = dias_viaje(doc)
	if not fijos:
		return 0.0, None, dias, None
	if dias:
		return flt(fijos / DIAS_MES * dias, 2), "dias", dias, None
	km = flt(doc.get("distancia_km"))
	if km > 0 and cint(km_dia) > 0:
		return flt(fijos / DIAS_MES * km / cint(km_dia), 2), "km", None, NOTA_KM
	return None, None, None, None


def rentabilidad(viaje, supplier=None, user=None):
	"""Profitability of a trip for its carrier, or None values until costs are captured. `user` picks the km/day row
	(the session user by default)."""
	doc = viaje if hasattr(viaje, "name") else frappe.get_doc("Viaje", viaje)
	supplier = supplier or doc.get("transportista")
	fijos = fijos_mensuales(supplier)
	variable = variable_viaje(doc)
	# a capture is a per-trip row above zero (D3); fixed costs alone are not one (review F2 of PR #22, instructions-26123103):
	# Costo and Rentabilidad keep their empty state until the carrier captures something on the trip itself
	capturado = capturado_viaje(doc)
	ingreso, detalle = ingreso_transportista(doc)
	km = km_por_dia(supplier, user)
	fijo_prorrateado, base, dias, nota = prorrateo_fijos(doc, fijos, km["valor"])
	resultado = None
	if capturado and ingreso is not None and fijo_prorrateado is not None:
		resultado = flt(ingreso - variable - fijo_prorrateado, 2)
	return {
		"ingreso": ingreso,
		"ingreso_etiqueta": ETIQUETA_INGRESO,
		"ingreso_detalle": detalle,
		"variable": variable,
		"fijos_mensuales": fijos,
		"fijo_prorrateado": fijo_prorrateado,
		"base_prorrateo": base,
		"dias": dias,
		"km_por_dia": km["valor"],
		"km_por_dia_fuente": km["fuente"],
		"nota_prorrateo": nota,
		"capturado": capturado,
		"rentabilidad": resultado,
	}


def catalogo():
	"""What the workspace forms need: the fixed lists (never amounts, never the platform's cost defaults)."""
	return {
		"conceptos_fijos": list(CONCEPTOS_FIJOS),
		"conceptos_nomina": list(CONCEPTOS_NOMINA),
		"conceptos_viaje": list(CONCEPTOS_VIAJE),
		"modos": list(MODOS),
		"modo_default": MODO_DEFAULT,
		"dias_mes": DIAS_MES,
		"ingreso_etiqueta": ETIQUETA_INGRESO,
	}


def es_entero_positivo(valor):
	return cint(valor) > 0
