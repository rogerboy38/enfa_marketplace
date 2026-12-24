# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Read-only queries behind the landing pages (Landing P2, instructions-26122412 / 26122413, note N9).

No cache and no writes here: P3's api/landing.py imports these two functions, puts the enfa_landing cache in front
of them and adds the Supplier.on_update hook that clears it. Keep the signatures stable."""

import json

import frappe

DONDE = ("Plataforma", "Transportista")


def snapshot_publico(supplier):
	"""The published page of a carrier (Pagina Transportista.contenido_publicado) as a dict, or None when nothing
	has been published. The snapshot is what the public sees; the editable fields are the draft that P4 publishes as
	the next version, so a draft in progress or a rejected revision keeps the previous publication live."""
	if not supplier:
		return None
	contenido = frappe.db.get_value("Pagina Transportista", supplier, "contenido_publicado")
	if not contenido:
		return None
	if isinstance(contenido, dict):
		return dict(contenido)
	try:
		snapshot = json.loads(contenido)
	except (TypeError, ValueError):
		return None
	return snapshot if isinstance(snapshot, dict) else None


def contexto_menu(donde):
	"""Landing Plataforma.menu rows for one landing: visible_en in (donde, "Ambas") and activo = 1, ordered by orden
	and then by row order. donde is "Plataforma" (the platform home, P5) or "Transportista" (the carrier landing)."""
	if donde not in DONDE:
		raise ValueError(f"donde must be one of {DONDE}")
	filas = frappe.get_all(
		"Menu Landing",
		filters={
			"parent": "Landing Plataforma",
			"parenttype": "Landing Plataforma",
			"activo": 1,
			"visible_en": ["in", [donde, "Ambas"]],
		},
		fields=["etiqueta", "tipo", "destino", "visible_en", "orden", "idx"],
		order_by="orden asc, idx asc",
		parent_doctype="Landing Plataforma",
	)
	return [
		{"etiqueta": f.etiqueta, "tipo": f.tipo, "destino": f.destino, "visible_en": f.visible_en, "orden": f.orden}
		for f in filas
	]
