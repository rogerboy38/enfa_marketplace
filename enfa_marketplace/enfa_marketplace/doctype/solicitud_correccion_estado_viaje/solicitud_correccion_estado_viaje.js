// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

const RUTA_SOLICITUD =
	"enfa_marketplace.enfa_marketplace.doctype.solicitud_correccion_estado_viaje.solicitud_correccion_estado_viaje";

frappe.ui.form.on("Solicitud Correccion Estado Viaje", {
	setup(frm) {
		// only an awarded, live trip has an operational state to correct
		frm.set_query("viaje", () => ({
			filters: { cotizacion_aceptada: ["is", "set"], status: ["in", ["Asignado", "En Transito", "Entregado"]] },
		}));
	},

	refresh(frm) {
		if (frm.is_new() || frm.doc.estado !== "Pendiente") return;
		const puede = frappe.user.has_role("System Manager") || frappe.user.has_role("Transportista Admin");
		if (!puede || frm.doc.solicitante === frappe.session.user) return; // the server decides anyway
		const resolver = (metodo, args) =>
			frappe
				.call({ method: `${RUTA_SOLICITUD}.${metodo}`, args: { solicitud: frm.doc.name, ...args } })
				.then(() => frm.reload_doc());
		frm.add_custom_button(
			__("Aprobar"),
			() =>
				frappe.confirm(
					__("¿Cambiar el viaje {0} de «{1}» a «{2}»?", [
						frm.doc.viaje,
						frm.doc.estado_actual,
						frm.doc.estado_solicitado,
					]),
					() => resolver("aprobar", {})
				),
			__("Resolver")
		);
		frm.add_custom_button(
			__("Rechazar"),
			() =>
				frappe.prompt(
					{ fieldname: "nota", fieldtype: "Small Text", label: __("Nota de resolución") },
					(valores) => resolver("rechazar", { nota: valores.nota }),
					__("Rechazar solicitud"),
					__("Rechazar")
				),
			__("Resolver")
		);
	},
});
