# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Pagina Transportista: logos that are not public uploads (instructions-26122517, Comet's migrated-logo note).

The P1 patch (v1_3.pagina_transportista_inicial) copied Supplier.custom_logo into Pagina Transportista.logo. A value
that is an https:// link, or any path outside /files/, fails the save-time rule of spec 11.4 (P4,
PaginaTransportista._validar_imagenes), so a carrier with such a logo could not save its draft. This patch, idempotent
and row by row through the primary key:

1. normalizes a logo whose URL path is a public upload that exists as a File row (https://host/files/x.png →
   /files/x.png);
2. clears every other non-/files/ logo (NULL). The public page already ignored those values at render time
   (_imagen_landing), so nothing visible changes;
3. leaves contenido_publicado (filtered at render) and Supplier.custom_logo (the Supplier card follows the next
   approval) as they are, and does not move `modified` (a page En revisión keeps its sent version).

A second run finds nothing to change. The controller also empties such a legacy logo at save time with a notice
(_quitar_logo_legado), so a page created after this patch ran is not stuck either. Fresh installs have no pages:
nothing to do, so install.py does not call it."""

from urllib.parse import urlsplit

import frappe

from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import imagen_publica

DOCTYPE = "Pagina Transportista"


def execute():
	normalizados = limpiados = 0
	filas = frappe.get_all(DOCTYPE, fields=["name", "logo"])
	for fila in filas:
		logo = (fila.logo or "").strip()
		if not logo or imagen_publica(logo):
			continue
		nuevo = normalizar(logo)
		frappe.db.set_value(DOCTYPE, fila.name, "logo", nuevo or None, update_modified=False)
		if nuevo:
			normalizados += 1
		else:
			limpiados += 1
	print(
		f"{DOCTYPE}: {len(filas)} página(s) revisadas; logos fuera de /files/: {normalizados} normalizado(s) a su archivo "
		f"público, {limpiados} vaciado(s)"
	)
	return {"revisadas": len(filas), "normalizados": normalizados, "limpiados": limpiados}


def normalizar(logo):
	"""The /files/ path of the URL when that public upload exists as a File row; "" otherwise."""
	try:
		ruta = urlsplit(logo).path
	except ValueError:
		return ""
	ruta = imagen_publica(ruta)
	if ruta and frappe.db.exists("File", {"file_url": ruta}):
		return ruta
	return ""
