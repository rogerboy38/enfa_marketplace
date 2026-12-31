"""Carrier operation onboarding (/transportista/<slug>/operacion): CSV / Excel templates, upload with validation and
preview, and an all-or-nothing save of vehicles, frequent routes, weekly schedule and coverage.

Upload only parses and validates (nothing is written). Save re-validates everything it receives and writes nothing
if any row has an error. Every endpoint needs the carrier's portal user (System Manager: any carrier).
"""

import base64
import csv
import io
import json
import unicodedata
from datetime import date, datetime, time

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, cstr, flt, get_time

from enfa_marketplace.portal import lanzar_ambiguedad, multi_permitido, partes_del_usuario

PLANTILLA_VERSION = "2026-12-17"
MAX_BYTES = 1024 * 1024
MAX_FILAS = 500
ROL_ADMIN = "System Manager"

COLUMNAS = {
	"rutas": [
		"origen", "destino", "tipo_de_unidad", "capacidad_ton", "ejes", "tarifa_base", "dias_disponibles",
		"disponible_desde", "disponible_hasta", "placas", "marca", "modelo", "notas",
	],
	"horario": ["dia", "apertura", "cierre", "cerrado"],
	"cobertura": ["estado", "ciudad", "notas"],
}
EJEMPLOS = {
	"rutas": [
		["Querétaro, Qro.", "Monterrey, N.L.", "Tortón · 3 ejes", "10", "3", "14500", "L,M,X,J,V", "2026-12-18",
		 "2026-12-31", "ABC-123-D", "International", "4300 Tortón", "Caja seca 53'"],
		["Querétaro, Qro.", "CDMX", "Tortón · 3 ejes", "10", "3", "9000", "L,M,X,J,V", "2026-12-18", "2026-12-31",
		 "ABC-123-D", "International", "4300 Tortón", "Ruta corta"],
	],
	"horario": [
		["Lunes", "08:00", "18:00", "false"],
		["Martes", "08:00", "18:00", "false"],
		["Miércoles", "08:00", "18:00", "false"],
		["Jueves", "08:00", "18:00", "false"],
		["Viernes", "08:00", "18:00", "false"],
		["Sábado", "09:00", "14:00", "false"],
		["Domingo", "", "", "true"],
	],
	"cobertura": [
		["Querétaro", "Querétaro", "Cobertura centro"],
		["Guanajuato", "León", "Cobertura bajío"],
	],
}
ARCHIVOS = {
	"rutas": "rutas_transportista_plantilla.csv",
	"horario": "horario_transportista_plantilla.csv",
	"cobertura": "cobertura_transportista_plantilla.csv",
}
DIAS_CODIGO = "LMXJVSD"  # Lunes .. Domingo
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
VERDADERO = {"true", "1", "si", "sí", "x", "yes", "verdadero", "cerrado"}
FALSO = {"", "false", "0", "no", "falso"}


# --- access -------------------------------------------------------------------------------------------------------


