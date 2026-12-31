# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Fletes of the carrier admin workspace, Phase 2B-2 (instructions-26123102): the three buckets (Option C mapping, locked
by the owner), the Kanban moves and the flete detail payload. UI phase only: no new DocType or field; the data is the
2B-1 model (gastos.py, api/cierre.py) and the operational lifecycle of api.transportista.

Buckets (Option C):
- En espera: awarded (cotizacion_aceptada set), estado_operativo Adjudicado, status not Cancelado / Cerrado / Borrador.
  Without a driver the row carries the badge "Esperando conductor"; the move past Adjudicado is blocked only when
  conductores.conductor_requerido says so (ENFA Settings.exigir_conductor on and the trip awarded after the switch-on);
  with the switch off the move goes on and the answer carries the warning sin_conductor (review F4).
- En curso: estado_operativo in the six moving states (En camino a recolección … Descargando), status not Cancelado / Cerrado.
- Terminado: estado_operativo Entregado, or status Cerrado; never Cancelado. Entregado → "cierre pendiente" (evidencias
  and the incidencias answer through api.cierre.cerrar_viaje); Cerrado → closed.
- Excluded: Borrador and Cancelado. An unawarded trip (Abierto, no estado_operativo) stays in Viajes Abiertos.
- Ownership: the carrier's own awarded trips only (Viaje.transportista is fetched from the accepted bid); the detail or
  a move of another carrier's trip → 403, an unknown trip → 404 (api.gastos.viaje_propio).

Kanban: one column per estado_operativo plus a read-only Cerrado column. A drop means a state (the column) or a bucket
(En curso → the first moving state, Terminado → Entregado); the server moves forward only (api.transportista
.avanzar_estado_operativo): an earlier state is transicion_invalida, the one way back being an approved Solicitud
Correccion Estado Viaje (Desk, Transportista Admin or staff); Cerrado is never a drop target (cierre_requerido: the
closing flow of the detail); a Cerrado or Cancelado trip does not move (viaje_final). A drop on Entregado for a trip
without evidencias is allowed and leaves it in "cierre pendiente", never Cerrado.

A trip saved before the operational state existed (estado_operativo empty) is placed by its tracking status: Asignado →
En espera, En Transito → En curso, Entregado / Cerrado → Terminado (TEST has none; enfa-fresh neither)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, formatdate, get_datetime

from enfa_marketplace import conductores, gastos
from enfa_marketplace.api.transportista import ErrorEstado

ESTADO_ADJUDICADO = conductores.ESTADO_ADJUDICADO
ESTADO_ENTREGADO = "Entregado"
STATUS_CERRADO, STATUS_CANCELADO, STATUS_BORRADOR = "Cerrado", "Cancelado", "Borrador"
EXCLUIDOS = (STATUS_BORRADOR, STATUS_CANCELADO)
FINALES = (STATUS_CERRADO, STATUS_CANCELADO)
ESPERA, CURSO, TERMINADO = "espera", "curso", "terminado"
BUCKETS = (ESPERA, CURSO, TERMINADO)
ETIQUETAS_BUCKET = {ESPERA: "En espera", CURSO: "En curso", TERMINADO: "Terminado"}
CERRAR_PENDIENTE, CERRADO = "cerrar_pendiente", "cerrado"
ETIQUETAS_SUB = {CERRAR_PENDIENTE: "Cierre pendiente", CERRADO: "Cerrado"}
BADGE_ESPERANDO_CONDUCTOR = "Esperando conductor"
ERROR_CIERRE_REQUERIDO = "cierre_requerido"
ERROR_VIAJE_FINAL = "viaje_final"
ORIGEN_PANEL = "Panel del transportista"
MAX_FLETES = 300  # rows per carrier in the lists (newest first); the limit is reported in the payload
LEGACY_POR_STATUS = {"Asignado": ESPERA, "En Transito": CURSO, ESTADO_ENTREGADO: TERMINADO, STATUS_CERRADO: TERMINADO}
CAMPOS_LISTA = (
	"name", "origen", "destino", "fecha", "status", "estado_operativo", "conductor", "vehiculo", "caja",
	"cotizacion_aceptada", "fecha_entrega", "fecha_cierre", "hubo_incidencias", "modified",
)  # never tarifa, comision_monto or precio_cliente: the lists carry no money


