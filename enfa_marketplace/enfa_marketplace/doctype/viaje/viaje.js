// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Viaje", {
	refresh(frm) {
		// Reseller trips get their Purchase Order at acceptance; staff can re-create it if it was cancelled.
		// Marketplace trips never get one (the platform never buys Marketplace freight).
		const staff = frappe.user.has_role("Operaciones") || frappe.user.has_role("System Manager");
		if (
			staff &&
			!frm.is_new() &&
			frm.doc.tier === "Reseller" &&
			frm.doc.cotizacion_aceptada &&
			!frm.doc.purchase_order &&
			!["Abierto", "Cancelado"].includes(frm.doc.status)
		) {
			frm.add_custom_button(__("Crear Orden de Compra"), () =>
				frm.call("crear_orden_compra").then(({ message }) => {
					frappe.show_alert({ message: __("Orden de Compra {0} creada", [message]), indicator: "green" });
					frm.reload_doc();
				})
			);
		}
	},
});
