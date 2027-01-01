import frappe

from enfa_marketplace import comisiones


def execute():
	"""P1-1 (company required) and v5 tier: trips without a company belong to the platform; tier from company."""
	plataforma = comisiones.company_plataforma()
	for name, company in frappe.get_all("Viaje", fields=["name", "company"], as_list=True):
		company = company or plataforma
		frappe.db.set_value(
			"Viaje", name, {"company": company, "tier": comisiones.tier_de_company(company)}, update_modified=False
		)
