"""Test helper (not a test module): point an ENFA Settings channel pointer at a Canal WhatsApp row and set its number
or flags inside the test transaction. A site without channel rows gets a `_test_<puntero>` row."""

import frappe

from enfa_marketplace import canales

SIN_CAMBIO = object()


def fijar_canal(puntero, numero=SIN_CAMBIO, **campos):
	"""Returns the row name. `numero=None` clears the number; omitted keeps it. Saved through the controller so the
	validations and the hybrid rule run exactly as in the desk."""
	nombre = frappe.db.get_single_value("ENFA Settings", puntero)
	if not nombre or not frappe.db.exists(canales.DOCTYPE, nombre):
		nombre = f"_test_{puntero.replace('canal_', '')}"
		if not frappe.db.exists(canales.DOCTYPE, nombre):
			frappe.get_doc(
				{"doctype": canales.DOCTYPE, "canal": nombre, "descripcion": "prueba", "entorno": canales.SANDBOX, "activo": 1}
			).insert(ignore_permissions=True)
		frappe.db.set_single_value("ENFA Settings", puntero, nombre)
	doc = frappe.get_doc(canales.DOCTYPE, nombre)
	if numero is not SIN_CAMBIO:
		doc.numero = numero
	doc.update(campos)
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.clear_cache(doctype="ENFA Settings")
	return nombre
