import frappe

CARRIER_SUPPLIER_GROUP = "Carrier"


ITEM_SERVICIO_FLETE = "SERV-FLETE"
ITEM_COMISION = "COMISION-PLATAFORMA"
CUENTA_COMISION = "Comisiones por Intermediación"

# Seed DATA for Configuracion Plataforma (Hugh, instructions 2026-12-14); admins edit it afterwards.
COMISION_DEFAULT = 1.8
TRAMOS_DEFAULT = [(1, 100, 1.8), (101, 500, 2.5), (501, 0, 3.5)]


def after_install():
	ensure_carrier_supplier_group()
	from enfa_marketplace.patches.v1_1 import rol_operaciones

	rol_operaciones.execute()
	from enfa_marketplace.patches.v1_1 import default_umbral_aviso_precio

	# patches are marked done on a fresh install without running: seed the Single default here too
	default_umbral_aviso_precio.execute()
	from enfa_marketplace.patches.v1_2 import default_horas_limite_cotizacion, rol_whatsapp_bot

	default_horas_limite_cotizacion.execute()
	rol_whatsapp_bot.execute()
	from enfa_marketplace.patches.v1_2 import (
		alta_manual,
		aviso_cliente_transportista,
		bloqueo_numeros,
		canales_whatsapp,
		consulta_estado_entregados,
		costos_baseline_cotizacion,
		dominios_correo_desechable,
		etapa_venta_cotizar,
		invitaciones_whatsapp,
		mensajes_estado_operativo,
		pagina_privacidad,
		palabras_aceptacion_cliente,
		perfiles_costos_unidades,
		politica_intentos,
		promocion_referidos,
		ruta_cache_dias,
		transportista_admin,
	)

	etapa_venta_cotizar.execute()
	dominios_correo_desechable.execute()
	pagina_privacidad.execute()
	palabras_aceptacion_cliente.execute()
	mensajes_estado_operativo.execute()
	consulta_estado_entregados.execute()
	transportista_admin.execute()
	from enfa_marketplace.patches.v1_4 import usuario_transportista_permlevel

	# transportista_admin creates User.custom_transportista at permlevel 0 and patches never run on a fresh install:
	# restrict the field (permlevel 1) and audit it here too, in the same order as a migrate would
	usuario_transportista_permlevel.execute()
	from enfa_marketplace.patches.v1_4 import contacto_permiso_rol_all

	# stock Frappe lets the role All create and edit Contacts (if_owner), which forges WhatsApp identities by phone:
	# retire create/write here too (patches never run on a fresh install); read if_owner stays
	contacto_permiso_rol_all.execute()
	costos_baseline_cotizacion.execute()
	perfiles_costos_unidades.execute()
	ruta_cache_dias.execute()
	aviso_cliente_transportista.execute()
	promocion_referidos.execute()
	invitaciones_whatsapp.execute()
	alta_manual.execute()
	canales_whatsapp.execute()
	bloqueo_numeros.execute()
	politica_intentos.execute()
	from enfa_marketplace.patches.v1_3 import pagina_transportista_inicial

	# Landing P1 seed (F1, instructions-26122503): UTM Source "Landing ENFA", the Landing Plataforma defaults (menu,
	# pasos, ENFA colours, thresholds) and the public page of every published carrier. Patches never run on a fresh
	# install, so the seed runs here, after the v1_2 patches above (the order a migrate follows); idempotent, a second
	# run changes nothing. The fixtures sync comes later in install_app, so the patch guards its Supplier reads.
	pagina_transportista_inicial.execute()
	from enfa_marketplace.patches.v1_5 import plataforma_inicio

	# Landing P5 (instructions-26122607): the two service blocks of the platform home and home_page = inicio (OD-1 (a));
	# idempotent, same reason as above
	plataforma_inicio.execute()
	# P7 drivers (instructions-26122617): Driver custom fields + staff access, patch-only (no fixture)
	from enfa_marketplace.patches.v1_6 import conductores as conductores_p7

	conductores_p7.execute()
	ensure_datos_maestros()


def setup_wizard_complete(args=None):
	"""ERPNext's setup wizard creates the company, UOMs and item groups; seed what depends on them."""
	ensure_datos_maestros()


def ensure_datos_maestros():
	"""Freight item and platform settings need ERPNext master data (a UOM, an item group, a company). On a fresh
	site the app is installed before the setup wizard runs: skip here, setup_wizard_complete seeds them later."""
	if not frappe.db.get_single_value("Global Defaults", "default_company"):
		return
	if not (frappe.db.exists("UOM", "Nos") or frappe.db.exists("UOM", "Unit")):
		return
	ensure_item_servicio_flete()
	ensure_configuracion_plataforma()


