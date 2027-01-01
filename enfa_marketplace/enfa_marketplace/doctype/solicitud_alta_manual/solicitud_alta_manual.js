// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Solicitud Alta Manual", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		const cambiar = (estado, args = {}) =>
			frappe.call({
				method: "enfa_marketplace.enfa_marketplace.doctype.solicitud_alta_manual.solicitud_alta_manual.cambiar_estado",
				args: { name: frm.doc.name, estado, ...args },
				callback: () => frm.reload_doc(),
			});
		if (["Pendiente", "En proceso"].includes(frm.doc.estado)) {
			if (frm.doc.estado === "Pendiente") {
				frm.add_custom_button(__("En proceso"), () => cambiar("En proceso"), __("Estado"));
			}
			frm.add_custom_button(
				__("Resuelta"),
				() =>
					frappe.prompt(
						[
							{ fieldname: "cliente", fieldtype: "Link", options: "Customer", label: __("Cliente dado de alta"), default: frm.doc.cliente },
							{ fieldname: "transportista", fieldtype: "Link", options: "Supplier", label: __("Transportista dado de alta"), default: frm.doc.transportista },
							{ fieldname: "nota", fieldtype: "Small Text", label: __("Nota") },
						],
						(v) => cambiar("Resuelta", v),
						__("Marcar resuelta"),
						__("Resolver")
					),
				__("Estado")
			);
			frm.add_custom_button(
				__("Descartada"),
				() =>
					frappe.prompt(
						{ fieldname: "nota", fieldtype: "Small Text", label: __("Motivo"), reqd: 1 },
						(v) => cambiar("Descartada", v),
						__("Descartar solicitud"),
						__("Descartar")
					),
				__("Estado")
			);
		}
		if (frm.doc.telefono) {
			frm.add_custom_button(__("Abrir WhatsApp"), () =>
				window.open("https://wa.me/" + frm.doc.telefono.replace(/\D/g, ""), "_blank")
			);
		}
	},
});
