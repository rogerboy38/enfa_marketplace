# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Whitelisted endpoints of the carrier's costs (Phase 2B-1, instructions-26123009; PR #21 review fixes and rulings,
instructions-26123010). Carriers hold no write on Supplier or Viaje: every write here runs with ignore_permissions
after an ownership check, the pattern of api.transportista._actualizar. Fixed costs belong to the Supplier the user
acts for (api.portal.supplier_del_usuario, slug optional: a user with several carriers must pass the slug); per-trip
costs belong to the trip's awarded carrier. No UI is wired here (Phase 2B-2).

- D2: `filas` omitted (or empty text) touches nothing; an explicit empty list clears the rows. Both save endpoints.
- D3: malformed JSON, invalid dates, non-numeric / NaN / infinite / negative / oversized amounts → 400 (DatosInvalidos)
  before anything is saved.
- Ruling 1 (D1): the carrier-facing figures carry `ingreso` ("Ingreso por viaje"); `tarifa` and `comision_monto` leave
  only while Configuracion Plataforma.mostrar_comision_transportista is on (gastos.ingreso_transportista).
- Ruling 2: km/day for the km fallback is inherited (row > Supplier > ENFA Settings); the carrier sets its Supplier
  value through guardar_gastos_fijos(km_por_dia).
- Ruling 4 (option A): a Cerrado or Cancelado trip is read-only for the carrier (400 with a clear message; reads and
  downloads still work); System Manager may still correct it and the correction leaves a timeline note (Viaje tracks
  changes, so the Version row holds the diff).
- Ruling 5 (option C): payroll rows (Salario, IMSS base) live in Gasto Nomina Transportista, System Manager only; the
  carrier reads and writes its own through these endpoints, which present the seven concepts as one list."""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cstr, get_datetime, now

from enfa_marketplace import gastos as modelo
from enfa_marketplace.api.portal import ROL_ADMIN, supplier_del_usuario
from enfa_marketplace.api.transportista import ErrorEstado, viaje_del_transportista
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import DatosInvalidos

MAX_FILAS = 60
ESTADOS_FINALES = ("Cerrado", "Cancelado")


def _filas(valor):
	"""None when the parameter was omitted or empty text (D2: nothing to touch); the list of rows otherwise; a 400 for
	malformed JSON, a non-list or too many rows."""
	if valor is None or (isinstance(valor, str) and not valor.strip()):
		return None
	if isinstance(valor, str):
		try:
			valor = json.loads(valor)
		except ValueError:
			frappe.throw(_("Las filas no son un JSON válido."), DatosInvalidos)
	if not isinstance(valor, list):
		frappe.throw(_("Las filas deben ser una lista."), DatosInvalidos)
	if len(valor) > MAX_FILAS:
		frappe.throw(_("Demasiadas filas (máximo {0}).").format(MAX_FILAS), DatosInvalidos)
	return [f if isinstance(f, dict) else {} for f in valor]


def viaje_propio(viaje, slug=None):
	"""The trip, locked for update, when its awarded carrier is the session carrier (System Manager: by slug).
	403 for another carrier's trip or an unawarded one, 404 for an unknown trip."""
	transportista = supplier_del_usuario(slug)
	try:
		doc = viaje_del_transportista(modelo.codificable(cstr(viaje or "").strip(), "viaje"), transportista)  # R2: a lone surrogate → 400
	except ErrorEstado as e:
		if e.datos["error"] == "viaje_no_encontrado":
			frappe.throw(_("Viaje no encontrado."), frappe.DoesNotExistError)
		frappe.throw(_("Este viaje no está adjudicado a su transportista."), frappe.PermissionError)
	return doc, transportista


def es_staff():
	return ROL_ADMIN in frappe.get_roles()


def verificar_editable(doc, accion):
	"""Ruling 4: once the trip is Cerrado or Cancelado the carrier only reads. Returns True when the caller is staff
	(System Manager) correcting a final trip, so the caller leaves a note; raises a 400 for a carrier."""
	if doc.status not in ESTADOS_FINALES:
		return False
	if es_staff():
		return True
	frappe.throw(_("Viaje {0} — no se pueden {1}.").format(_(doc.status).lower(), _(accion)), DatosInvalidos)


def anotar_correccion(doc, texto):
	"""Audit trail of a staff correction on a final trip: a timeline note next to the Version row."""
	doc.add_comment("Info", _("{0} después del cierre por staff ({1}).").format(texto, frappe.session.user))


def _fila_viaje(g):
	return {"concepto": g.concepto, "modo": g.modo, "importe": g.importe, "notas": g.notas, "capturado_en": g.capturado_en, "name": g.name}


