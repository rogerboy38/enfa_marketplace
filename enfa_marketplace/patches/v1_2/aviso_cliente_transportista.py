import frappe

from enfa_marketplace.api.whatsapp import MENSAJE_AVISO_TRANSPORTISTA_DEFAULT
from enfa_marketplace.kapso import IDIOMA_PLANTILLA_DEFAULT, KAPSO_API_URL_DEFAULT

SEMILLAS = (
	("kapso_api_url", KAPSO_API_URL_DEFAULT),
	("kapso_plantilla_idioma", IDIOMA_PLANTILLA_DEFAULT),
	("mensaje_aviso_cliente_transportista", MENSAJE_AVISO_TRANSPORTISTA_DEFAULT),
)


def execute():
	"""Seed the Kapso outbound defaults and the carrier notice text (instructions-26122010) when the rows are empty;
	values staff already set are kept. No reload_doc: the fields are synced before post_model_sync patches, and
	reload_doc would commit."""
	for campo, valor in SEMILLAS:
		actual = frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None)
		if actual in (None, ""):
			frappe.db.set_single_value("ENFA Settings", campo, valor)
