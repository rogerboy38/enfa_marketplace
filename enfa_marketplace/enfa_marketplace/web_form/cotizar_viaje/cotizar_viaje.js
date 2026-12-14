// Viaje / Vehículo options come from the carrier's own data (no cross-carrier lookups)
frappe.web_form.after_load = () => {
	const params = new URLSearchParams(window.location.search);
	const fill = (fieldname, method, preset) =>
		frappe
			.call(method)
			.then(({ message }) => {
				const options = (message || []).map((r) => ({ value: r.value, label: r.label }));
				frappe.web_form.set_df_property(fieldname, "options", options);
				if (preset && options.some((o) => o.value === preset)) {
					frappe.web_form.set_value(fieldname, preset);
				}
				if (!options.length) {
					frappe.msgprint(
						fieldname === "vehiculo"
							? __("No tiene vehículos registrados. Pida a ENFA que los dé de alta.")
							: __("No hay viajes abiertos en este momento.")
					);
				}
			})
			.catch(() => frappe.msgprint(__("No se pudieron cargar las opciones; recargue la página.")));
	fill("viaje", "enfa_marketplace.portal.viajes_abiertos_options", params.get("viaje"));
	fill("vehiculo", "enfa_marketplace.portal.mis_vehiculos_options");
};
