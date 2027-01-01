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
		// F1 (spec 3.4): the review buttons exist only for a page the carrier sent to review; the server enforces the
		// same rule (and refuses a draft edited after it was sent, until it is re-sent)
		if (frm.doc.estado !== "En revisión") {
			return;
		}
		const llamar = (method, args) =>
			frappe.call({ method, args, freeze: true, freeze_message: __("Actualizando la página…") }).then(() => frm.reload_doc());
		frm.add_custom_button(
			__("Aprobar y publicar"),
			() =>
				frappe.confirm(
					__("¿Publicar la versión enviada a revisión? La página pública se reemplaza por esta versión."),
					// the version the reviewer opened travels with the call: a re-send in between is refused by the server
					() => llamar("enfa_marketplace.api.landing.aprobar", { name: frm.doc.name, enviado_en: frm.doc.enviado_en })
				),
			__("Revisión")
		);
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
	},
});
