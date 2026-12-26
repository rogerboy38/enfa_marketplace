import frappe

from enfa_marketplace import canales

# which legacy flat field feeds each channel row's number (decision 4 of instructions-26122216); the Kapso sender id
# goes to `envios`. Nothing is hardcoded: a site without legacy values gets rows without numbers to fill in the desk.
FILAS = (
	("publico", "Enlace y QR del plugin público; el número que lee Kapso", "whatsapp_invitaciones", None),
	("envios", "Emisor saliente del bot y avisos (nunca el número público)", "whatsapp_invitaciones", "kapso_phone_number_id"),
	("cotizador", "CTA del widget / formulario público y respaldo de la página pública", "whatsapp_plataforma", None),
	("sandbox", "Pruebas", "whatsapp_invitaciones", None),
)
PUNTEROS = (("canal_publico", "publico"), ("canal_envios", "envios"), ("canal_cotizador", "cotizador"), ("canal_sandbox", "sandbox"))


def _legado(campo):
	return frappe.db.get_value("Singles", {"doctype": "ENFA Settings", "field": campo}, "value", order_by=None) or None


def execute():
	"""Idempotent migration to channel rows (instructions-26122214/15/16): create the four Canal WhatsApp rows from the
	legacy flat values when they do not exist, point ENFA Settings at them when the pointers are empty, and give the
	existing invitations the public channel. The flat fields are kept (read-only) for a later clean-up commit."""
	for canal, descripcion, campo_numero, campo_phone_id in FILAS:
		if frappe.db.exists(canales.DOCTYPE, canal):
			continue
		doc = frappe.get_doc(
			{
				"doctype": canales.DOCTYPE,
				"canal": canal,
				"descripcion": descripcion,
				"numero": _legado(campo_numero),
				"phone_number_id": _legado(campo_phone_id) if campo_phone_id else None,
				"entorno": canales.SANDBOX,
				"activo": 1,
				"aprobado": 0,
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()
	for puntero, canal in PUNTEROS:
		if not frappe.db.get_single_value("ENFA Settings", puntero):
			frappe.db.set_single_value("ENFA Settings", puntero, canal)
	if frappe.db.table_exists("Invitacion WhatsApp"):
		for nombre in frappe.get_all("Invitacion WhatsApp", filters={"canal": ["is", "not set"]}, pluck="name"):
			frappe.db.set_value("Invitacion WhatsApp", nombre, {"canal": "publico", "estado_enlace": "Vigente"}, update_modified=False)
	frappe.clear_cache(doctype="ENFA Settings")
