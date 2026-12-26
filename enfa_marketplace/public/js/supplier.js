// Supplier form (Desk): carrier verification, Landing P4b (spec 3.8; instructions-26122522, re-review F1
// instructions-26122601, revocation instructions-26122602). The badge of the Desk form derives from
// custom_verificacion_estado; Operaciones / System Manager verify or reject a request En revisión, or revoke a
// verification Verificado (reason required), through api.landing, sending the `modified` they have on screen so the
// server refuses a record that changed after the form was opened. The documents are private Files: the Attach fields
// open them only here, with Desk permissions.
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
		const recargar = () => frm.reload_doc();
		const motivo = { fieldname: "motivo", fieldtype: "Small Text", label: __("Motivo"), reqd: 1 };
		if (estado === "En revisión") {
			// the reviewers act only on a request sent by the carrier (F1)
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
						motivo,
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
		} else if (estado === "Verificado") {
			// a verification can be withdrawn (owner approved): reason required, the carrier reads it in its portal
			frm.add_custom_button(
				__("Revocar verificación"),
				() =>
					frappe.prompt(
						motivo,
						(valores) =>
							frappe.call({
								method: "enfa_marketplace.api.landing.revocar_verificacion",
								args: { supplier: frm.doc.name, motivo: valores.motivo, modificado: frm.doc.modified },
								callback: recargar,
							}),
						__("Revocar verificación"),
						__("Revocar")
					),
				__("Verificación")
			);
		}
	},
});
