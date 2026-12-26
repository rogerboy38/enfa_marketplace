import frappe

# customer-facing WhatsApp text per Viaje.estado_operativo (instructions-26121903); staff edit it in ENFA Settings
MENSAJES_INICIALES = """Adjudicado | Tu viaje fue adjudicado a {transportista}. Estamos coordinando la recolección.
En camino a recolección | El transportista va en camino al origen.
En espera de carga | El transportista llegó al origen y está en espera de carga.
Cargado | La carga ya fue subida. Próximo paso: salir a destino.
En camino a destino | Tu carga va en tránsito al destino.
En destino | El transportista llegó al destino.
Descargando | La descarga está en curso.
Entregado | Tu carga fue entregada. Gracias por usar ENFA."""


def execute():
	"""Seed ENFA Settings.mensajes_estado_operativo; text staff already edited is kept. No reload_doc: the field is
	synced before post_model_sync patches, and reload_doc would commit."""
	if not (frappe.db.get_single_value("ENFA Settings", "mensajes_estado_operativo") or "").strip():
		frappe.db.set_single_value("ENFA Settings", "mensajes_estado_operativo", MENSAJES_INICIALES)
