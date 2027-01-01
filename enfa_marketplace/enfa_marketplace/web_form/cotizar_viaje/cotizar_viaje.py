"""Cotizar Viaje web form (standard). Its behaviour lives in cotizar_viaje.js next to this file: Frappe appends a standard
web form's folder script to the page at render time (web_form.py add_custom_context_and_script), so the script ships with
the app and needs no Web Form re-import; it wraps frappe.init_client_script and supersedes the client_script kept in
cotizar_viaje.json (Phase 2C, instructions-27010101). Nothing to add to the context here."""


def get_context(context):
	pass