def supplier_del_usuario(slug=None):
	"""The logged-in carrier's Supplier. With a slug it must be one of the user's own carriers (System Manager: any
	slug; an unknown one → DoesNotExistError). A user with Portal User rows on several Suppliers acts for the slug's
	one only when the L3 rule allows it (portal.multi_permitido: its row on that Supplier says Sí, or the row is
	empty and the Supplier allows multi-carrier users); without a slug such a user gets a 403 with a clear message
	(instructions-26123009). Guest → PermissionError."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Inicie sesión como transportista."), frappe.PermissionError)
	slug = cstr(slug or "").strip().lower() or None  # N3: a non-text slug is a wrong slug, not a 500
	if slug:
		from enfa_marketplace.gastos import codificable

		codificable(slug, "slug")  # R2 (instructions-26123103): a lone surrogate in a slug is a 400, not a 500 in MariaDB
	if ROL_ADMIN in frappe.get_roles() and slug:
		supplier = frappe.db.get_value("Supplier", {"custom_slug": slug}, "name")
		if not supplier:
			frappe.throw(_("Transportista no encontrado."), frappe.DoesNotExistError)
		return supplier
	partes = partes_del_usuario("Supplier")
	if not partes:
		frappe.throw(_("Su usuario no está vinculado a un transportista de ENFA."), frappe.PermissionError)
	if not slug:
		if len(partes) > 1:
			lanzar_ambiguedad("Supplier")
		return partes[0]
	objetivo = frappe.db.get_value("Supplier", {"custom_slug": slug}, "name")
	if not objetivo or objetivo not in partes:
		frappe.throw(_("Esta página pertenece a otro transportista."), frappe.PermissionError)
	if len(partes) > 1 and not multi_permitido(objetivo):
		lanzar_ambiguedad("Supplier")
	return objetivo


# --- templates ----------------------------------------------------------------------------------------------------


def csv_texto(tipo, filas):
	buf = io.StringIO()
	writer = csv.writer(buf)
	writer.writerow(COLUMNAS[tipo])
	writer.writerows(filas)
	return buf.getvalue()


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def download_plantilla_transportista(tipo="rutas"):
	"""CSV template with the exact upload columns and example rows. UTF-8 with BOM so Excel shows the accents.
	Signed-in carriers only (instructions-26121704 prefers portal auth over guest)."""
	if ROL_ADMIN not in frappe.get_roles():
		supplier_del_usuario()
	if tipo not in COLUMNAS:
		frappe.throw(_("Plantilla no válida."))
	frappe.local.response.filename = ARCHIVOS[tipo]
	frappe.local.response.filecontent = csv_texto(tipo, EJEMPLOS[tipo]).encode("utf-8-sig")
	frappe.local.response.type = "download"
	frappe.local.response.content_type = "text/csv"  # Frappe appends the charset


@frappe.whitelist(methods=["GET"])
def download_plantilla_rutas_transportista():
	return download_plantilla_transportista("rutas")


@frappe.whitelist(methods=["GET"])
def download_plantilla_horario_transportista():
	return download_plantilla_transportista("horario")


@frappe.whitelist(methods=["GET"])
def download_plantilla_cobertura_transportista():
	return download_plantilla_transportista("cobertura")


# --- parsing ------------------------------------------------------------------------------------------------------


def _clave(texto):
	"""Header / day matching: lowercase, no accents, spaces → underscores."""
	texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
	return "_".join(texto.strip().lower().split())


def _celda(valor):
	if valor is None:
		return ""
	if isinstance(valor, datetime):
		return valor.date().isoformat() if valor.time() == time() else valor.strftime("%Y-%m-%d %H:%M")
	if isinstance(valor, date):
		return valor.isoformat()
	if isinstance(valor, time):
		return valor.strftime("%H:%M")
	if isinstance(valor, float) and valor.is_integer():
		return str(int(valor))
	return str(valor).strip()


def leer_archivo(nombre, contenido):
	"""[header, row, ...] from a .csv (UTF-8, BOM optional; comma or semicolon) or .xlsx (first sheet)."""
	if len(contenido) > MAX_BYTES:
		frappe.throw(_("El archivo supera 1 MB."))
	if (nombre or "").lower().endswith(".xlsx"):
		from openpyxl import load_workbook

		try:
			hoja = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True).worksheets[0]
		except Exception:
			frappe.throw(_("No pudimos leer el archivo de Excel (.xlsx)."))
		return [[_celda(c) for c in fila] for fila in hoja.iter_rows(values_only=True)]
	try:
		texto = contenido.decode("utf-8-sig")
	except UnicodeDecodeError:
		texto = contenido.decode("cp1252")  # CSV saved by Excel on Windows without UTF-8
	try:
		dialecto = csv.Sniffer().sniff(texto.split("\n", 1)[0], delimiters=",;")
	except csv.Error:
		dialecto = csv.excel
	return [[c.strip() for c in fila] for fila in csv.reader(io.StringIO(texto), dialecto)]


def detectar_tipo(encabezado):
	claves = {_clave(c) for c in encabezado}
	if "dia" in claves:
		return "horario"
	if claves & {"origen", "destino", "tipo_de_unidad", "placas"}:
		return "rutas"
	if claves & {"estado", "ciudad"}:
		return "cobertura"
	return None


def a_dicts(tipo, tabla):
	"""Header + rows → (dicts with the template's column names, warnings). Blank rows are skipped; each dict keeps
	its spreadsheet row number in _fila."""
	encabezado = [_clave(c) for c in tabla[0]]
	avisos = [
		_("Columna {0} ignorada.").format(c) for c in tabla[0] if c and _clave(c) not in COLUMNAS[tipo]
	]
	filas = []
	for n, fila in enumerate(tabla[1:], start=2):
		if not any(str(c).strip() for c in fila):
			continue
		d = {col: (fila[i].strip() if i < len(fila) and fila[i] is not None else "") for i, col in enumerate(encabezado)}
		d = {col: d.get(col, "") for col in COLUMNAS[tipo]}
		d["_fila"] = n
		filas.append(d)
	return filas, avisos


# --- validation ---------------------------------------------------------------------------------------------------


def _numero(valor, entero=False):
	valor = str(valor or "").replace("$", "").replace(",", "").strip()
	if not valor:
		return None
	try:
		n = float(valor)
	except ValueError:
		raise ValueError
	if entero and not n.is_integer():
		raise ValueError
	if n < 0:
		raise ValueError
	return int(n) if entero else n


def _fecha(valor):
	valor = str(valor or "").strip()
	if not valor:
		return None
	for formato in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M"):
		try:
			return datetime.strptime(valor, formato).date()
		except ValueError:
			pass
	raise ValueError


def _hora(valor):
	valor = str(valor or "").strip()
	if not valor:
		return None
	for formato in ("%H:%M", "%H:%M:%S"):
		try:
			return datetime.strptime(valor, formato).time()
		except ValueError:
			pass
	raise ValueError


def _dias(valor):
	"""'l, m , x' → 'L,M,X' in week order."""
	codigos = [c.strip().upper() for c in str(valor or "").replace(";", ",").replace(" ", ",").split(",") if c.strip()]
	if any(c not in DIAS_CODIGO for c in codigos):
		raise ValueError
	return ",".join(c for c in DIAS_CODIGO if c in codigos)


def _placas(valor):
	return " ".join(str(valor or "").upper().split())


def validar_rutas(filas, supplier):
	"""Normalized rows + errors / warnings. A row with origen and destino is a route (and its vehicle when placas is
	set); a row without them is a vehicle only and needs placas."""
	errores, avisos, validas = [], [], []
	tipos = set(frappe.get_all("Tipo de Unidad", filters={"activo": 1}, pluck="name"))
	placas_vistas = {}
	for fila in filas:
		n = fila.get("_fila")
		mal = []

		def error(campo, msg):
			mal.append(msg)
			errores.append({"row": n, "field": campo, "message": msg})

		r = {"_fila": n}
		r["origen"] = (fila.get("origen") or "").strip()
		r["destino"] = (fila.get("destino") or "").strip()
		r["tipo_de_unidad"] = (fila.get("tipo_de_unidad") or "").strip()
		r["placas"] = _placas(fila.get("placas"))
		r["marca"] = (fila.get("marca") or "").strip()
		r["modelo"] = (fila.get("modelo") or "").strip()
		r["notas"] = (fila.get("notas") or "").strip()

		if not r["tipo_de_unidad"]:
			error("tipo_de_unidad", _("tipo_de_unidad es obligatorio."))
		elif r["tipo_de_unidad"] not in tipos:
			error("tipo_de_unidad", _("Tipo de unidad «{0}» no existe o no está activo.").format(r["tipo_de_unidad"]))
		if bool(r["origen"]) != bool(r["destino"]):
			error("destino" if r["origen"] else "origen", _("Indique origen y destino, o deje ambos vacíos para registrar solo la unidad."))
		if not r["origen"] and not r["placas"]:
			error("placas", _("Sin origen/destino la fila registra una unidad: indique las placas."))
		for campo, entero in (("capacidad_ton", False), ("ejes", True), ("tarifa_base", False)):
			try:
				r[campo] = _numero(fila.get(campo), entero)
			except ValueError:
				error(campo, _("{0} debe ser un número{1}.").format(campo, _(" entero") if entero else ""))
		try:
			r["dias_disponibles"] = _dias(fila.get("dias_disponibles"))
		except ValueError:
			error("dias_disponibles", _("dias_disponibles solo admite L,M,X,J,V,S,D."))
		for campo in ("disponible_desde", "disponible_hasta"):
			try:
				r[campo] = _fecha(fila.get(campo))
			except ValueError:
				error(campo, _("{0} debe ser una fecha AAAA-MM-DD.").format(campo))
		if r.get("disponible_desde") and r.get("disponible_hasta") and r["disponible_desde"] > r["disponible_hasta"]:
			error("disponible_hasta", _("disponible_desde es posterior a disponible_hasta."))

		if r["placas"]:
			dueno = frappe.db.get_value("Vehicle", r["placas"], "custom_transportista")
			if frappe.db.exists("Vehicle", r["placas"]) and dueno != supplier:
				error("placas", _("Las placas {0} ya están registradas por otro transportista.").format(r["placas"]))
			anterior = placas_vistas.get(r["placas"])
			if anterior and anterior != (r["tipo_de_unidad"], r["marca"], r["modelo"]):
				avisos.append({"row": n, "field": "placas", "message": _("Placas {0} repetidas con otros datos de unidad: se usa la última fila.").format(r["placas"])})
			placas_vistas[r["placas"]] = (r["tipo_de_unidad"], r["marca"], r["modelo"])
		elif r["origen"]:
			avisos.append({"row": n, "field": "placas", "message": _("Ruta sin placas: no se registra vehículo.")})
		if not mal:
			validas.append(r)
	if len(filas) > MAX_FILAS:
		errores.append({"row": None, "field": None, "message": _("Máximo {0} filas por archivo.").format(MAX_FILAS)})
	return validas, errores, avisos


def validar_horario(filas):
	errores, validas, vistos = [], [], set()
	por_clave = {_clave(d): d for d in DIAS}
	for fila in filas:
		n = fila.get("_fila")
		mal = False

		def error(campo, msg):
			nonlocal mal
			mal = True
			errores.append({"row": n, "field": campo, "message": msg})

		dia = por_clave.get(_clave(fila.get("dia")))
		if not dia:
			error("dia", _("Día «{0}» no válido (Lunes a Domingo).").format(fila.get("dia") or ""))
		elif dia in vistos:
			error("dia", _("{0} aparece dos veces.").format(dia))
		cerrado_txt = str(fila.get("cerrado") or "").strip().lower()
		if cerrado_txt not in VERDADERO | FALSO:
			error("cerrado", _("cerrado debe ser true o false."))
		cerrado = cerrado_txt in VERDADERO
		try:
			apertura, cierre = _hora(fila.get("apertura")), _hora(fila.get("cierre"))
		except ValueError:
			error("apertura", _("apertura y cierre deben ser horas HH:MM."))
			apertura = cierre = None
		if not cerrado and not mal:
			if not (apertura and cierre):
				error("apertura", _("Indique apertura y cierre, o marque cerrado."))
			elif apertura >= cierre:
				error("cierre", _("La apertura debe ser antes del cierre."))
		if not mal:
			vistos.add(dia)
			validas.append({
				"_fila": n, "dia": dia, "cerrado": 1 if cerrado else 0,
				"apertura": None if cerrado else apertura.strftime("%H:%M"),
				"cierre": None if cerrado else cierre.strftime("%H:%M"),
			})
	validas.sort(key=lambda r: DIAS.index(r["dia"]))
	return validas, errores, []


def validar_cobertura(filas):
	errores, validas = [], []
	for fila in filas:
		r = {k: (fila.get(k) or "").strip() for k in ("estado", "ciudad", "notas")}
		r["_fila"] = fila.get("_fila")
		if not (r["estado"] or r["ciudad"]):
			errores.append({"row": r["_fila"], "field": "estado", "message": _("Indique estado o ciudad.")})
			continue
		validas.append(r)
	return validas, errores, []


def validar(tipo, filas, supplier):
	if tipo == "rutas":
		return validar_rutas(filas, supplier)
	if tipo == "horario":
		return validar_horario(filas)
	return validar_cobertura(filas)


def _hhmm(valor):
	"""Time field value (str, timedelta or time) → 'HH:MM' for <input type=time>; '' when empty."""
	return get_time(valor).strftime("%H:%M") if valor else ""


def _json(valor):
	return json.loads(valor) if isinstance(valor, str) else (valor or [])


def _salida(filas):
	"""JSON-safe rows for the browser (dates as ISO text)."""
	return [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in f.items()} for f in filas]


# --- endpoints ----------------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def upload_operacion_transportista(slug=None, nombre_archivo=None, contenido_base64=None, tipo=None, filas=None):
	"""Parse and validate a template file (base64 .csv / .xlsx) or JSON rows. Writes nothing."""
	supplier = supplier_del_usuario(slug)
	avisos_columnas = []
	if contenido_base64:
		try:
			contenido = base64.b64decode(contenido_base64, validate=False)
		except Exception:
			frappe.throw(_("Archivo no válido."))
		tabla = leer_archivo(nombre_archivo, contenido)
		if not tabla or not any(tabla[0]):
			frappe.throw(_("El archivo está vacío."))
		tipo = tipo or detectar_tipo(tabla[0])
		if tipo not in COLUMNAS:
			frappe.throw(_("No reconocemos las columnas. Use una de las plantillas."))
		faltan = {"rutas": ["tipo_de_unidad"], "horario": ["dia"], "cobertura": []}[tipo]
		faltan = [c for c in faltan if c not in {_clave(x) for x in tabla[0]}]
		if faltan:
			frappe.throw(_("Faltan columnas: {0}.").format(", ".join(faltan)))
		filas, avisos_columnas = a_dicts(tipo, tabla)
	else:
		if tipo not in COLUMNAS:
			frappe.throw(_("Tipo no válido."))
		filas = [dict(f, _fila=f.get("_fila") or i) for i, f in enumerate(_json(filas), start=1)]

	validas, errores, avisos = validar(tipo, filas, supplier)
	avisos = [{"row": None, "field": None, "message": m} for m in avisos_columnas] + avisos
	return {
		"ok": not errores,
		"tipo": tipo,
		"total_rows": len(filas),
		"valid_rows": len(validas),
		"errors": errores,
		"warnings": avisos,
		"preview": _salida(validas[:5]),
		"rows": _salida(validas),
	}


@frappe.whitelist()
def get_operacion_transportista(slug=None):
	"""What the carrier has saved: route/vehicle rows (template columns), schedule and coverage."""
	supplier = supplier_del_usuario(slug)
	vehiculos = {
		v.name: v
		for v in frappe.get_all(
			"Vehicle",
			filters={"custom_transportista": supplier},
			fields=["name", "custom_tipo_de_unidad", "custom_capacidad_ton", "custom_ejes", "make", "model"],
			order_by="name asc",
		)
	}

	def datos_vehiculo(placas):
		v = vehiculos.get(placas)
		if not v:
			return {"placas": "", "marca": "", "modelo": "", "capacidad_ton": None, "ejes": None}
		return {"placas": v.name, "marca": v.make, "modelo": v.model,
		        "capacidad_ton": v.custom_capacidad_ton or None, "ejes": v.custom_ejes or None}

	filas, usados = [], set()
	for r in frappe.get_all(
		"Ruta Transportista",
		filters={"supplier": supplier},
		fields=["vehiculo", "origen", "destino", "tipo_de_unidad", "tarifa_base", "dias_disponibles",
		        "disponible_desde", "disponible_hasta", "notas"],
		order_by="creation asc",
	):
		placas = r.pop("vehiculo")
		usados.add(placas)
		filas.append({**r, **datos_vehiculo(placas), "tarifa_base": r.tarifa_base or None})
	for placas, v in vehiculos.items():
		if placas not in usados:
			filas.append({"origen": "", "destino": "", "tipo_de_unidad": v.custom_tipo_de_unidad or "",
			              "tarifa_base": None, "dias_disponibles": "", "disponible_desde": None,
			              "disponible_hasta": None, "notas": "", **datos_vehiculo(placas)})
	sup = frappe.get_doc("Supplier", supplier)
	return {
		"supplier": supplier,
		"operacion_cargada": cint(sup.custom_operacion_cargada),
		"rutas": _salida(filas),
		"horario": [
			{"dia": h.dia, "apertura": _hhmm(h.apertura), "cierre": _hhmm(h.cierre), "cerrado": cint(h.cerrado)}
			for h in sup.custom_horario
		],
		"cobertura": [{"estado": c.estado or "", "ciudad": c.ciudad or "", "notas": c.notas or ""} for c in sup.custom_cobertura],
	}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def guardar_operacion_transportista(slug=None, rutas=None, horario=None, cobertura=None):
	"""Save the whole operation. Routes replace the carrier's previous routes; vehicles are created or updated (never
	deleted: trips may reference them); schedule and coverage replace the Supplier tables. Any invalid row → nothing
	is saved and the errors come back per table."""
	supplier = supplier_del_usuario(slug)
	entradas = {"rutas": _json(rutas), "horario": _json(horario), "cobertura": _json(cobertura)}
	resultado, errores = {}, {}
	for tipo, filas in entradas.items():
		filas = [dict(f, _fila=f.get("_fila") or i) for i, f in enumerate(filas, start=1)]
		validas, err, _avisos = validar(tipo, filas, supplier)
		resultado[tipo] = validas
		if err:
			errores[tipo] = err
	if errores:
		return {"ok": False, "errors": errores}

	vehiculos = guardar_vehiculos(supplier, resultado["rutas"])
	frappe.db.delete("Ruta Transportista", {"supplier": supplier})
	n_rutas = 0
	for r in resultado["rutas"]:
		if not r["origen"]:
			continue
		frappe.get_doc({
			"doctype": "Ruta Transportista",
			"supplier": supplier,
			"vehiculo": r["placas"] or None,
			**{k: r.get(k) for k in ("origen", "destino", "tipo_de_unidad", "tarifa_base", "dias_disponibles",
			                         "disponible_desde", "disponible_hasta", "notas")},
		}).insert(ignore_permissions=True)
		n_rutas += 1

	sup = frappe.get_doc("Supplier", supplier)
	sup.set("custom_horario", [{k: h[k] for k in ("dia", "apertura", "cierre", "cerrado")} for h in resultado["horario"]])
	sup.set("custom_cobertura", [{k: c[k] for k in ("estado", "ciudad", "notas")} for c in resultado["cobertura"]])
	sup.custom_operacion_cargada = 1
	sup.custom_plantilla_version = PLANTILLA_VERSION
	sup.flags.ignore_permissions = True
	sup.save()
	return {"ok": True, "vehiculos": vehiculos, "rutas": n_rutas, "horario": len(resultado["horario"]),
	        "cobertura": len(resultado["cobertura"])}


def guardar_vehiculos(supplier, filas):
	"""Create or update one Vehicle per plate (the last row with that plate wins). Returns the count."""
	por_placa = {r["placas"]: r for r in filas if r["placas"]}
	for placas, r in por_placa.items():
		if frappe.db.exists("Vehicle", placas):
			v = frappe.get_doc("Vehicle", placas)
		else:
			v = frappe.new_doc("Vehicle")
			v.update({"license_plate": placas, "last_odometer": 0, "fuel_type": "Diesel", "uom": "Nos"})
		v.update({
			"custom_transportista": supplier,
			"custom_tipo_de_unidad": r["tipo_de_unidad"],
			"make": r["marca"] or v.make or _("Sin especificar"),
			"model": r["modelo"] or v.model or r["tipo_de_unidad"],
			"custom_capacidad_ton": flt(r.get("capacidad_ton")) or None,
			"custom_ejes": cint(r.get("ejes")) or None,
		})
		v.flags.ignore_permissions = True
		v.save()
	return len(por_placa)


# --- public WhatsApp (instructions-26121715) ----------------------------------------------------------------------


def whatsapp_mexico(valor):
	"""A Mexican WhatsApp number as +52 and 10 digits (the form wa.me and api.whatsapp.com expect). Accepts 10 digits,
	52 + 10, or the legacy 521 + 10, with spaces, dashes, dots or parentheses. Empty → None. Anything else throws."""
	import re

	digitos = re.sub(r"[\s\-().+]", "", str(valor or ""))
	if not digitos:
		return None
	if not digitos.isdigit():
		digitos = ""
	elif len(digitos) == 13 and digitos.startswith("521"):
		digitos = digitos[3:]
	elif len(digitos) == 12 and digitos.startswith("52"):
		digitos = digitos[2:]
	if len(digitos) != 10 or digitos[0] in "01":
		frappe.throw(_("WhatsApp no válido: escribe los 10 dígitos de un número de México, por ejemplo 871 205 4358."))
	return "+52" + digitos


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def guardar_whatsapp_publico(slug=None, whatsapp=None):
	"""The carrier (its portal users; System Manager for any slug) sets the WhatsApp number where quote requests
	arrive: Supplier.custom_whatsapp_publico, normalized to +52 and 10 digits; empty clears it (the private
	custom_whatsapp is used then). Every change is audited as a comment on the Supplier (who, when, old → new).
	The widget and /cotizar-flete read it live at quote time (public.whatsapp_destino)."""
	supplier = supplier_del_usuario(slug)
	numero = whatsapp_mexico(whatsapp)
	anterior = frappe.db.get_value("Supplier", supplier, "custom_whatsapp_publico") or None
	cambio = numero != anterior
	if cambio:
		frappe.db.set_value("Supplier", supplier, "custom_whatsapp_publico", numero)
		frappe.get_doc("Supplier", supplier).add_comment(
			"Info",
			_("WhatsApp público para cotizaciones: {0} → {1} (cambiado por {2})").format(
				anterior or "—", numero or "—", frappe.session.user
			),
		)
	privado = frappe.db.get_value("Supplier", supplier, "custom_whatsapp") or None
	return {"ok": True, "whatsapp_publico": numero, "changed": cambio, "en_uso": numero or privado}
