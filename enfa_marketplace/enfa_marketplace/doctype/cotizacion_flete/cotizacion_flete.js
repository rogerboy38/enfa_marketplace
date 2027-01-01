// Copyright (c) 2026, AMB WELLNESS and contributors
// For license information, please see license.txt

// Mirrors CotizacionFlete.calcular() in cotizacion_flete.py; the server recalculates on save.
const CF_INPUTS = [
	"distancia_km", "costo_km_variable", "casetas_ida", "dias_ida", "dias_regreso",
	"dias_maniobra", "costo_dia_fijo", "riesgo_regreso_vacio", "margen_objetivo",
];

function calcular(frm) {
	const d = frm.doc;
	if (d.docstatus !== 0) return;
	if (flt(d.margen_objetivo) >= 100) {
		frappe.msgprint(__("El margen debe ser menor a 100%."));
		return;
	}
	const riesgo = Math.min(Math.max(flt(d.riesgo_regreso_vacio), 0), 100) / 100;
	const km_cv = flt(d.distancia_km) * flt(d.costo_km_variable);
	const costo_ida = km_cv + flt(d.casetas_ida);
	const costo_fijo_ida = (flt(d.dias_ida) + flt(d.dias_maniobra)) * flt(d.costo_dia_fijo);
	const costo_regreso_completo = km_cv + flt(d.casetas_ida) + flt(d.dias_regreso) * flt(d.costo_dia_fijo);
	const costo_regreso_esperado = riesgo * costo_regreso_completo;
	const costo_total = costo_ida + costo_fijo_ida + costo_regreso_esperado;
	const precio_sugerido = costo_total / (1 - flt(d.margen_objetivo) / 100);
	frm.set_value({
		costo_ida, costo_fijo_ida, costo_regreso_completo, costo_regreso_esperado,
		costo_total, precio_sugerido, utilidad_estimada: precio_sugerido - costo_total,
	});
	render_riesgo_slider(frm);
}

// The return leg counts at least ENFA Settings.dias_regreso_minimo (same rule as CotizacionFlete.calcular_dias).
function dias_regreso_desde(frm, dias) {
	return Math.max(flt(dias), flt(frm.__dias_regreso_minimo));
}

function calcular_dias(frm) {
	const horas_dia = flt(frm.doc.horas_operacion_dia) || 10;
	const dias = flt(frm.doc.duracion_horas) / horas_dia;
	frm.set_value({ dias_ida: dias, dias_regreso: dias_regreso_desde(frm, dias) }).then(() => calcular(frm));
}

function calcular_casetas(frm) {
	if (!flt(frm.doc.casetas_ida_api)) return;
	frm.set_value("casetas_ida", flt(frm.doc.casetas_ida_api) * flt(frm.doc.factor_casetas || 1));
}

// Rates snapshot from the cost profiles (same as CotizacionFlete.set_tarifas on the server)
function cargar_tarifas(frm) {
	if (frm.doc.docstatus !== 0 || frm.doc.tarifas_manuales || !frm.doc.tipo_de_unidad || !frm.doc.company) return;
	frappe
		.call("enfa_marketplace.rates.get_tarifas", {
			tipo_de_unidad: frm.doc.tipo_de_unidad,
			company: frm.doc.company,
		})
		.then(({ message: t }) => {
			if (!t) return;
			frm.set_value({
				costo_km_variable: t.costo_km_variable,
				costo_dia_fijo: t.costo_dia_fijo,
				precio_diesel_usado: t.precio_diesel,
				overhead_dia_usado: t.overhead_dia,
				horas_operacion_dia: t.horas_operacion_dia,
				dias_maniobra: t.horas_carga_descarga / t.horas_operacion_dia,
			}).then(() => calcular(frm));
		})
		.catch(() => frappe.msgprint(__("No se pudieron cargar las tarifas del perfil de costos.")));
}

function render_riesgo_slider(frm) {
	const field = frm.fields_dict.riesgo_slider;
	if (!field) return;
	const value = Math.round(flt(frm.doc.riesgo_regreso_vacio));
	const disabled = frm.doc.docstatus !== 0 || !frm.perm?.[0]?.write;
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
		frm.__dias_regreso_minimo = 0;
		frappe.db
			.get_single_value("ENFA Settings", "dias_regreso_minimo")
			.then((v) => (frm.__dias_regreso_minimo = flt(v)))
			.catch(() => {}); // no read access to the settings: the server applies the minimum on save
	},

	refresh(frm) {
		render_riesgo_slider(frm);
		if (frm.doc.docstatus === 0 && frm.doc.fuente_ruta === "Google Maps") {
			frm.add_custom_button(__("Calcular ruta (Google Maps)"), () => {
				if (!frm.doc.origen || !frm.doc.destino) {
					frappe.msgprint(__("Capture Origen y Destino primero."));
					return;
				}
				frm.call({ method: "calcular_ruta", doc: frm.doc, freeze: true }).then(() => frm.refresh_fields());
			});
		}
		if (frm.doc.docstatus === 1 && frm.doc.estado === "Enviada") {
			frm.add_custom_button(__("Aceptada"), () => frm.set_value("estado", "Aceptada").then(() => frm.save("Update")), __("Estado"));
			frm.add_custom_button(__("Rechazada"), () => frm.set_value("estado", "Rechazada").then(() => frm.save("Update")), __("Estado"));
		}
	},

	fuente_ruta(frm) {
		frm.refresh();
	},

	duracion_horas: calcular_dias,
	horas_operacion_dia: calcular_dias,
	casetas_ida_api: calcular_casetas,
	factor_casetas: calcular_casetas,

	tipo_de_unidad(frm) {
		if (!frm.doc.tipo_de_unidad) return;
		frappe.db
			.get_value("Tipo de Unidad", frm.doc.tipo_de_unidad, ["factor_casetas", "margen_default"])
			.then(({ message: r }) => {
				if (!r) return;
				frm.set_value({ factor_casetas: r.factor_casetas, margen_objetivo: r.margen_default });
			})
			.catch(() => frappe.msgprint(__("No se pudo leer el Tipo de Unidad.")));
		cargar_tarifas(frm);
	},

	company: cargar_tarifas,
	tarifas_manuales: cargar_tarifas,
};
CF_INPUTS.forEach((field) => (handlers[field] = calcular));
// dias_ida drives dias_regreso unless the user then overrides dias_regreso
handlers.dias_ida = (frm) =>
	frm.set_value("dias_regreso", dias_regreso_desde(frm, frm.doc.dias_ida)).then(() => calcular(frm));

frappe.ui.form.on("Cotizacion Flete", handlers);