# --- classification ----------------------------------------------------------------------------------------------------


def estados_operativos():
	"""estado_operativo options in lifecycle order (the order lives only in the Viaje DocType)."""
	return [e for e in (frappe.get_meta("Viaje").get_field("estado_operativo").options or "").split("\n") if e]


def estados_en_curso(estados=None):
	estados = estados or estados_operativos()
	return tuple(estados[1:-1])


def bucket(status, estado_operativo, adjudicado=True, estados=None):
	"""The bucket of a trip, or None when it belongs to none (Borrador, Cancelado, unawarded)."""
	if status in EXCLUIDOS or not adjudicado:
		return None
	if status == STATUS_CERRADO:
		return TERMINADO
	estados = estados or estados_operativos()
	if estado_operativo == estados[-1]:
		return TERMINADO
	if estado_operativo in estados[1:-1]:
		return CURSO
	if estado_operativo == estados[0]:
		return ESPERA
	return LEGACY_POR_STATUS.get(status)


def sub_estado(status, b):
	"""Terminado splits in two: Cerrado, or Entregado with the closing still pending."""
	if b != TERMINADO:
		return None
	return CERRADO if status == STATUS_CERRADO else CERRAR_PENDIENTE


def estado_mostrado(status, estado_operativo, estados):
	"""The state label of a row: the operational state, else (legacy rows) Adjudicado for Asignado or the status."""
	if estado_operativo in estados:
		return estado_operativo
	return estados[0] if status == "Asignado" else status


def siguientes(status, estado_operativo, estados):
	"""The forward states a carrier may still choose (empty on a final trip)."""
	if status in FINALES:
		return []
	if estado_operativo in estados:
		return estados[estados.index(estado_operativo) + 1 :]
	return estados[1:] if status in ("Asignado", "En Transito") else []


def requiere_conductor(conductor, adjudicado_en, desde):
	"""The list-side twin of conductores.conductor_requerido: the setting is on (desde), the trip has no driver and
	its award row is at or after the switch-on."""
	if conductor or not desde or not adjudicado_en:
		return False
	return get_datetime(adjudicado_en) >= get_datetime(desde)


def _conteo_evidencias(nombres):
	"""Evidencia rows per trip, counted here (Frappe 16 refuses SQL functions as strings in `fields`)."""
	if not nombres:
		return {}
	salida = {}
	for f in frappe.get_all(
		"Documento Viaje", filters={"parenttype": "Viaje", "parent": ["in", nombres], "tipo": "Evidencia"}, fields=["parent"]
	):
		salida[f.parent] = salida.get(f.parent, 0) + 1
	return salida


def _fechas_adjudicacion(nombres):
	"""First Adjudicado row of each trip's bitácora (the award time, conductores.fecha_adjudicacion)."""
	if not nombres:
		return {}
	filas = frappe.get_all(
		"Viaje Estado Log",
		filters={"parenttype": "Viaje", "parent": ["in", nombres], "estado_nuevo": ESTADO_ADJUDICADO},
		fields=["parent", "fecha"],
		order_by="idx asc",
	)
	salida = {}
	for f in filas:
		salida.setdefault(f.parent, f.fecha)
	return salida


def _nombres_conductor(ids):
	if not ids:
		return {}
	return {d.name: d.full_name for d in frappe.get_all("Driver", filters={"name": ["in", list(ids)]}, fields=["name", "full_name"])}


