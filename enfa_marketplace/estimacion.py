"""Instant price estimate for a customer trip request (origin, destination, unit type).

Route: Google Routes API (distance, duration, car tolls) when ENFA Settings has a key; otherwise OpenStreetMap
(Nominatim geocoding + OSRM routing): distance and duration only, no tolls, test use only. Routes are cached per
origen → destino (ruta_cache_dias) so repeated quotes of the same pair are not billed to Google again.
Price: the Cotizacion Flete engine (cost profiles, risk, margin) run on an unsaved quote.
"""

import hashlib
import unicodedata

import frappe
import requests
from frappe import _
from frappe.utils import cint, cstr, flt

from enfa_marketplace.portal import require_party

ROUTES_API = "https://routes.googleapis.com/directions/v2:computeRoutes"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OSRM = "https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"
USER_AGENT = "enfa-marketplace/0.3 (freight quote estimator)"
CACHE_SECONDS = 3600
# (connect, read) seconds. Short: the browser preview and the WhatsApp quote must stay responsive (a trip's own
# estimate runs in a background job). The short connect timeout matters on hosts without IPv6 routing: requests
# tries the IPv6 address first and only falls back to IPv4 after the connect timeout (3 calls per OSM quote).
HTTP_TIMEOUT = (2, 8)
# Route cache (instructions-26122008): the same origen → destino is not billed to Google Routes again for
# ENFA Settings.ruta_cache_dias days (0 = no cache). Entries live per provider, and OpenStreetMap routes (no tolls,
# test use) a day at most, so a Google key added later is never shadowed by a stale OSM entry.
PREFIJO_CACHE_RUTA = "enfa_ruta:"
RUTA_CACHE_DIAS_DEFAULT = 30
OSM_CACHE_SEGUNDOS = 86400


def _ruta_google(origen, destino, api_key):
	response = requests.post(
		ROUTES_API,
		headers={
			"X-Goog-Api-Key": api_key,
			"X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.travelAdvisory.tollInfo",
		},
		json={
			"origin": {"address": origen},
			"destination": {"address": destino},
			"travelMode": "DRIVE",
			"extraComputations": ["TOLLS"],
			"languageCode": "es-MX",
			"regionCode": "MX",
		},
		timeout=HTTP_TIMEOUT,
	)
	response.raise_for_status()
	route = (response.json().get("routes") or [None])[0]
	if not route:
		return None
	precios = (route.get("travelAdvisory") or {}).get("tollInfo", {}).get("estimatedPrice") or []
	mxn = next((p for p in precios if p.get("currencyCode") == "MXN"), precios[0] if precios else None)
	return frappe._dict(
		distancia_km=flt(route.get("distanceMeters")) / 1000,
		duracion_horas=flt(str(route.get("duration", "0s")).rstrip("s")) / 3600,
		casetas_api=flt(mxn.get("units")) + flt(mxn.get("nanos")) / 1e9 if mxn else 0,
		incluye_casetas=True,
		fuente="Google Maps",
	)


def _geocodificar(lugar):
	response = requests.get(
		NOMINATIM,
		params={"q": lugar, "format": "json", "limit": 1, "countrycodes": "mx"},
		headers={"User-Agent": USER_AGENT},
		timeout=HTTP_TIMEOUT,
	)
	response.raise_for_status()
	data = response.json()
	return (flt(data[0]["lat"]), flt(data[0]["lon"])) if data else None


def _ruta_osm(origen, destino):
	a, b = _geocodificar(origen), _geocodificar(destino)
	if not a or not b:
		return None
	response = requests.get(
		OSRM.format(lat1=a[0], lon1=a[1], lat2=b[0], lon2=b[1]),
		params={"overview": "false"},
		headers={"User-Agent": USER_AGENT},
		timeout=HTTP_TIMEOUT,
	)
	response.raise_for_status()
	route = (response.json().get("routes") or [None])[0]
	if not route:
		return None
	return frappe._dict(
		distancia_km=flt(route["distance"]) / 1000,
		duracion_horas=flt(route["duration"]) / 3600,
		casetas_api=0,
		incluye_casetas=False,
		fuente="OpenStreetMap (sin casetas)",
	)


def google_api_key():
	return frappe.get_single("ENFA Settings").get_password("google_maps_api_key", raise_exception=False)


def dias_cache_ruta():
	"""ENFA Settings.ruta_cache_dias from the raw Singles row (an unset Int reads as 0 through get_single_value, and
	0 means "no cache"); 30 until the patch or staff set it."""
	valor = frappe.db.get_value(
		"Singles", {"doctype": "ENFA Settings", "field": "ruta_cache_dias"}, "value", order_by=None
	)
	return RUTA_CACHE_DIAS_DEFAULT if valor in (None, "") else cint(valor)


def _normalizar_lugar(texto):
	"""Case, accents and spacing do not make another place: "Querétaro,  Qro." and "queretaro, qro." share a route."""
	sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", cstr(texto)) if not unicodedata.combining(c))
	return " ".join(sin_acentos.casefold().split())


def llave_cache_ruta(proveedor, origen, destino):
	par = f"{_normalizar_lugar(origen)}|{_normalizar_lugar(destino)}"
	return f"{PREFIJO_CACHE_RUTA}{proveedor}:{hashlib.sha1(par.encode()).hexdigest()}"


