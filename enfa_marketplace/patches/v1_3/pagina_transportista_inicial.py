"""Landing P1 (instructions-26122401): seed the public page of every supplier already published, the UTM Source of
the landing, the verification state of suppliers and the Landing Plataforma single. home_page = inicio is NOT set in
P1 (OD-1 (a), instructions-26122404); it is set in P5 (platform home) when /inicio ships. The earlier P2 reference
was a spec-index error (instructions-26122405).

Migrate order (instructions-26122402): post_model_sync patches run BEFORE sync_fixtures, so on a fresh migrate the
Supplier verification Custom Fields shipped in fixtures/custom_field.json do not exist yet. The patch creates the
missing ones itself with the same definitions (create_custom_fields, update=False, like v1_2.promocion_referidos and
v1_2.transportista_admin) before the backfill UPDATE; the fixtures sync then imports the same records. The UPDATE
stays guarded by has_column: if the column were still missing it is logged and skipped, never aborted.

Fresh install (F1, instructions-26122503): patches are marked completed without running on a fresh install, so
install.after_install runs execute() too, before sync_fixtures; every step is idempotent and the carrier step returns
when the Supplier public fields (fixtures) are not there yet."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import now

ENFA = {"primario": "#28BAA4", "secundario": "#FD7A55", "fondo": "#FFFFFF", "texto": "#212529"}
MENU = [
	("¿Quiénes somos?", "Ancla", "#quienes-somos", "Ambas", 1, 1),
	("Necesito transportistas", "Ancla", "#contacto-cliente", "Ambas", 2, 1),  # P5 F5: preselects the form's profile
	("Necesito cargas", "Ruta", "/viajes-abiertos", "Ambas", 3, 1),
	("Soy cliente", "Ruta", "/login?redirect-to=/mis-viajes", "Ambas", 4, 1),
	("Soy transportista", "Ancla", "#contacto-transportista", "Ambas", 5, 1),  # P5 F5
]
# (titulo, texto, icono). Paso Landing.icono is a Select: when a row carries no value Frappe writes the first option,
# "documento", for every step (model.create_new.get_default_value), so the icon is seeded per step (instructions-26122509)
PASOS = [
	("Publica tu carga", "Cotiza tu flete en línea y publica tu carga en minutos.", "documento"),
	("Recibe cotizaciones", "Transportistas te envían sus tarifas.", "camion"),  # P5 review note: no "verificados" promise
	("Elige y da seguimiento", "Compara, elige y sigue tu viaje hasta la entrega.", "reloj"),
]

# the 8 Supplier verification fields, identical to their records in fixtures/custom_field.json
CAMPOS_VERIFICACION = [
	{
		"fieldname": "custom_destacado",
		"fieldtype": "Check",
		"insert_after": "custom_public_enabled",
		"label": "Destacado en portada",
	},
	{
		"fieldname": "custom_constancia_fiscal",
		"fieldtype": "Attach",
		"insert_after": "custom_destacado",
		"label": "Constancia de Situación Fiscal",
	},
	{
		"fieldname": "custom_permiso_sict_numero",
		"fieldtype": "Data",
		"insert_after": "custom_constancia_fiscal",
		"label": "Número de Permiso SICT",
	},
	{
		"fieldname": "custom_permiso_sict_documento",
		"fieldtype": "Attach",
		"insert_after": "custom_permiso_sict_numero",
		"label": "Documento de Permiso SICT",
	},
	{
		"fieldname": "custom_verificacion_estado",
		"fieldtype": "Select",
		"insert_after": "custom_permiso_sict_documento",
		"label": "Estado de Verificación",
		"options": "Sin verificar\nEn revisión\nVerificado\nRechazado",
		"default": "Sin verificar",
		"read_only": 1,
	},
	{
		"fieldname": "custom_verificacion_motivo",
		"fieldtype": "Small Text",
		"insert_after": "custom_verificacion_estado",
		"label": "Motivo de Rechazo",
	},
	{
		"fieldname": "custom_verificado_por",
		"fieldtype": "Link",
		"insert_after": "custom_verificacion_motivo",
		"label": "Verificado por",
		"options": "User",
		"read_only": 1,
	},
	{
		"fieldname": "custom_verificado_en",
		"fieldtype": "Datetime",
		"insert_after": "custom_verificado_por",
		"label": "Verificado en",
		"read_only": 1,
	},
]


def execute():
	_paginas()
	_utm_and_verificacion()
	_landing_plataforma()


def _paginas():
	from enfa_marketplace.landing.colores import resolver

	# a fresh install runs execute() from install.after_install before sync_fixtures: without the Supplier public
	# fields no carrier can be published, there is nothing to seed, and the query itself would fail on the column
	if not frappe.db.has_column("Supplier", "custom_public_enabled"):
		return
	rows = frappe.get_all(
		"Supplier",
		filters={"custom_public_enabled": 1},
		fields=["name", "supplier_name", "custom_logo", "custom_color", "custom_descripcion_publica"],
	)
	_prev_in_patch = frappe.flags.in_patch
	frappe.flags.in_patch = True
	try:
		for s in rows:
			if frappe.db.exists("Pagina Transportista", s.name):
				continue
			try:
				colores = resolver({"primario": s.custom_color} if s.custom_color else None)
			except ValueError:
				colores = resolver(None)
			doc = frappe.new_doc("Pagina Transportista")
			doc.supplier = s.name
			doc.estado = "Publicada"
			doc.logo = s.custom_logo
			doc.color_primario = colores["primario"]
			doc.quienes_somos = s.custom_descripcion_publica
			doc.titulo_hero = (s.supplier_name or s.name)[:80]
			doc.contenido_publicado = frappe.as_json(
				{
					"schema": 1,
					"titulo_hero": (s.supplier_name or s.name)[:80],
					"subtitulo_hero": "",
					"imagen_hero": "",
					"logo": s.custom_logo or "",
					"quienes_somos": s.custom_descripcion_publica or "",
					"anos_experiencia": 0,
					"colores": colores,
					"mostrar": {"unidades": True, "cobertura": True, "rutas": True, "horario": True},
					"galeria": [],
					"clientes": [],
					"testimonios": [],
					"preguntas": [],
				}
			)
			doc.version_publicada = 1
			doc.publicado_en = now()
			doc.publicado_por = "Administrator"
			doc.insert(ignore_permissions=True)
		frappe.db.commit()
	finally:
		frappe.flags.in_patch = _prev_in_patch


def _asegurar_campos_verificacion():
	"""Create the Supplier verification Custom Fields that are still missing (fresh migrate: the fixtures sync has not
	run yet). update=False never touches a field that already exists, so re-runs are no-ops."""
	faltantes = [
		campo
		for campo in CAMPOS_VERIFICACION
		if not frappe.db.exists("Custom Field", f"Supplier-{campo['fieldname']}")
	]
	if faltantes:
		create_custom_fields({"Supplier": faltantes}, update=False)


def _utm_and_verificacion():
	_asegurar_campos_verificacion()
	if not frappe.db.exists("UTM Source", "Landing ENFA"):
		frappe.get_doc({"doctype": "UTM Source", "name": "Landing ENFA"}).insert(ignore_permissions=True)
	if frappe.db.has_column("Supplier", "custom_verificacion_estado"):
		frappe.db.sql(
			"update `tabSupplier` set custom_verificacion_estado='Sin verificar' "
			"where ifnull(custom_verificacion_estado,'') in ('','Sin verificar')"
		)
	else:
		frappe.log_error(
			title="landing_patch",
			message="Supplier.custom_verificacion_estado still missing after create_custom_fields; backfill skipped",
		)
	frappe.db.commit()


def _landing_plataforma():
	doc = frappe.get_single("Landing Plataforma")
	if doc.get("menu"):
		return
	doc.color_primario = ENFA["primario"]
	doc.color_secundario = ENFA["secundario"]
	doc.color_fondo = ENFA["fondo"]
	doc.color_texto = ENFA["texto"]
	doc.cta_primario_texto = "Publicar carga"
	doc.cta_secundario_texto = "Ir al portal de cargas"
	doc.dominio_produccion = "erp.kordinia.com"
	doc.max_destacados = 6
	doc.min_transportistas = 10
	doc.min_viajes = 50
	doc.min_estados = 5
	doc.mostrar_cifras = 1
	doc.set("menu", [])
	for etiqueta, tipo, destino, visible, orden, activo in MENU:
		doc.append(
			"menu",
			{"etiqueta": etiqueta, "tipo": tipo, "destino": destino, "visible_en": visible, "orden": orden, "activo": activo},
		)
	doc.set("pasos", [])
	for titulo, texto, icono in PASOS:
		doc.append("pasos", {"titulo": titulo, "texto": texto, "icono": icono})
	doc.save(ignore_permissions=True)
	frappe.db.commit()
