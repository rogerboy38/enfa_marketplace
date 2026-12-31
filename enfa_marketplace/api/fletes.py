# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Whitelisted endpoints of the Fletes UI (Phase 2B-2, instructions-26123102): the three buckets with the Kanban columns,
the flete detail and the Kanban move. Ownership first: api.portal.supplier_del_usuario for the lists, api.gastos
.viaje_propio for one trip (another carrier → 403, an unawarded or unknown trip → 403 / 404); a user with several
carriers passes the slug (System Manager: any slug). Business refusals of a move come back as {"error": code,
"mensaje": …} with HTTP 200, the contract of the trip API (api.transportista.actualizar_estado_operativo); crafted
input → 400 (DatosInvalidos). Writes of the detail go through the 2B-1 endpoints (api.gastos, api.cierre,
api.conductores): nothing is written here but the move."""

import frappe
from frappe.rate_limiter import rate_limit

from enfa_marketplace import fletes as modelo
from enfa_marketplace import gastos
from enfa_marketplace.api import cierre as api_cierre
from enfa_marketplace.api import conductores as api_conductores
from enfa_marketplace.api.gastos import _fila_viaje, viaje_propio
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.api.transportista import ErrorEstado, avanzar_estado_operativo
from enfa_marketplace.enfa_marketplace.doctype.solicitud_correccion_estado_viaje.solicitud_correccion_estado_viaje import (
	ROL_ADMIN as ROL_CORRECCION,
)
from enfa_marketplace.gastos import texto

DOCTYPE_CORRECCION = "Solicitud Correccion Estado Viaje"
MAX_NOTA = 140


def _json_seguro(filas, campos):
	"""Dates as text, so the rows travel through `tojson` on a page as they do through the API."""
	for f in filas:
		for c in campos:
			if f.get(c) is not None and not isinstance(f[c], (str, int, float, bool)):
				f[c] = str(f[c])
	return filas


def correccion(viaje):
	"""What the UI says when a move goes backwards: the one way back is a Solicitud Correccion Estado Viaje in the
	Desk, filed by a Transportista Admin of the carrier or by staff (never from the portal)."""
	return {
		"doctype": DOCTYPE_CORRECCION,
		"puede_solicitar": ROL_CORRECCION in frappe.get_roles(),
		"url": f"/app/solicitud-correccion-estado-viaje/new?viaje={viaje}",
	}


def detalle_completo(doc, supplier):
	"""The detail payload plus what lives in other modules: the documents (no URL: downloads go through
	api.cierre.descargar_documento_viaje), the cost rows and catalogue, the closing tree, the limits and the carrier's
	drivers for the Operador selector, only while the trip is editable (Ruling 4 extension). Never precio_cliente,
	costo_cotizado or precio_cotizado; tarifa and comision_monto only inside `ingreso` while the fee is shown."""
	datos = modelo.detalle(doc, supplier)
	datos["documentos"] = _json_seguro([api_cierre._fila(d) for d in (doc.get("documentos") or [])], ("subido_en",))
	datos["documentos_tipos"] = list(api_cierre.TIPOS)
	datos["documentos_extensiones"] = {t: list(e) for t, e in api_cierre.EXTENSIONES.items()}
	datos["documentos_max_mb"] = api_cierre.MAX_BYTES // (1024 * 1024)
	datos["documentos_maximo"] = api_cierre.MAX_DOCUMENTOS
	datos["gastos"] = _json_seguro([_fila_viaje(g) for g in (doc.get("gastos") or [])], ("capturado_en",))
	datos["catalogo"] = gastos.catalogo()
	datos["arbol"] = {
		"si": api_cierre.INCIDENCIA_SI,
		"no": api_cierre.INCIDENCIA_NO,
		"tipos": list(api_cierre.TIPOS_INCIDENCIA),
		"rechazos": list(api_cierre.TIPOS_RECHAZO),
		"otro": "Otro",
		"rechazo": "Rechazo",
	}
	datos["conductores"] = api_conductores.lista(supplier) if datos["editable"] else []
	datos["correccion"] = correccion(doc.name)
	return datos


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def fletes(slug=None):
	"""The carrier's Fletes: rows by bucket (Option C), counts, the states in order, the Kanban columns and the driver
	rule; no money in the rows."""
	return modelo.resumen(supplier_del_usuario(slug))


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def flete(viaje, slug=None):
	"""One flete of the carrier, as the detail page shows it."""
	doc, supplier = viaje_propio(viaje, slug)
	return detalle_completo(doc, supplier)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def mover_flete(viaje, destino, nota=None, slug=None):
	"""The Kanban drop (or the "Avanzar" button of the detail): `destino` is a state name or a bucket (curso → the first
	moving state, terminado → Entregado). Forward only, through api.transportista.avanzar_estado_operativo: an earlier
	state → transicion_invalida (with the correction hint), the required driver → conductor_requerido, Cerrado →
	cierre_requerido, a Cerrado / Cancelado trip → viaje_final; the same state is a no-op. A drop on Entregado without
	evidencias is allowed: the trip stays in "cierre pendiente". Returns the row as the lists show it plus `avisos`."""
	doc, _supplier = viaje_propio(viaje, slug)
	destino = texto(destino, 60, "destino") or ""
	nota = texto(nota, MAX_NOTA, "nota")
	try:
		if doc.status in modelo.FINALES:
			raise ErrorEstado(modelo.ERROR_VIAJE_FINAL, status=doc.status)
		estado = modelo.estado_destino(destino, doc.estados_operativos())
		avanzar_estado_operativo(doc, estado, nota, origen=modelo.ORIGEN_PANEL)
	except ErrorEstado as e:
		datos = dict(e.datos)
		datos["mensaje"] = datos.get("mensaje") or modelo.mensaje_error(datos)
		if datos["error"] == "transicion_invalida":
			datos["correccion"] = correccion(doc.name)
		return datos
	fila = modelo.fila_de(doc) or {}
	return {"ok": True, **fila, "avisos": list(doc.flags.get("avisos_movimiento") or [])}
