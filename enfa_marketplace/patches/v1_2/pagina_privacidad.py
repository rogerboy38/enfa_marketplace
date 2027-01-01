import os

import frappe
from frappe.utils import today

RUTA = "privacidad"
TEXTO_V1 = os.path.join(os.path.dirname(__file__), "aviso_privacidad_v1.html")

# The page carries no legal text: it renders the latest published Aviso Privacidad (instructions-26121717).
PLANTILLA = """
{% set aviso = frappe.get_all("Aviso Privacidad", filters={"publicado": 1}, fields=["titulo", "contenido", "version", "vigente_desde"], order_by="vigente_desde desc", limit=1) %}
{% if aviso %}
  <h1>{{ aviso[0].titulo }}</h1>
  <div>{{ aviso[0].contenido }}</div>
  {% if aviso[0].version %}<p><small>Versión {{ aviso[0].version }} · vigente desde {{ aviso[0].vigente_desde }}</small></p>{% endif %}
{% else %}
  <p>Aviso de privacidad no disponible.</p>
{% endif %}
"""


def execute():
	"""Every site gets the /privacidad page and a first published notice (instructions-26121720, option A). Only
	what is missing is created: an existing page or a published notice is never overwritten. Runs post_model_sync
	and from after_install, so the DocType is already synced; no reload_doc (its sync commits, which would also
	commit a test's transaction)."""
	if not frappe.db.exists("Aviso Privacidad", {"publicado": 1}):
		with open(TEXTO_V1, encoding="utf-8") as f:
			contenido = f.read()
		frappe.get_doc(
			{
				"doctype": "Aviso Privacidad",
				"titulo": "Aviso de privacidad",
				"contenido": contenido,
				"version": "1.0",
				"vigente_desde": today(),
				"publicado": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Web Page", {"route": RUTA}):
		frappe.get_doc(
			{
				"doctype": "Web Page",
				"title": "Aviso de privacidad",
				"route": RUTA,
				"published": 1,
				"content_type": "Rich Text",
				"dynamic_template": 1,
				"main_section": PLANTILLA,
			}
		).insert(ignore_permissions=True)
