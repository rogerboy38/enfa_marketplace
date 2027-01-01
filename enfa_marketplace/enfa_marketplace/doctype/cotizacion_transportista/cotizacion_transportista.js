// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Cotizacion Transportista", {
	setup(frm) {
		frm.set_query("transportista", () => ({ filters: { supplier_group: "Carrier" } }));
		frm.set_query("vehiculo", () => ({
			filters: { custom_transportista: frm.doc.transportista || "" },
		}));
		frm.set_query("viaje", () => ({ filters: { status: "Abierto" } }));
	},

	transportista(frm) {
		frm.set_value("vehiculo", null);
	},

	refresh(frm) {
		if (!frm.is_new() && frm.doc.status === "Enviada") {
			frm.add_custom_button(__("Aceptar cotización"), () =>
				frm.call("aceptar").then(({ message: aviso }) => {
					if (aviso) frappe.msgprint({ message: aviso, indicator: "orange" });
					frm.reload_doc();
				})
			);
		}
	},
});