def clasificar(v, estados, evidencias=0, adjudicado_en=None, nombres_conductor=None, desde=None, sin_bucket=False):
	"""One list row from a Viaje dict (CAMPOS_LISTA) or document: bucket, sub-state, badges and the forward states.
	None for a trip outside every bucket (Borrador, Cancelado, unawarded) unless `sin_bucket`: the detail of a cancelled
	trip still needs Origen, Destino and Fecha (review F1 of PR #22, instructions-26123103); its row has bucket None."""
	b = bucket(v.status, v.estado_operativo, bool(v.cotizacion_aceptada), estados)
	if not b and not sin_bucket:
		return None
	sub = sub_estado(v.status, b) if b else None
	nombres_conductor = nombres_conductor if nombres_conductor is not None else _nombres_conductor({v.conductor} if v.conductor else set())
	final = v.status in FINALES
	return frappe._dict(
		viaje=v.name,
		origen=v.origen,
		destino=v.destino,
		fecha=str(v.fecha) if v.fecha else None,
		fecha_txt=formatdate(v.fecha) if v.fecha else "",
		status=v.status,
		estado_operativo=estado_mostrado(v.status, v.estado_operativo, estados),
		bucket=b,
		bucket_etiqueta=_(ETIQUETAS_BUCKET[b]) if b else None,
		sub_estado=sub,
		sub_estado_etiqueta=_(ETIQUETAS_SUB[sub]) if sub else None,
		siguientes=siguientes(v.status, v.estado_operativo, estados),
		conductor=v.conductor or None,
		conductor_nombre=nombres_conductor.get(v.conductor) if v.conductor else None,
		vehiculo=v.vehiculo or None,
		caja=v.get("caja") or None,
		esperando_conductor=b == ESPERA and not v.conductor,
		badge=_(BADGE_ESPERANDO_CONDUCTOR) if (b == ESPERA and not v.conductor) else None,
		conductor_requerido=requiere_conductor(v.conductor, adjudicado_en, desde),
		evidencias=cint(evidencias),
		fecha_entrega=str(v.fecha_entrega) if v.get("fecha_entrega") else None,
		fecha_cierre=str(v.fecha_cierre) if v.get("fecha_cierre") else None,
		hubo_incidencias=v.get("hubo_incidencias") or None,
		final=final,
		editable=not final,
		cerrable=v.status == ESTADO_ENTREGADO and cint(evidencias) > 0,
	)


def fila_de(doc, sin_bucket=False):
	"""The list row of one Viaje document (after a move or a close); `sin_bucket` for the detail, a cancelled trip too."""
	estados = doc.estados_operativos()
	evidencias = sum(1 for d in (doc.get("documentos") or []) if d.tipo == "Evidencia")
	return clasificar(doc, estados, evidencias, conductores.fecha_adjudicacion(doc), None, conductores.exigencia_desde(), sin_bucket=sin_bucket)


def filas(supplier):
	"""The carrier's awarded trips that belong to a bucket, newest first (MAX_FLETES at most), classified."""
	if not supplier:
		return []
	estados = estados_operativos()
	viajes = frappe.get_all(
		"Viaje",
		filters={"transportista": supplier, "cotizacion_aceptada": ["is", "set"], "status": ["not in", list(EXCLUIDOS)]},
		fields=list(CAMPOS_LISTA),
		order_by="fecha desc, creation desc",
		limit=MAX_FLETES,
	)
	nombres = [v.name for v in viajes]
	evidencias = _conteo_evidencias(nombres)
	adjudicaciones = _fechas_adjudicacion(nombres)
	nombres_conductor = _nombres_conductor({v.conductor for v in viajes if v.conductor})
	desde = conductores.exigencia_desde()
	salida = []
	for v in viajes:
		fila = clasificar(v, estados, evidencias.get(v.name, 0), adjudicaciones.get(v.name), nombres_conductor, desde)
		if fila:
			salida.append(fila)
	return salida


def buckets(filas_clasificadas):
	salida = {b: [] for b in BUCKETS}
	for f in filas_clasificadas:
		salida[f.bucket].append(f)
	return salida


def columnas_kanban(estados=None):
	"""The Kanban columns: every operational state in order, then Cerrado (cards only, never a drop target)."""
	estados = estados or estados_operativos()
	columnas = []
	for e in estados:
		columnas.append({"estado": e, "titulo": e, "bucket": bucket("Asignado", e, True, estados), "destino": True})
	columnas.append({"estado": STATUS_CERRADO, "titulo": _(STATUS_CERRADO), "bucket": TERMINADO, "destino": False})
	return columnas


