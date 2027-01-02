app_name = "enfa_marketplace"
app_title = "ENFA Marketplace"
app_publisher = "AMB WELLNESS"
app_description = "Freight marketplace: shippers request trips (Viaje), carriers quote with their vehicles, Carta Porte per trip"
app_email = "support@amb-wellness.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "enfa_marketplace",
# 		"logo": "/assets/enfa_marketplace/logo.png",
# 		"title": "ENFA Marketplace",
# 		"route": "/enfa_marketplace",
# 		"has_permission": "enfa_marketplace.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/enfa_marketplace/css/enfa_marketplace.css"
# app_include_js = "/assets/enfa_marketplace/js/enfa_marketplace.js"

# include js, css files in header of web template
# web_include_css = "/assets/enfa_marketplace/css/enfa_marketplace.css"
# web_include_js = "/assets/enfa_marketplace/js/enfa_marketplace.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "enfa_marketplace/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# Landing P4b (spec 3.8): verification indicator and the Operaciones buttons on the Supplier form
doctype_js = {"Supplier": "public/js/supplier.js"}

# Landing P5 F1 (owner's Option A, instructions-26122608): Website Settings.home_page = "inicio" is for guests; signed-in
# users land on "me" (Frappe: desk for System Users, portal for portal users), so the login redirect is unchanged
get_website_user_home_page = "enfa_marketplace.landing.inicio.home_page_usuario"
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "enfa_marketplace/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "enfa_marketplace.utils.jinja_methods",
# 	"filters": "enfa_marketplace.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "enfa_marketplace.install.before_install"
# after_install = "enfa_marketplace.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "enfa_marketplace.uninstall.before_uninstall"
# after_uninstall = "enfa_marketplace.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "enfa_marketplace.utils.before_app_install"
# after_app_install = "enfa_marketplace.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "enfa_marketplace.utils.before_app_uninstall"
# after_app_uninstall = "enfa_marketplace.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "enfa_marketplace.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "enfa_marketplace.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"enfa_marketplace.tasks.all"
# 	],
# 	"daily": [
# 		"enfa_marketplace.tasks.daily"
# 	],
# 	"hourly": [
# 		"enfa_marketplace.tasks.hourly"
# 	],
# 	"weekly": [
# 		"enfa_marketplace.tasks.weekly"
# 	],
# 	"monthly": [
# 		"enfa_marketplace.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "enfa_marketplace.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "enfa_marketplace.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "enfa_marketplace.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "enfa_marketplace.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["enfa_marketplace.utils.before_request"]
# after_request = ["enfa_marketplace.utils.after_request"]
after_request = ["enfa_marketplace.encabezados.encabezados_marco"]

# Carrier admin workspace, Phase 2A shell (instructions-26123005 / 26123006): on every website page a carrier, that is
# a user with a Portal User row on a Supplier, loses the stock ERPNext Supplier rows of the portal menu; customers
# and staff keep theirs. Frappe fills sidebar_items first (TemplatePage.post_process_context) and then runs this hook.
update_website_context = ["enfa_marketplace.panel_transportista.podar_menu_portal"]

# Job Events
# ----------
# before_job = ["enfa_marketplace.utils.before_job"]
# after_job = ["enfa_marketplace.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"enfa_marketplace.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


required_apps = ["erpnext"]

after_install = "enfa_marketplace.install.after_install"
setup_wizard_complete = "enfa_marketplace.install.setup_wizard_complete"

