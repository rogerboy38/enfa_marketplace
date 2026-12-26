// Supplier form (Desk): carrier verification, Landing P4b (spec 3.8; instructions-26122522, re-review F1
// instructions-26122601). The badge of the Desk form derives from custom_verificacion_estado; Operaciones / System
// Manager verify or reject a request En revisión through api.landing, sending the `modified` they have on screen so
// the server refuses a request that changed after the form was opened. The documents are private Files: the Attach
// fields open them only here, with Desk permissions.
frappe.ui.form.on("Supplier", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		const estado = frm.doc.custom_verificacion_estado || "Sin verificar";
		const colores = { Verificado: "green", "En revisión": "orange", Rechazado: "red", "Sin verificar": "gray" };
		frm.dashboard.add_indicator(__("Verificación: {0}", [__(estado)]), colores[estado] || "gray");
		if (!frappe.user.has_role(["Operaciones", "System Manager"])) {
			return;
		}
		if (estado !== "En revisión") {
			return; // the reviewers act only on a request sent by the carrier (F1)
		}
		const recargar = () => frm.reload_doc();
		frm.add_custom_button(
			__("Verificar transportista"),
			() =>
				frappe.call({
					method: "enfa_marketplace.api.landing.verificar",
					args: { supplier: frm.doc.name, modificado: frm.doc.modified },
					callback: recargar,
				}),
			__("Verificación")
		);
		frm.add_custom_button(
			__("Rechazar verificación"),
			() =>
				frappe.prompt(
					{ fieldname: "motivo", fieldtype: "Small Text", label: __("Motivo"), reqd: 1 },
					(valores) =>
						frappe.call({
							method: "enfa_marketplace.api.landing.rechazar_verificacion",
							args: { supplier: frm.doc.name, motivo: valores.motivo, modificado: frm.doc.modified },
							callback: recargar,
						}),
					__("Rechazar verificación"),
					__("Rechazar")
				),
			__("Verificación")
		);
	},
});