def resumen(supplier):
	"""Everything the lists and the Kanban need, for one carrier."""
	estados = estados_operativos()
	todas = filas(supplier)
	por_bucket = buckets(todas)
	return {
		"supplier": supplier,
		"filas": todas,
		"buckets": por_bucket,
		"conteos": {b: len(por_bucket[b]) for b in BUCKETS},
		"orden": list(BUCKETS),
		"etiquetas": {b: _(ETIQUETAS_BUCKET[b]) for b in BUCKETS},
		"sub_etiquetas": {s: _(e) for s, e in ETIQUETAS_SUB.items()},
		"estados": estados,
		"en_curso": list(estados_en_curso(estados)),
		"columnas": columnas_kanban(estados),
		"conductor_exigido": bool(conductores.exigencia_desde()),
		"badge_conductor": _(BADGE_ESPERANDO_CONDUCTOR),
		"maximo": MAX_FLETES,
		"truncado": len(todas) >= MAX_FLETES,
	}


# --- Kanban moves ---------------------------------------------------------------------------------------------------------


def estado_destino(destino, estados):
	"""The estado_operativo a Kanban drop means: a state name (the column), or a bucket (curso → the first moving
	state, terminado → Entregado, espera → Adjudicado). Cerrado is never a target: the closing flow is the only way."""
	if destino in estados:
		return destino
	if destino == CURSO:
		return estados[1]
	if destino == TERMINADO:
		return estados[-1]
	if destino == ESPERA:
		return estados[0]
	if destino in (STATUS_CERRADO, CERRADO):
		raise ErrorEstado(ERROR_CIERRE_REQUERIDO, estado_solicitado=STATUS_CERRADO)
	raise ErrorEstado("estado_invalido", estado=destino, estados=estados)


def mensaje_error(datos):
	"""A Spanish sentence for each error code of a move, for the Kanban toast."""
	codigo = datos.get("error")
	if codigo == "transicion_invalida":
		return _("El estado operativo solo avanza: no se puede pasar de «{0}» a «{1}». Para regresarlo, un Transportista Admin solicita una corrección (Solicitud Corrección Estado Viaje).").format(
			datos.get("estado_actual") or "—", datos.get("estado_solicitado") or "—"
		)
	if codigo == conductores.ERROR_CONDUCTOR_REQUERIDO:
		return conductores.mensaje_conductor_requerido()
	if codigo == ERROR_CIERRE_REQUERIDO:
		return _("Cerrado no se arrastra: cierra el viaje desde su detalle (evidencias e incidencias).")
	if codigo == ERROR_VIAJE_FINAL:
		return _("El viaje está {0}: ya no se mueve.").format(_(datos.get("status") or "").lower() or "—")
	if codigo == "estado_invalido":
		return _("Estado operativo no válido: {0}.").format(datos.get("estado") or "—")
	return _("No se pudo mover el viaje.")


# --- flete detail ---------------------------------------------------------------------------------------------------------


def costo(rent):
	"""Costo of the flete = the trip's variable costs plus the prorated fixed costs; None (the "sin gastos" state) until
	a per-trip row above zero is captured (D3). Fixed costs alone are not a capture (review F2 of PR #22, instructions-
	26123103: with nothing to prorate they showed $0.00, a fake number); never a platform baseline."""
	if not rent.get("capturado"):
		return {"total": None, "sin_gastos": True, "variable": flt(rent.get("variable")), "fijo_prorrateado": rent.get("fijo_prorrateado"),
		        "base_prorrateo": rent.get("base_prorrateo"), "nota_prorrateo": rent.get("nota_prorrateo"), "dias": rent.get("dias")}
	fijo = rent.get("fijo_prorrateado")
	return {
		"total": flt(flt(rent.get("variable")) + flt(fijo or 0), 2),
		"sin_gastos": False,
		"variable": flt(rent.get("variable")),
		"fijo_prorrateado": fijo,
		"base_prorrateo": rent.get("base_prorrateo"),
		"nota_prorrateo": rent.get("nota_prorrateo"),
		"dias": rent.get("dias"),
		"fijos_mensuales": rent.get("fijos_mensuales"),
		"km_por_dia": rent.get("km_por_dia"),
		"km_por_dia_fuente": rent.get("km_por_dia_fuente"),
	}


