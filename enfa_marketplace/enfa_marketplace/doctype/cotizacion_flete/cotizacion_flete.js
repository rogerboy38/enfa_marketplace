// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

const CF_INPUTS = [
	"distancia_km", "costo_por_km", "casetas_base", "factor_casetas",
	"dias", "costo_fijo_dia", "riesgo_retorno", "margen",
];

function calcular(frm) {
	const d = frm.doc;
	if (flt(d.margen) >= 100) {
		frappe.msgprint(__("El margen debe ser menor a 100%."));
		return;
	}
	const casetas = flt(d.casetas_base) * flt(d.factor_casetas || 1);
	const costo_distancia = flt(d.distancia_km) * flt(d.costo_por_km);
	const costo_dias = flt(d.dias) * flt(d.costo_fijo_dia);
	const costo_total = costo_distancia + casetas + costo_dias + flt(d.riesgo_retorno);
	const precio = costo_total / (1 - flt(d.margen) / 100);
	frm.set_value({
		casetas, costo_distancia, costo_dias, costo_total, precio,
		utilidad: precio - costo_total,
	});
}

const handlers = {
	setup(frm) {
		frm.set_query("tipo_de_unidad", () => ({ filters: { activo: 1 } }));
	},

	refresh(frm) {
		if (frm.doc.fuente_ruta === "Google Maps" && frm.doc.status !== "Aceptada") {
			frm.add_custom_button(__("Calcular ruta (Google Maps)"), () => {
				if (!frm.doc.origen || !frm.doc.destino) {
					frappe.msgprint(__("Capture Origen y Destino primero."));
					return;
				}
				frm.call({ method: "calcular_ruta", doc: frm.doc, freeze: true }).then(() => frm.refresh_fields());
			});
		}
	},

	fuente_ruta(frm) {
		frm.refresh();
	},

	tipo_de_unidad(frm) {
		if (!frm.doc.tipo_de_unidad) return;
		frappe.db
			.get_value("Tipo de Unidad", frm.doc.tipo_de_unidad, ["factor_casetas", "margen_default"])
			.then(({ message: r }) => {
				if (!r) return;
				frm.set_value({ factor_casetas: r.factor_casetas, margen: r.margen_default });
				calcular(frm);
			})
			.catch(() => frappe.msgprint(__("No se pudo leer el Tipo de Unidad.")));
	},
};
CF_INPUTS.forEach((field) => (handlers[field] = calcular));

frappe.ui.form.on("Cotizacion Flete", handlers);
