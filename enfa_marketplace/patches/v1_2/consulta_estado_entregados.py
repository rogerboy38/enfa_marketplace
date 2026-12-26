import frappe

from enfa_marketplace.api.whatsapp import DIAS_ENTREGADOS_DEFAULT, MAX_VIAJES_ESTADO_DEFAULT

# estado_operativo_viaje without a reference (option C, instructions-26121908): delivered trips of the last N days
# follow the in-progress ones, M trips at most; staff tune both in ENFA Settings
AJUSTES_INICIALES = (
	("dias_viajes_entregados_en_estado", DIAS_ENTREGADOS_DEFAULT),
	("estado_operativo_max_viajes", MAX_VIAJES_ESTADO_DEFAULT),
)


def execute():
	"""Seed the two integers explicitly; values staff already set are kept. Stored rather than left to the field
	default because a Single saved from the desk turns an empty Int into 0, and 0 means "no delivered trips".
	No reload_doc: the fields are synced before post_model_sync patches, and reload_doc would commit."""
	for campo, valor in AJUSTES_INICIALES:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