fixtures = [
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					"Vehicle-custom_transportista",
					"Purchase Order-custom_viaje",
					"Sales Order-custom_viaje",
					"Sales Order-custom_orden_de_terceros",
					"Sales Order-custom_estado_viaje",
					"Sales Invoice-custom_viaje",
					"Sales Invoice-custom_tipo_factura",
					"Supplier-custom_modelo_operacion",
					"Supplier-custom_regimen_fiscal",
					"Supplier-custom_curp",
					"Supplier-custom_clabe",
					"Supplier-custom_cliente_comision",
					"Customer-custom_regimen_fiscal",
					"Company-custom_regimen_fiscal",
					"Company-custom_tipo_tenant",
					"Company-custom_modelo_negocio",
					"Purchase Invoice-custom_viaje",
					"Sales Invoice-custom_regla_fiscal",
					"Sales Invoice-custom_revision_fiscal",
					"Purchase Invoice-custom_regla_fiscal",
					"Purchase Invoice-custom_revision_fiscal",
					"Customer-custom_whatsapp",
					"Supplier-custom_whatsapp",
					"Supplier-custom_whatsapp_opt_out",
					"Supplier-custom_section_pagina_publica",
					"Supplier-custom_slug",
					"Supplier-custom_plan",
					"Supplier-custom_widget_grace_until",
					"Supplier-custom_public_enabled",
					"Supplier-custom_column_break_pagina_publica",
					"Supplier-custom_descripcion_publica",
					"Supplier-custom_logo",
					"Supplier-custom_color",
					"Supplier-custom_whatsapp_publico",
					"Vehicle-custom_tipo_de_unidad",
					"Lead-custom_folio_cotizacion",
					"Lead-custom_origen_widget",
					"Lead-custom_transportista_slug",
					"Supplier-custom_section_operacion",
					"Supplier-custom_operacion_cargada",
					"Supplier-custom_plantilla_version",
					"Supplier-custom_horario",
					"Supplier-custom_cobertura",
					"Vehicle-custom_capacidad_ton",
					"Vehicle-custom_ejes",
					"Supplier-custom_destacado",
					"Supplier-custom_constancia_fiscal",
					"Supplier-custom_permiso_sict_numero",
					"Supplier-custom_permiso_sict_documento",
					"Supplier-custom_verificacion_estado",
					"Supplier-custom_verificacion_motivo",
					"Supplier-custom_verificado_por",
					"Supplier-custom_verificado_en",
					"Lead-custom_perfil_landing",
					"Lead-custom_cargas_4_semanas",
					"Lead-custom_aviso_aceptado",
					"Lead-custom_aviso_aceptado_en",
					"Lead-custom_utm_original",
					"Supplier-custom_permitir_multi_transportista",
					"Portal User-custom_permitir_multi_transportista",
					"Supplier-custom_section_gastos_fijos",
					"Supplier-custom_gastos_fijos",
					"Supplier-custom_km_por_dia",
					"Supplier-custom_gastos_nomina_nota",
					"Portal User-custom_km_por_dia",
				],
			]
		],
	},
]

scheduler_events = {
	"daily": ["enfa_marketplace.enfa_marketplace.doctype.cotizacion_flete.cotizacion_flete.expirar_cotizaciones"],
	# instructions-26122213: re-alert operations about manual-onboarding requests still pending
	"hourly": ["enfa_marketplace.alta_manual.reavisar_pendientes"],
}

# Carrier admins (role Transportista Admin, User.custom_transportista) reach only their own carrier's correction
# requests, and may select (not read) only their own trips in the request form (instructions-26122001).
_SOLICITUD_CORRECCION = (
	"enfa_marketplace.enfa_marketplace.doctype.solicitud_correccion_estado_viaje.solicitud_correccion_estado_viaje"
)
permission_query_conditions = {
	"Solicitud Correccion Estado Viaje": f"{_SOLICITUD_CORRECCION}.permission_query_conditions",
	"Viaje": f"{_SOLICITUD_CORRECCION}.viaje_permission_query_conditions",
}
has_permission = {
	# Landing P4b F3: the verification documents (private Files attached to the Supplier) can be read by whoever Frappe
	# allows, but only Operaciones / System Manager may create, change or delete them (controller hooks can only deny)
	"File": "enfa_marketplace.verificacion.permiso_archivo",
	"Solicitud Correccion Estado Viaje": f"{_SOLICITUD_CORRECCION}.has_permission",
}

website_route_rules = [
	{"from_route": "/mis-viajes", "to_route": "mis_viajes"},
	{"from_route": "/viajes-abiertos", "to_route": "viajes_abiertos"},
	{"from_route": "/cotizar-flete", "to_route": "cotizar_flete"},
	{"from_route": "/transportista/<slug>/operacion", "to_route": "transportista/operacion"},
	{"from_route": "/transportista/<slug>/admin", "to_route": "transportista/admin"},
	{"from_route": "/transportista/<slug>/flete/<viaje>", "to_route": "transportista/flete"},
	{"from_route": "/transportista/<slug>/gastos", "to_route": "transportista/gastos"},
	{"from_route": "/transportista/<slug>/landing", "to_route": "transportista/landing"},
	{"from_route": "/transportista/<slug>", "to_route": "transportista/landing"},
]

