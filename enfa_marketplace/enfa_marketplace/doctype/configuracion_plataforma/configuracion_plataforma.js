// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Configuracion Plataforma", {
	setup(frm) {
		frm.set_query("cuenta_comision", () => ({
			filters: { company: frm.doc.company_plataforma, root_type: "Income", is_group: 0 },
		}));
		frm.set_query("plantilla_impuestos_comision", () => ({
			filters: { company: frm.doc.company_plataforma },
		}));
	},
});
