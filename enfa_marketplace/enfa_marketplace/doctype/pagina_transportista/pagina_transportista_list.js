// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

// Landing P4 (instructions-26122513): state indicators and the "En revisión" filter preset for the reviewers.
frappe.listview_settings["Pagina Transportista"] = {
	add_fields: ["estado", "version_publicada"],
	get_indicator(doc) {
		const color = { Borrador: "gray", "En revisión": "orange", Publicada: "green", Rechazada: "red" }[doc.estado] || "gray";
		return [__(doc.estado), color, "estado,=," + doc.estado];
	},
	onload(listview) {
		listview.page.add_inner_button(__("En revisión"), () => {
			listview.filter_area
				.clear(false)
				.then(() => listview.filter_area.add([["Pagina Transportista", "estado", "=", "En revisión"]]));
		});
	},
};
