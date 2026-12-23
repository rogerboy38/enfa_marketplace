// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

frappe.listview_settings["Invitacion WhatsApp"] = {
	add_fields: ["estado_enlace", "activo", "publicado"],
	get_indicator(doc) {
		if (!doc.activo) {
			return [__("Inactiva"), "gray", "activo,=,0"];
		}
		if (doc.estado_enlace === "Bloqueado") {
			return [__("Bloqueado"), "red", "estado_enlace,=,Bloqueado"];
		}
		if (doc.estado_enlace === "Desactualizado") {
			return [__("Desactualizado"), "orange", "estado_enlace,=,Desactualizado"];
		}
		return [doc.publicado ? __("Publicada") : __("Vigente"), "green", "estado_enlace,=,Vigente"];
	},
};