def _ruta_con_cache(proveedor, origen, destino, segundos, calcular):
	"""A hit returns the stored route without calling the provider; a miss calls it and stores the result only when
	there is one: None and exceptions are never cached, so ruta_no_encontrada / ruta_demorada / ruta_no_configurada
	behave as before."""
	if segundos <= 0:
		return calcular()
	llave = llave_cache_ruta(proveedor, origen, destino)
	guardada = frappe.cache.get_value(llave, expires=True)
	if guardada:
		frappe.logger("enfa_marketplace").info(f"ruta en caché ({proveedor}): {origen} → {destino}")
		return frappe._dict(guardada)
	ruta = calcular()
	if ruta:
		frappe.cache.set_value(llave, dict(ruta), expires_in_sec=segundos)
		frappe.logger("enfa_marketplace").info(f"ruta consultada ({proveedor}), en caché {segundos} s: {origen} → {destino}")
	return ruta


def ruta_google(origen, destino, api_key):
	"""Google Routes through the route cache; the desk button (Cotizacion Flete.calcular_ruta) shares it."""
	segundos = dias_cache_ruta() * 86400
	return _ruta_con_cache("google", origen, destino, segundos, lambda: _ruta_google(origen, destino, api_key))


def calcular_ruta(origen, destino):
	"""Route from Google (with tolls) or, without a key, OpenStreetMap, through the route cache. None = route not
	found; network errors and timeouts raise requests.RequestException (the WhatsApp channel tells them apart)."""
	api_key = google_api_key()
	if api_key:
		return ruta_google(origen, destino, api_key)
	segundos = min(dias_cache_ruta() * 86400, OSM_CACHE_SEGUNDOS)
	return _ruta_con_cache("osm", origen, destino, segundos, lambda: _ruta_osm(origen, destino))


def estimar_ruta(origen, destino):
	try:
		return calcular_ruta(origen, destino)
	except requests.RequestException:
		frappe.log_error(title="ENFA estimar_ruta", message=frappe.get_traceback())
		return None


def calcular_estimado(origen, destino, tipo_de_unidad, cliente=None, solo_cache=False):
	"""Route + Cotizacion Flete engine on an unsaved quote. Cached per (origen, destino, unidad) for an hour.
	solo_cache=True never calls the routing services (used inside a save transaction)."""
	origen, destino = (origen or "").strip(), (destino or "").strip()
	if not (origen and destino and tipo_de_unidad):
		return None
	llave = "enfa_estimado:" + hashlib.sha1(
		"|".join([origen.casefold(), destino.casefold(), tipo_de_unidad]).encode()
	).hexdigest()
	cached = frappe.cache.get_value(llave)
	if cached:
		return frappe._dict(cached)
	if solo_cache:
		return None

	ruta = estimar_ruta(origen, destino)
	if not ruta or not ruta.distancia_km:
		return None

	cf = frappe.new_doc("Cotizacion Flete")
	cf.update(
		{
			"cliente": cliente,
			"origen": origen,
			"destino": destino,
			"tipo_de_unidad": tipo_de_unidad,
			"distancia_km": ruta.distancia_km,
			"duracion_horas": ruta.duracion_horas,
			"casetas_ida_api": ruta.casetas_api,
			"company": frappe.db.get_single_value("Global Defaults", "default_company"),
		}
	)
	mute = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # no "missing overhead profile" alerts on the customer's screen
	try:
		cf.set_valores_tipo_de_unidad()
		cf.set_tarifas()
		cf.casetas_ida = flt(cf.casetas_ida_api) * flt(cf.factor_casetas or 1)
		cf.calcular()
	finally:
		frappe.flags.mute_messages = mute

	resultado = {
		"distancia_km": round(ruta.distancia_km, 1),
		"duracion_horas": round(ruta.duracion_horas, 1),
		"casetas": round(flt(cf.casetas_ida), 2),
		"casetas_api": round(flt(ruta.casetas_api), 2),
		"incluye_casetas": ruta.incluye_casetas,
		"fuente": ruta.fuente,
		"costo_total": round(flt(cf.costo_total), 2),
		"precio_estimado": round(flt(cf.precio_sugerido), 2),
		"moneda": cf.moneda or "MXN",
	}
	frappe.cache.set_value(llave, resultado, expires_in_sec=CACHE_SECONDS)
	return frappe._dict(resultado)


@frappe.whitelist()
def estimar_precio(origen, destino, tipo_de_unidad):
	"""Customer portal: estimated price shown while filling Solicitar Viaje (never trusted on submit)."""
	cliente = require_party("Customer")
	if not frappe.db.exists("Tipo de Unidad", {"name": tipo_de_unidad, "activo": 1}):
		frappe.throw(_("Tipo de Unidad no válido."))
	estimado = calcular_estimado(origen, destino, tipo_de_unidad, cliente)
	if not estimado:
		return {"ok": False, "mensaje": _("No pudimos calcular la ruta. ENFA le enviará el precio.")}
	estimado = dict(estimado)
	estimado.pop("costo_total", None)  # internal cost stays internal
	return {"ok": True, **estimado}


def estimar_viaje(viaje):
	"""Background job: estimate for a portal trip saved before its route was cached. Never inside the save
	transaction, so slow routing services cannot hold the naming-series lock or fail the customer's request."""
	doc = frappe.get_doc("Viaje", viaje)
	if doc.precio_estimado:
		return
	estimado = calcular_estimado(doc.origen, doc.destino, doc.tipo_de_unidad, doc.cliente)
	if not estimado:
		return
	valores = {"precio_estimado": estimado.precio_estimado, "fuente_estimado": estimado.fuente}
	if not doc.distancia_km:
		valores["distancia_km"] = estimado.distancia_km
	doc.db_set(valores)
	if doc.transportista_slug and not doc.cotizacion_flete:
		from enfa_marketplace.api.public import cotizacion_publica

		cotizacion_publica(doc)
