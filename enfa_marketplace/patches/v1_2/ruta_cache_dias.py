import frappe

from enfa_marketplace.estimacion import RUTA_CACHE_DIAS_DEFAULT


def execute():
	"""Seed ENFA Settings.ruta_cache_dias (instructions-26122008) when the row is empty. Stored explicitly because a
	Single saved from the desk turns an empty Int into 0, and 0 means "no route cache"; a value staff already set is
	kept. No reload_doc: the field is synced before post_model_sync patches, and reload_doc would commit."""
	actual = frappe.db.get_value(
		"Singles", {"doctype": "ENFA Settings", "field": "ruta_cache_dias"}, "value", order_by=None
	)
	if actual in (None, ""):
		frappe.db.set_single_value("ENFA Settings", "ruta_cache_dias", RUTA_CACHE_DIAS_DEFAULT)
