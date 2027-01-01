import frappe

from enfa_marketplace import comisiones


def execute():
	"""Spec v6: the business model is per Company (custom_modelo_negocio, default Marketplace) and Viaje.tier carries
	it ("Marketplace" / "Reseller"; the v5 value "Tenant" is retired).

	- Companies without a model get Marketplace (the field default only applies to new records).
	- Trips not yet accepted take their Company's model.
	- Accepted trips keep what they already have: v5 "Tenant" trips carry the Company's own Sales Order, so they
	  become Reseller; each one whose Company is Marketplace is listed in the Error Log for review.
	"""
	# fixtures sync after post_model_sync patches: create Company.custom_modelo_negocio (and the other v6 fields) now
	from frappe.utils.fixtures import sync_fixtures

	sync_fixtures("enfa_marketplace")
	frappe.db.sql(
		"""update `tabCompany` set custom_modelo_negocio = %s
		where ifnull(custom_modelo_negocio, '') not in %s""",
		(comisiones.MODELO_MARKETPLACE, comisiones.MODELOS_NEGOCIO),
	)
	revisar = []
	for v in frappe.get_all("Viaje", fields=["name", "company", "tier", "cotizacion_aceptada"]):
		modelo = comisiones.modelo_negocio(v.company)
		if not v.cotizacion_aceptada:
			tier = modelo
		elif v.tier in comisiones.MODELOS_NEGOCIO:
			continue
		else:
			tier = comisiones.TIER_RESELLER
			if modelo != tier:
				revisar.append(v.name)
		frappe.db.set_value("Viaje", v.name, "tier", tier, update_modified=False)
	if revisar:
		frappe.log_error(
			title="ENFA v6: viajes Tenant aceptados en empresa Marketplace",
			message="Quedaron como Reseller (ya tienen la Orden de Venta de la empresa); revise: " + ", ".join(revisar),
		)
