import frappe

from enfa_marketplace.bloqueados import UMBRAL_DEFAULT, VENTANA_DEFAULT

SEMILLAS = (("intentos_bloqueo_whatsapp", UMBRAL_DEFAULT), ("ventana_intentos_bloqueo_horas", VENTANA_DEFAULT))


def execute():
	"""Seed the attempt threshold (3) and window (24 h) of the number blocking (instructions-26122218) when the rows
	are empty; values staff already set are kept. bloqueo_meta_habilitado stays off until Meta approves the number."""
	for campo, valor in SEMILLAS:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
	frappe.clear_cache(doctype="ENFA Settings")