def _resumen_fijos(supplier, user=None):
	km = modelo.km_por_dia(supplier, user)
	filas = modelo.filas_fijas(supplier)
	return {
		"supplier": supplier,
		"filas": filas,
		"total_mensual": modelo.fijos_mensuales(supplier),
		"km_por_dia": km["valor"],
		"km_por_dia_fuente": km["fuente"],
	}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def gastos_fijos(slug=None):
	"""The carrier's fixed monthly costs (its own Supplier only; both stores as one list), its effective km/day and
	the catalogue; amounts are never prefilled."""
	supplier = supplier_del_usuario(slug)
	return {**_resumen_fijos(supplier), **modelo.catalogo()}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def guardar_gastos_fijos(slug=None, filas=None, km_por_dia=None):
	"""Replace the carrier's fixed monthly costs with the rows given (concepto, descripcion, importe_mensual, notas):
	general concepts on the Supplier table, Salario / IMSS base in Gasto Nomina Transportista. `filas` omitted → the
	rows are untouched; an empty list clears them (D2). `km_por_dia` omitted → untouched; empty or 0 → inherit; an
	integer → the Supplier's own value (Ruling 2). Own Supplier only; invalid rows save nothing."""
	supplier = supplier_del_usuario(slug)
	nuevas = _filas(filas)
	limpias = [modelo.validar_fila_fija(f) for f in nuevas] if nuevas is not None else None
	km = modelo.km_por_dia_valido(km_por_dia) if km_por_dia is not None else None
	if limpias is not None or km_por_dia is not None:
		sup = frappe.get_doc("Supplier", supplier)
		if limpias is not None:
			generales, nomina = modelo.separar_fijos(limpias)
			sup.set(modelo.CAMPO_FIJOS, generales)
		if km_por_dia is not None:
			sup.set(modelo.CAMPO_KM, km or 0)
		sup.flags.ignore_permissions = True
		sup.save()
		if limpias is not None:
			modelo.sincronizar_nomina(supplier, nomina)
	resumen = _resumen_fijos(supplier)
	return {"ok": True, "filas": len(resumen["filas"]), "total_mensual": resumen["total_mensual"], "km_por_dia": resumen["km_por_dia"], "km_por_dia_fuente": resumen["km_por_dia_fuente"]}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def gastos_viaje(viaje, slug=None):
	"""The trip's variable costs, its operational dates, whether the carrier may still edit them (Ruling 4) and the
	profitability figures (None until costs exist; the fee only while it is shown to carriers)."""
	doc, transportista = viaje_propio(viaje, slug)
	fechas = modelo.fechas_operativas(doc)
	return {
		"viaje": doc.name,
		"status": doc.status,
		"editable": doc.status not in ESTADOS_FINALES,
		"filas": [_fila_viaje(g) for g in (doc.get("gastos") or [])],
		"caja": doc.get("caja"),
		"fecha_carga_hora": fechas["carga"],
		"fecha_descarga_hora": fechas["descarga"],
		"fuente_fechas": fechas["fuente"],
		"rentabilidad": modelo.rentabilidad(doc, transportista),
		**modelo.catalogo(),
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def guardar_gastos_viaje(viaje, filas=None, slug=None, caja=None, fecha_carga_hora=None, fecha_descarga_hora=None):
	"""Replace the trip's variable costs (concepto, modo, importe, notas) and, when given, the trailer id and the
	load / unload date-times. `filas` omitted → the rows are untouched; an empty list clears them (D2). Own awarded
	trip only; invalid rows, dates or amounts save nothing (D3). Cerrado / Cancelado: carrier 400, staff with a note."""
	doc, transportista = viaje_propio(viaje, slug)
	correccion = verificar_editable(doc, "modificar gastos")
	nuevas = _filas(filas)
	limpias = [modelo.validar_fila_viaje(f) for f in nuevas] if nuevas is not None else None
	carga = modelo.fecha_valida(fecha_carga_hora, "fecha de carga") if fecha_carga_hora is not None else None
	descarga = modelo.fecha_valida(fecha_descarga_hora, "fecha de descarga") if fecha_descarga_hora is not None else None
	if limpias is not None:
		ahora = now()
		for fila in limpias:
			fila.update({"capturado_por": frappe.session.user, "capturado_en": ahora})
		doc.set("gastos", limpias)
	if caja is not None:
		doc.caja = modelo.texto(caja, 60, "caja")
	if fecha_carga_hora is not None:
		doc.fecha_carga_hora = carga
	if fecha_descarga_hora is not None:
		doc.fecha_descarga_hora = descarga
	if doc.fecha_carga_hora and doc.fecha_descarga_hora and get_datetime(doc.fecha_descarga_hora) < get_datetime(doc.fecha_carga_hora):
		frappe.throw(_("La descarga no puede ser anterior a la carga."), DatosInvalidos)
	doc.flags.ignore_permissions = True
	doc.save()
	if correccion:
		anotar_correccion(doc, _("Corrección de gastos del viaje"))
	return {"ok": True, "filas": len(doc.get("gastos") or []), "rentabilidad": modelo.rentabilidad(doc, transportista)}
