import frappe
from frappe.utils import flt

# Cost build-up per Tipo de Unidad (instructions-26122007). Hugh's baselines scaled by unit class, so every unit has a
# cost profile (rates.resolver_tarifas needs rendimiento_km_l) and the ENFA Settings defaults are only the fallback for
# a unit nobody configured. Staff tune the values in the desk afterwards.
#   precio_diesel 26.50 MXN/L (market reference, Dec 2026); rendimiento km/L, tyres and maintenance MXN/km by class;
#   the operator is paid per day (operador_dia), so operador_km and otros_variables_km are 0;
#   costo_fijo_unidad_dia = insurance, depreciation, financing, GPS, plates per day; horas_carga_descarga → dias_maniobra.
# Resulting Cv (diesel / rendimiento + tyres + maintenance): Tortón 8.97, Tráiler 53' 13.79, Full 17.62, Camioneta 1 t 3.64.
PRECIO_DIESEL = 26.5
CAMPOS = (
	"capacidad_ton",
	"ejes",
	"factor_casetas",
	"rendimiento_km_l",
	"llantas_km",
	"mantenimiento_km",
	"operador_dia",
	"costo_fijo_unidad_dia",
	"horas_carga_descarga",
)
PERFILES = {
	"Camioneta · 1 ton": (1, 2, 1.0, 9.0, 0.3, 0.4, 800, 900, 2),
	"Camioneta · 2.5 ton": (2.5, 2, 1.0, 7.0, 0.4, 0.5, 800, 1000, 2),
	"Camioneta · 3.5 ton": (3.5, 2, 1.0, 6.0, 0.5, 0.6, 800, 1200, 2),
	"Rabón · 2 ejes": (6, 2, 1.2, 4.8, 0.7, 0.8, 800, 1400, 3),
	"Camión · 7 ton": (7, 2, 1.5, 4.5, 0.8, 0.9, 850, 1600, 3),
	"Tortón · 3 ejes": (10, 3, 1.8, 3.5, 0.7, 0.7, 900, 2000, 4),
	"Contenedor · chasis + caja": (25, 5, 2.5, 2.6, 1.6, 1.6, 1000, 2800, 4),
	"Plataforma · 48 pies": (30, 5, 2.5, 2.7, 1.6, 1.6, 1000, 2700, 4),
	"Tráiler · caja seca 53 pies": (30, 5, 2.5, 2.6, 1.8, 1.8, 1000, 2800, 4),
	"Thermo · 53 pies": (30, 5, 2.5, 2.4, 1.8, 2.2, 1000, 3300, 4),
	"Full · doble remolque": (60, 9, 3.5, 2.1, 2.5, 2.5, 1000, 3500, 4),
}
# a unit whose profile is one of these earlier seeds is ours to replace; anything else was captured by staff
SEMILLA_TORTON = (24.5, 2.5)  # spec worked example (precio_diesel, rendimiento_km_l)

# ENFA Settings: conservative fallbacks replace the Tortón-level seeds of costos_baseline_cotizacion; a value staff
# changed is kept. dias_regreso_minimo is new: the return leg counts at least half a day (see Cotizacion Flete).
AJUSTES = (
	("costo_por_km_default", 12.0, (0, 13.3)),
	("costo_fijo_dia_default", 2500.0, (0, 2883.33)),
	("dias_regreso_minimo", 0.5, None),
)


def execute():
	for nombre, valores in PERFILES.items():
		perfil = dict(zip(CAMPOS, valores))
		costos = {
			"precio_diesel": PRECIO_DIESEL,
			"rendimiento_km_l": perfil["rendimiento_km_l"],
			"llantas_km": perfil["llantas_km"],
			"mantenimiento_km": perfil["mantenimiento_km"],
			"operador_km": 0,
			"otros_variables_km": 0,
			"operador_dia": perfil["operador_dia"],
			"costo_fijo_unidad_dia": perfil["costo_fijo_unidad_dia"],
			"horas_carga_descarga": perfil["horas_carga_descarga"],
		}
		if frappe.db.exists("Tipo de Unidad", nombre):
			doc = frappe.get_doc("Tipo de Unidad", nombre)
			sin_perfil = not flt(doc.rendimiento_km_l)
			semilla = (flt(doc.precio_diesel), flt(doc.rendimiento_km_l)) == SEMILLA_TORTON
			if not (sin_perfil or semilla):
				continue  # a profile captured by staff
			doc.update(costos)
		else:
			# fresh site: the catalog is not seeded anywhere else
			doc = frappe.get_doc(
				{
					"doctype": "Tipo de Unidad",
					"tipo_de_unidad": nombre,
					"activo": 1,
					"capacidad_ton": perfil["capacidad_ton"],
					"ejes": perfil["ejes"],
					"factor_casetas": perfil["factor_casetas"],
					"margen_default": 25,
					"dias_operativos_mes": 24,
					"horas_operacion_dia": 10,
					"velocidad_promedio_kmh": 60,
					**costos,
				}
			)
		doc.flags.ignore_permissions = True
		doc.save()  # validate() computes costo_km_variable from the components

	for campo, valor, reemplazables in AJUSTES:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if reemplazables is None:
			if actual in (None, ""):
				frappe.db.set_single_value("ENFA Settings", campo, valor)
		elif flt(actual) in reemplazables:
			frappe.db.set_single_value("ENFA Settings", campo, valor)
