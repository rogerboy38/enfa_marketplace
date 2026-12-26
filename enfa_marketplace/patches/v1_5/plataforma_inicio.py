"""Landing P5 (instructions-26122607; review fixes instructions-26122608): the platform home /inicio ships, so
(1) Landing Plataforma.servicios gets its two blocks — "Quien envía carga" and "Transportistas" — seeded ONLY when the
table is empty, with existing features only (quoting, trip status, WhatsApp, open trips, the carrier's own page; spec
5.2); (2) Website Settings.home_page is set to "inicio" when it is empty or still "login" (OD-1 (a): P1 deliberately
left it; P5 is the phase that sets it; signed-in users land on "me" through the get_website_user_home_page hook, F1);
(3) Website Settings.app_name becomes "ENFA" when it is empty or Frappe's default "Frappe" (F4: the home shows the
brand from Website Settings); (4) the two seeded contact menu rows point at the form's profile anchors
(#contacto-cliente / #contacto-transportista) instead of #contacto (F5); (5) the seeded step 2 copy no longer says
"verificados" while no carrier is verified (review note). Anything the site owner changed is left alone. Idempotent:
a second run changes nothing. Fresh installs run it from install.after_install (patches are marked completed without
running there), like the P1 seed, whose constants already carry (4) and (5)."""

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
APP_NAME = "ENFA"
APP_NAMES_REEMPLAZABLES = ("", "frappe")
# etiqueta → destino of the two seeded contact rows (P1 MENU) that now preselect the form's profile
MENU_CONTACTO = {"Necesito transportistas": "#contacto-cliente", "Soy transportista": "#contacto-transportista"}
PASO_VERIFICADOS_VIEJO = "Transportistas verificados te envían sus tarifas"
PASO_VERIFICADOS_NUEVO = "Transportistas te envían sus tarifas."


def execute():
	seed_servicios()
	set_home_page()
	set_brand()
	actualizar_menu_contacto()
	actualizar_paso_verificados()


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


def set_brand():
	"""Website Settings.app_name → "ENFA" when empty or Frappe's default "Frappe"; anything else stays (F4)."""
	actual = (frappe.db.get_single_value("Website Settings", "app_name") or "").strip()
	if actual.lower() not in APP_NAMES_REEMPLAZABLES:
		return False
	frappe.db.set_single_value("Website Settings", "app_name", APP_NAME)
	frappe.db.commit()
	return True


def actualizar_menu_contacto():
	"""The seeded rows "Necesito transportistas" / "Soy transportista" still pointing at #contacto get the profile anchor
	(F5); rows the owner retargeted are left alone. Returns how many rows changed."""
	cambiadas = 0
	for fila in frappe.get_all(
		"Menu Landing",
		filters={"parent": "Landing Plataforma", "parenttype": "Landing Plataforma", "destino": "#contacto", "etiqueta": ["in", list(MENU_CONTACTO)]},
		fields=["name", "etiqueta"],
		parent_doctype="Landing Plataforma",
	):
		frappe.db.set_value("Menu Landing", fila.name, "destino", MENU_CONTACTO[fila.etiqueta], update_modified=False)
		cambiadas += 1
	if cambiadas:
		frappe.db.commit()
	return cambiadas


def actualizar_paso_verificados():
	"""Step rows whose text is the seeded "Transportistas verificados te envían sus tarifas" (with or without the final
	period) get the copy that promises nothing (review note). Returns how many rows changed."""
	cambiadas = 0
	for fila in frappe.get_all(
		"Paso Landing",
		filters={"parent": "Landing Plataforma", "parenttype": "Landing Plataforma"},
		fields=["name", "texto"],
		parent_doctype="Landing Plataforma",
	):
		if (fila.texto or "").strip().rstrip(".") == PASO_VERIFICADOS_VIEJO:
			frappe.db.set_value("Paso Landing", fila.name, "texto", PASO_VERIFICADOS_NUEVO, update_modified=False)
			cambiadas += 1
	if cambiadas:
		frappe.db.commit()
	return cambiadas
