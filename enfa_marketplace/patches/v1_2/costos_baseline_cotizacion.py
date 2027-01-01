import frappe
from frappe.utils import flt

# Baseline costs (instructions-26122006) taken from the working quote CPQ-2026-00031 (Tortón · 3 ejes, enfa-test).
# A unit without a diesel profile (rendimiento_km_l empty) has no rates of its own (rates.resolver_tarifas → None),
# so Cotizacion Flete falls back to these ENFA Settings defaults; at 0 the quote priced at 0 and the WhatsApp
# channel answered sin_perfil_costos for Full · doble remolque and Plataforma · 48 pies.
COSTO_KM_DEFAULT = 13.3  # MXN/km: Cv of CPQ-2026-00031
COSTO_DIA_FIJO_DEFAULT = 2883.33  # MXN/día: Cf of CPQ-2026-00031 = operador 800 + fijo de la unidad 1500 + overhead 583.33
# the same Cf expressed in the unit's own fixed-cost inputs; the overhead (Perfil Costos Negocio: overhead mensual /
# unidades activas / días operativos) is added at quote time, so the resolved Cf of a unit equals COSTO_DIA_FIJO_DEFAULT
OPERADOR_DIA_BASE = 800
COSTO_FIJO_UNIDAD_DIA_BASE = 1500

AJUSTES = (
	("costo_por_km_default", COSTO_KM_DEFAULT),
	("costo_fijo_dia_default", COSTO_DIA_FIJO_DEFAULT),
)


def execute():
	"""Seed the two quote fallbacks when empty or 0 (values staff already set are kept) and give every Tipo de
	Unidad without fixed-cost inputs the baseline split. A unit's costo_km_variable is not stored here: it is
	computed from the diesel / tyres / maintenance components (rates.costo_km_variable), and until a unit has
	rendimiento_km_l its quotes use costo_por_km_default. No reload_doc (fields already synced; it would commit)."""
	for campo, valor in AJUSTES:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if not flt(actual):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	unidades = frappe.get_all("Tipo de Unidad", fields=["name", "operador_dia", "costo_fijo_unidad_dia"])
	for unidad in unidades:
		if flt(unidad.operador_dia) or flt(unidad.costo_fijo_unidad_dia):
			continue
		frappe.db.set_value(
			"Tipo de Unidad",
			unidad.name,
			{"operador_dia": OPERADOR_DIA_BASE, "costo_fijo_unidad_dia": COSTO_FIJO_UNIDAD_DIA_BASE},
		)