# Landing P2 (spec 9, Decision 5 / Path A): the old /landscape URL answers 301 to /landing. Frappe resolves these
# before the route rules (frappe/website/path_resolver.py) and, with forward_query_parameters, keeps ?utm_source=...
website_redirects = [
	{
		"source": r"/transportista/([a-z0-9-]+)/landscape/?",
		"target": r"/transportista/\1/landing",
		"redirect_http_status": 301,
		"forward_query_parameters": True,
	},
]

standard_portal_menu_items = [
	{"title": "Solicitar Viaje", "route": "/solicitar-viaje", "reference_doctype": "Viaje", "role": "Customer"},
	{"title": "Mis Viajes", "route": "/mis-viajes", "reference_doctype": "Viaje", "role": "Customer"},
	{"title": "Viajes Abiertos", "route": "/viajes-abiertos", "reference_doctype": "Viaje", "role": "Supplier"},
	{"title": "Cotizar Viaje", "route": "/cotizar-viaje", "reference_doctype": "Cotizacion Transportista", "role": "Supplier"},
]

doc_events = {
	"Sales Order": {
		"before_validate": "enfa_marketplace.impuestos.aplicar_impuestos",
		"validate": "enfa_marketplace.ordenes.validar_orden_consolidada",
	},
	"Sales Invoice": {
		"before_validate": "enfa_marketplace.impuestos.aplicar_impuestos",
		"validate": "enfa_marketplace.ordenes.validar_orden_de_terceros",
		"before_submit": "enfa_marketplace.finanzas.validar_envio_factura_venta",
		"on_submit": "enfa_marketplace.finanzas.al_cambiar_factura",
		"on_cancel": "enfa_marketplace.finanzas.al_cambiar_factura",
	},
	"Delivery Note": {
		"validate": "enfa_marketplace.ordenes.validar_orden_de_terceros",
	},
	"Purchase Order": {
		"before_validate": "enfa_marketplace.impuestos.aplicar_impuestos_compra",
	},
	"Purchase Invoice": {
		"before_validate": "enfa_marketplace.impuestos.aplicar_impuestos_compra",
		"validate": "enfa_marketplace.finanzas.validar_factura_compra",
		"before_submit": "enfa_marketplace.finanzas.validar_envio_factura_compra",
		"on_submit": "enfa_marketplace.finanzas.al_cambiar_factura",
		"on_cancel": "enfa_marketplace.finanzas.al_cambiar_factura",
	},
	# Viaje financial states follow payments against its invoices (finanzas.py)
	"Payment Entry": {
		"on_submit": "enfa_marketplace.finanzas.al_cambiar_pago",
		"on_cancel": "enfa_marketplace.finanzas.al_cambiar_pago",
	},
	"Journal Entry": {
		"on_submit": "enfa_marketplace.finanzas.al_cambiar_pago",
		"on_cancel": "enfa_marketplace.finanzas.al_cambiar_pago",
	},
	"Viaje": {
		"on_update": "enfa_marketplace.api.whatsapp.on_viaje_abierto",
	},
	"Customer": {
		"validate": "enfa_marketplace.api.whatsapp.validar_whatsapp",
	},
	"File": {
		# Landing P4b F3 (re-review 3): every File URL in its normal form — Frappe derives the disk file from pieces of
		# the URL, so another spelling of a certificate's URL would reach its file
		"validate": "enfa_marketplace.verificacion.validar_archivo",
		# Landing P4b F3: a verification document made public, repointed, moved or deleted — or any File that derives
		# its disk file name or carries its bytes — sends the Suppliers' verification back to Sin verificar, whoever did it
		"on_update": "enfa_marketplace.verificacion.archivo_verificacion_cambiado",
		"on_trash": "enfa_marketplace.verificacion.archivo_verificacion_cambiado",
	},
	"Supplier": {
		"validate": [
			"enfa_marketplace.api.whatsapp.validar_whatsapp",
			"enfa_marketplace.api.public.validar_pagina_publica",
			# Landing P4b (spec 3.8): only Operaciones changes the verification state; reviewed data changes reset it
			"enfa_marketplace.verificacion.validar_supplier",
		],
		# Landing P4b F4: a rename changes the reviewed name without validate; the verification starts over
		"after_rename": "enfa_marketplace.verificacion.supplier_renombrado",
		# Landing P3 (spec 15.4): a Supplier change drops the carrier's cached public snapshot (enfa_landing)
		"on_update": "enfa_marketplace.api.landing.limpiar_cache",
	},
}
