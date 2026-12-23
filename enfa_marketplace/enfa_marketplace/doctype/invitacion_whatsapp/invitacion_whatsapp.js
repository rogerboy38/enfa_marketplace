// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Invitacion WhatsApp", {
	setup(frm) {
		frm.set_query("referidor_tipo", () => ({ filters: { name: ["in", ["Customer", "Supplier"]] } }));
	},

	refresh(frm) {
		if (frm.is_new()) {
			frappe.db.get_single_value("ENFA Settings", "canal_publico").then((canal) => {
				if (canal && !frm.doc.canal) {
					frm.set_value("canal", canal);
				}
			});
			return;
		}
		const estado = frm.doc.estado_enlace || "Vigente";
		const enlace = frappe.utils.escape_html(frm.doc.enlace || "");
		const sandbox = frm.doc.canal_entorno === "sandbox" ? ` <span class="indicator-pill orange">${__("SANDBOX: enlace de pruebas")}</span>` : "";
		if (estado === "Vigente" && frm.doc.enlace) {
			frm.dashboard.set_headline(`<a href="${enlace}" target="_blank" rel="noopener">${enlace}</a>${sandbox}`);
			frm.add_custom_button(__("Compartir por WhatsApp"), () => {
				// no recipient: WhatsApp asks the user whom to send the ready-made message to
				window.open("https://wa.me/?text=" + encodeURIComponent(frm.doc.mensaje_compartir || frm.doc.enlace), "_blank");
			});
			frm.add_custom_button(__("Copiar enlace"), () => frappe.utils.copy_to_clipboard(frm.doc.enlace));
			if (frm.doc.qr) {
				frm.add_custom_button(__("Descargar QR"), () => window.open(frm.doc.qr, "_blank"));
			}
		} else if (estado === "Desactualizado") {
			frm.dashboard.set_headline(
				`<span class="indicator-pill orange">${__("Desactualizado")}</span> ` +
					__("El canal o el texto cambiaron: el enlace y el QR anteriores ya no deben compartirse. Regenera para actualizarlos.")
			);
		} else if (estado === "Bloqueado") {
			frm.dashboard.set_headline(
				`<span class="indicator-pill red">${__("Bloqueado")}</span> ` +
					__("El canal no puede emitir enlaces: {0}", [frappe.utils.escape_html(frm.doc.motivo_bloqueo || "")])
			);
		}
		if (estado !== "Vigente") {
			frm.add_custom_button(__("Regenerar"), () =>
				frappe.confirm(__("¿Regenerar el enlace y el QR con el canal y los textos actuales?"), () =>
					frappe.call({
						method: "enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp.regenerar",
						args: { name: frm.doc.name },
						callback: () => frm.reload_doc(),
					})
				)
			);
		}
	},

	referidor(frm) {
		if (frm.doc.referidor) {
			frm.set_value("telefono_referidor", "");
		}
	},
});
