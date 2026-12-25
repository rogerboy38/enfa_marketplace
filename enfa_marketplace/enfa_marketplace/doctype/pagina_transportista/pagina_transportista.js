// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

// Landing P4 (instructions-26122513): review buttons for Operaciones / System Manager and the preview link. The state
// machine lives on the server (enfa_marketplace.api.landing.aprobar / rechazar); this file only calls it and reloads.
// Loaded by Frappe as the DocType's own form script (doctype/pagina_transportista/pagina_transportista.js): no hook.
frappe.ui.form.on("Pagina Transportista", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Ver vista previa"), () => {
			frappe.db.get_value("Supplier", frm.doc.supplier, "custom_slug").then(({ message }) => {
				const slug = message && message.custom_slug;
				if (!slug) {
					frappe.msgprint(__("El transportista no tiene slug público."));
					return;
				}
				window.open(`/transportista/${encodeURIComponent(slug)}/landing?vista_previa=1`, "_blank");
			});
		});
		if (!frappe.user.has_role(["Operaciones", "System Manager"])) {
			return;
		}
		const llamar = (method, args) =>
			frappe.call({ method, args, freeze: true, freeze_message: __("Actualizando la página…") }).then(() => frm.reload_doc());
		if (frm.doc.estado !== "Publicada") {
			frm.add_custom_button(
				__("Aprobar y publicar"),
				() =>
					frappe.confirm(
						__("¿Publicar el borrador actual? La página pública se reemplaza por esta versión."),
						() => llamar("enfa_marketplace.api.landing.aprobar", { name: frm.doc.name })
					),
				__("Revisión")
			);
		}
		if (["Borrador", "En revisión"].includes(frm.doc.estado)) {
			frm.add_custom_button(
				__("Rechazar"),
				() =>
					frappe.prompt(
						{ fieldname: "motivo", fieldtype: "Small Text", label: __("Motivo del rechazo"), reqd: 1 },
						(v) => llamar("enfa_marketplace.api.landing.rechazar", { name: frm.doc.name, motivo: v.motivo }),
						__("Rechazar página"),
						__("Rechazar")
					),
				__("Revisión")
			);
		}
	},
});
