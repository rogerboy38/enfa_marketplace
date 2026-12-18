// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

// previous calendar month: the return is due on the 10th of the following month
const enfa_mes_anterior = frappe.datetime.add_months(frappe.datetime.month_start(), -1);
const enfa_fin_mes_anterior = frappe.datetime.add_days(frappe.datetime.month_start(), -1);

frappe.query_reports["Informativa Plataformas 18-J"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Empresa Plataforma"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "from_date",
			label: __("Desde"),
			fieldtype: "Date",
			default: enfa_mes_anterior,
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("Hasta"),
			fieldtype: "Date",
			default: enfa_fin_mes_anterior,
			reqd: 1,
		},
		{ fieldname: "transportista", label: __("Transportista"), fieldtype: "Link", options: "Supplier" },
	],
};
