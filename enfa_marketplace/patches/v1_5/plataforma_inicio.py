"""Landing P5 (instructions-26122607): the platform home /inicio ships, so (1) Landing Plataforma.servicios gets its two
blocks — "Quien envía carga" and "Transportistas" — seeded ONLY when the table is empty, with existing features only
(quoting, trip status, WhatsApp, open trips, the carrier's own page; spec 5.2), and (2) Website Settings.home_page is
set to "inicio" when it is empty or still "login" (OD-1 (a): P1 deliberately left it; P5 is the phase that sets it).
A home_page the site owner changed to anything else is left alone. Idempotent: a second run changes nothing. Fresh
installs run it from install.after_install (patches are marked completed without running there), like the P1 seed."""

import frappe

# (publico, titulo, texto, icono, destino, orden): Servicio Landing rows; destinations are site routes or anchors only
SERVICIOS = [
	("Quien envía carga", "Cotiza tu flete al instante", "Precio estimado en línea con folio para dar seguimiento, sin registro.", "documento", "/cotizar-flete", 1),
	("Quien envía carga", "Sigue el estado de tu viaje", "Consulta en qué va tu carga desde el portal o por WhatsApp.", "reloj", "/mis-viajes", 2),
	("Quien envía carga", "Atención por WhatsApp", "Un asesor te atiende por WhatsApp en cada paso.", "globo", "#contacto", 3),
	("Transportistas", "Portal de cargas abiertas", "Encuentra cargas publicadas y cotiza las que te convienen.", "camion", "/viajes-abiertos", 1),
	("Transportistas", "Tu página pública", "Publica tu página con tus unidades, cobertura y contacto.", "escudo", "/login?redirect-to=/viajes-abiertos", 2),
	("Transportistas", "Estado del viaje por WhatsApp", "Reporta el avance de tus viajes desde WhatsApp.", "check", "#contacto", 3),
]
HOME_PAGE = "inicio"
HOME_PAGES_REEMPLAZABLES = ("", "login")


def execute():
	seed_servicios()
	set_home_page()


def seed_servicios():
	"""The two service blocks, only when the table is empty (the owner's edits are never overwritten)."""
	if frappe.db.count("Servicio Landing", {"parent": "Landing Plataforma", "parenttype": "Landing Plataforma"}):
		return False
	doc = frappe.get_single("Landing Plataforma")
	doc.set("servicios", [])
	for publico, titulo, texto, icono, destino, orden in SERVICIOS:
		doc.append(
			"servicios",
			{"publico": publico, "titulo": titulo, "texto": texto, "icono": icono, "destino": destino, "orden": orden, "activo": 1},
		)
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.db.commit()
	return True


def set_home_page():
	"""Website Settings.home_page → "inicio" when empty or "login" (the Frappe default); anything else stays."""
	actual = (frappe.db.get_single_value("Website Settings", "home_page") or "").strip().strip("/")
	if actual not in HOME_PAGES_REEMPLAZABLES:
		return False
	frappe.db.set_single_value("Website Settings", "home_page", HOME_PAGE)
	frappe.cache.delete_value("home_page")  # frappe.website.utils.get_home_page caches per user
	frappe.db.commit()
	return True
