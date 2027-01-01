import frappe

from enfa_marketplace.bloqueados import MINUTOS_AGRUPACION_DEFAULT, SOLO_DESCONOCIDOS_DEFAULT

SEMILLAS = (
	("intentos_solo_numeros_desconocidos", SOLO_DESCONOCIDOS_DEFAULT),
	("minutos_agrupacion_intentos", MINUTOS_AGRUPACION_DEFAULT),
)


def execute():
	"""Seed the attempt policy of the number blocking (instructions-26122302, policy A): count unknown numbers only
	(on) and group messages inside 10 minutes as one attempt. Only empty rows are written; values staff already set are
	kept, 0 included."""
	for campo, valor in SEMILLAS:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	frappe.clear_cache(doctype="ENFA Settings")
