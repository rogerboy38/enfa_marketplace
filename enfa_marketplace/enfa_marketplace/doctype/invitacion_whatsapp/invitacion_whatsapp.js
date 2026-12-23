// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Invitacion WhatsApp", {
	setup(frm) {
		frm.set_query("referidor_tipo", () => ({ filters: { name: ["in", ["Customer", "Supplier"]] } }));
	},

	refresh(frm) {
		if (frm.is_new() || !frm.doc.enlace) {
			return;
		}
		frm.add_custom_button(__("Compartir por WhatsApp"), () => {
			// no recipient: WhatsApp asks the user whom to send the ready-made message to
			window.open("https://wa.me/?text=" + encodeURIComponent(frm.doc.mensaje_compartir || frm.doc.enlace), "_blank");
		});
		frm.add_custom_button(__("Copiar enlace"), () => frappe.utils.copy_to_clipboard(frm.doc.enlace));
		if (frm.doc.qr) {
			frm.add_custom_button(__("Descargar QR"), () => window.open(frm.doc.qr, "_blank"));
		}
		const enlace = frappe.utils.escape_html(frm.doc.enlace);
		frm.dashboard.set_headline(`<a href="${enlace}" target="_blank" rel="noopener">${enlace}</a>`);
	},

	referidor(frm) {
		if (frm.doc.referidor) {
			frm.set_value("telefono_referidor", "");
		}
	},
});
