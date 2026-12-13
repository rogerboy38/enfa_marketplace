// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

const CF_INPUTS = [
	"distancia_km", "costo_por_km", "casetas_base", "factor_casetas",
	"dias", "costo_fijo_dia", "riesgo_regreso_vacio", "margen",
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
	const riesgo_pct = Math.min(Math.max(flt(d.riesgo_regreso_vacio), 0), 100);
	const riesgo_retorno = (riesgo_pct / 100) * (costo_distancia + casetas);
	const costo_total = costo_distancia + casetas + costo_dias + riesgo_retorno;
	const precio = costo_total / (1 - flt(d.margen) / 100);
	frm.set_value({
		casetas, costo_distancia, costo_dias, riesgo_retorno, costo_total, precio,
		utilidad: precio - costo_total,
	});
	render_riesgo_slider(frm);
}

function render_riesgo_slider(frm) {
	const field = frm.fields_dict.riesgo_slider;
	if (!field) return;
	const value = Math.round(flt(frm.doc.riesgo_regreso_vacio));
	const disabled = frm.doc.status === "Aceptada" || !frm.perm?.[0]?.write;
	const $w = $(field.wrapper);
	if (!$w.find(".cf-riesgo-range").length) {
		$w.html(`
			<div class="cf-riesgo" style="margin-bottom: var(--margin-md)">
				<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px">
					<span class="text-muted small">${__("Desliza de 0% a 100%")}</span>
					<span class="cf-riesgo-badge badge" style="background:var(--text-color); color:var(--bg-color)"></span>
				</div>
				<input type="range" class="cf-riesgo-range" min="0" max="100" step="5" style="width:100%">
				<div class="text-muted small" style="display:flex; justify-content:space-between">
					<span>${__("0% — Carga de retorno asegurada")}</span>
					<span>${__("100% — Sin retorno")}</span>
				</div>
			</div>`);
		$w.find(".cf-riesgo-range").on("input", (e) => {
			$w.find(".cf-riesgo-badge").text(`${e.target.value}%`);
		});
		$w.find(".cf-riesgo-range").on("change", (e) => {
			frm.set_value("riesgo_regreso_vacio", cint(e.target.value));
		});
	}
	$w.find(".cf-riesgo-range").val(value).prop("disabled", !!disabled);
	$w.find(".cf-riesgo-badge").text(`${value}%`);
}

const handlers = {
	setup(frm) {
		frm.set_query("tipo_de_unidad", () => ({ filters: { activo: 1 } }));
	},

	refresh(frm) {
		render_riesgo_slider(frm);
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