def ingreso(rent):
	"""Ingreso por viaje, the net (Ruling 1); tarifa and comision_monto only while the platform shows the fee to
	carriers (they are in rent["ingreso_detalle"] only then: gastos.ingreso_transportista)."""
	det = rent.get("ingreso_detalle") or {}
	salida = {"etiqueta": rent.get("ingreso_etiqueta") or gastos.ETIQUETA_INGRESO, "monto": rent.get("ingreso"),
	          "mostrar_comision": bool(det.get("mostrar_comision")), "base": det.get("base")}
	if det.get("mostrar_comision") and "tarifa" in det:
		salida["tarifa"] = det.get("tarifa")
		salida["comision_monto"] = det.get("comision_monto")
	return salida


def _fecha_txt(valor):
	return str(valor)[:16] if valor else None


def detalle(doc, supplier, user=None):
	"""The flete detail (owner sketch): header, Operador, Tracto, Caja, the two operational date-times with their source
	(Carta Porte fallback), Costo, Ingreso por viaje, Rentabilidad, the closing block and the move rules. Documents,
	cost rows, the drivers and the catalogues are added by api.fletes (they live in their own modules)."""
	estados = doc.estados_operativos()
	fila = fila_de(doc, sin_bucket=True)  # a cancelled trip has no bucket but still its Origen, Destino and Fecha (F1)
	rent = gastos.rentabilidad(doc, supplier, user)
	fechas = gastos.fechas_operativas(doc)
	evidencias = sum(1 for d in (doc.get("documentos") or []) if d.tipo == "Evidencia")
	final = doc.status in FINALES
	return {
		**fila,
		"viaje": doc.name,
		"status": doc.status,
		"estado_operativo": estado_mostrado(doc.status, doc.estado_operativo, estados),
		"estados": estados,
		"siguientes": siguientes(doc.status, doc.estado_operativo, estados),
		"bucket": fila.bucket,
		"final": final,
		"editable": not final,
		"cerrable": doc.status == ESTADO_ENTREGADO and evidencias > 0,
		"entregado": doc.status == ESTADO_ENTREGADO,
		"evidencias": evidencias,
		"operador": {"conductor": doc.conductor or None, "nombre": conductores.nombre_conductor(doc.conductor) if doc.conductor else None},
		"tracto": doc.vehiculo or None,
		"caja": doc.get("caja") or None,
		"fechas": {
			"carga": _fecha_txt(fechas["carga"]),
			"descarga": _fecha_txt(fechas["descarga"]),
			"fuente": fechas["fuente"],
			"carga_propia": _fecha_txt(doc.get("fecha_carga_hora")),
			"descarga_propia": _fecha_txt(doc.get("fecha_descarga_hora")),
		},
		"costo": costo(rent),
		"ingreso": ingreso(rent),
		"rentabilidad": rent.get("rentabilidad"),
		"cierre": {
			"hubo_incidencias": doc.get("hubo_incidencias") or None,
			"incidencia_tipo": doc.get("incidencia_tipo") or None,
			"incidencia_rechazo_tipo": doc.get("incidencia_rechazo_tipo") or None,
			"incidencia_detalle": doc.get("incidencia_detalle") or None,
			"incidencia_comentario": doc.get("incidencia_comentario") or None,
			"fecha_cierre": str(doc.fecha_cierre) if doc.get("fecha_cierre") else None,
			"cerrado_por_transportista": bool(doc.get("cerrado_por_transportista_en")),
			"cerrado_por_staff": bool(doc.get("cerrado_por")) and not doc.get("cerrado_por_transportista_en") and doc.status == STATUS_CERRADO,
		},
		"conductor_requerido": conductores.conductor_requerido(doc),
		"conductor_exigido": bool(conductores.exigencia_desde()),
		"avisos": conductores.aviso_sin_conductor(doc, estados[1]) if (not final and doc.status != ESTADO_ENTREGADO) else [],
	}