def ensure_carrier_supplier_group():
	if frappe.db.exists("Supplier Group", CARRIER_SUPPLIER_GROUP):
		return
	parent = "All Supplier Groups" if frappe.db.exists("Supplier Group", "All Supplier Groups") else None
	frappe.get_doc(
		{
			"doctype": "Supplier Group",
			"supplier_group_name": CARRIER_SUPPLIER_GROUP,
			"parent_supplier_group": parent,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)


def ensure_item_servicio_flete():
	"""Non-stock service item used on the marketplace Purchase / Sales Orders; set in ENFA Settings."""
	if frappe.db.get_single_value("ENFA Settings", "item_servicio_flete"):
		return
	if not frappe.db.exists("Item", ITEM_SERVICIO_FLETE):
		item_group = "Services" if frappe.db.exists("Item Group", "Services") else frappe.db.get_value(
			"Item Group", {"parent_item_group": ["in", ["", None]]}, "name"
		)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ITEM_SERVICIO_FLETE,
				"item_name": "Servicio de Flete",
				"item_group": item_group,
				"stock_uom": "Nos" if frappe.db.exists("UOM", "Nos") else "Unit",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 1,
				"include_item_in_manufacturing": 0,
				"description": "Servicio de autotransporte de carga (marketplace ENFA)",
			}
		).insert(ignore_permissions=True)
	frappe.db.set_single_value("ENFA Settings", "item_servicio_flete", ITEM_SERVICIO_FLETE)


def ensure_configuracion_plataforma():
	"""Platform company, commission income account, item, IVA template and the default fee tiers. Idempotent:
	only empty settings are filled."""
	from enfa_marketplace.impuestos import ensure_plantilla_comision

	company = frappe.db.get_single_value("Global Defaults", "default_company")
	if not company:
		return
	cfg = frappe.get_single("Configuracion Plataforma")
	cfg.company_plataforma = cfg.company_plataforma or company
	company = cfg.company_plataforma
	cfg.grupo_transportistas = cfg.grupo_transportistas or CARRIER_SUPPLIER_GROUP
	cfg.cuenta_comision = cfg.cuenta_comision or _cuenta_comision(company)
	cfg.item_comision = cfg.item_comision or _item_comision(company, cfg.cuenta_comision)
	cfg.plantilla_impuestos_comision = cfg.plantilla_impuestos_comision or ensure_plantilla_comision(company)
	if not cfg.porcentaje_comision:
		cfg.porcentaje_comision = COMISION_DEFAULT
	if not cfg.tramos_comision:
		for desde, hasta, porcentaje in TRAMOS_DEFAULT:
			cfg.append("tramos_comision", {"desde_usuarios": desde, "hasta_usuarios": hasta, "porcentaje_comision": porcentaje})
	cfg.flags.ignore_permissions = True
	cfg.save()


def _cuenta_comision(company):
	name = frappe.db.get_value("Account", {"company": company, "account_name": CUENTA_COMISION, "is_group": 0})
	if name:
		return name
	parent = frappe.db.get_value(
		"Account", {"company": company, "root_type": "Income", "is_group": 1, "account_name": "Direct Income"}
	) or frappe.db.get_value("Account", {"company": company, "root_type": "Income", "is_group": 1}, order_by="lft desc")
	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"account_name": CUENTA_COMISION,
				"parent_account": parent,
				"root_type": "Income",
				"report_type": "Profit and Loss",
				"account_type": "Income Account",
				"is_group": 0,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _item_comision(company, cuenta):
	"""Non-stock service item 'Comisión por intermediación' whose default income account is the commission account."""
	if not frappe.db.exists("Item", ITEM_COMISION):
		item_group = "Services" if frappe.db.exists("Item Group", "Services") else frappe.db.get_value(
			"Item Group", {"is_group": 0}, "name"
		)
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": ITEM_COMISION,
				"item_name": "Comisión por intermediación",
				"item_group": item_group,
				"stock_uom": "Nos" if frappe.db.exists("UOM", "Nos") else "Unit",
				"is_stock_item": 0,
				"is_sales_item": 1,
				"is_purchase_item": 0,
				"include_item_in_manufacturing": 0,
				"description": "Comisión de la plataforma por intermediación de fletes",
				"item_defaults": [{"company": company, "income_account": cuenta}],
			}
		).insert(ignore_permissions=True)
	return ITEM_COMISION
