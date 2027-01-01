import frappe

from enfa_marketplace import comisiones


def execute():
	"""Spec v6 approved (2026-12-14, question 2): every existing Company except the platform company moves to
	Reseller (the v1_2.modelo_negocio_por_empresa patch had set them all to Marketplace). Companies created later keep
	the field default (Marketplace) until an admin chooses.

	Trips of those Companies without an accepted bid take the new model; accepted trips keep the model they were
	accepted with (Spec v6 2.5). Migration report: printed, and an Info comment on each Company changed."""
	plataforma = comisiones.company_plataforma()
	if not plataforma:
		print("ENFA v6: sin empresa plataforma (Configuracion Plataforma / Global Defaults); no se cambió ninguna empresa")
		return
	cambiadas = frappe.get_all(
		"Company",
		filters={"name": ["!=", plataforma], "custom_modelo_negocio": ["!=", comisiones.MODELO_RESELLER]},
		pluck="name",
	)
	viajes = []
	for company in cambiadas:
		frappe.db.set_value("Company", company, "custom_modelo_negocio", comisiones.MODELO_RESELLER, update_modified=False)
		frappe.get_doc("Company", company).add_comment(
			"Info", "ENFA v6: modelo de negocio Marketplace → Reseller (empresa existente distinta de la plataforma)."
		)
		for viaje in frappe.get_all(
			"Viaje",
			filters={"company": company, "cotizacion_aceptada": ["is", "not set"], "tier": ["!=", comisiones.TIER_RESELLER]},
			pluck="name",
		):
			frappe.db.set_value("Viaje", viaje, "tier", comisiones.TIER_RESELLER, update_modified=False)
			viajes.append(viaje)
	print(f"ENFA v6: empresa plataforma {plataforma} sigue Marketplace")
	print(f"ENFA v6: {len(cambiadas)} empresa(s) → Reseller: {', '.join(cambiadas) or '-'}")
	print(f"ENFA v6: {len(viajes)} viaje(s) sin cotización aceptada → Reseller: {', '.join(viajes) or '-'}")
