// Cotizar Viaje web form: the folder script. Frappe appends a standard web form's <name>.js to its page at render time
// (web_form.py add_custom_context_and_script; read from disk, passed through Jinja, so no Jinja delimiters may appear
// here), after the synced client_script of the Web Form document has been wrapped as frappe.init_client_script. This
// file replaces that initialiser, so the client_script kept in cotizar_viaje.json (untouched: bench migrate has nothing
// to re-import) no longer runs; the logic below is its successor (Phase 2C, instructions-27010101):
// - ?slug= (a user with several carriers, or staff viewing one): the option endpoints and the fee preview receive it,
//   and the success URL returns to /viajes-abiertos?slug=… (the landing after a bid answered 403 without it, 16.7);
// - the fee preview also sends the chosen vehicle (it names the carrier of a multi-carrier bid) and, when the server
//   answers por_transportista (several carriers, neither slug nor vehicle yet), lists the fee of each carrier and
//   says the estimate takes the largest;
// - Option A unchanged: nothing is shown while mostrar_comision_transportista is off (the server answers mostrar: false).
(() => {
  const setup = () => {
    const params = new URLSearchParams(window.location.search);
    const slug = (params.get("slug") || "").trim().toLowerCase();
    const conSlug = (args) => (slug ? Object.assign({ slug }, args || {}) : Object.assign({}, args || {}));
    if (slug) {
      frappe.web_form.success_url = "/viajes-abiertos?slug=" + encodeURIComponent(slug);
    }

    // Viaje / Vehículo options come from the carrier's own data (no cross-carrier lookups)
    const llenar = (fieldname, method, preset) =>
      frappe
        .call(method, conSlug())
        .then(({ message }) => {
          const options = (message || []).map((r) => ({ value: r.value, label: r.label }));
          frappe.web_form.set_df_property(fieldname, "options", [{ value: "", label: "" }, ...options]);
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
    llenar("viaje", "enfa_marketplace.portal.viajes_abiertos_options", params.get("viaje"));
    llenar("vehiculo", "enfa_marketplace.portal.mis_vehiculos_options");

    // Platform fee preview, only when Configuracion Plataforma.mostrar_comision_transportista is on: the carrier sees
    // its commission and its "Ingreso por viaje" before bidding. Off, the server answers mostrar: false and nothing shows.
    const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const dinero = (n) => format_currency(n, "MXN");
    const $aviso = $('<div class="enfa-comision alert alert-secondary mt-3" style="display:none"></div>');
    $(".web-form .form-layout, .web-form-wrapper .form-layout").first().after($aviso);
    const pinta = (r) => {
      const ingreso = r.ingreso != null ? r.ingreso : r.neto;
      if (r.modelo === "Reseller") {
        $aviso
          .show()
          .html(
            `${__("Sin comisión de la plataforma en este viaje")} · ${__("Ingreso por viaje")}: <b>${dinero(ingreso)}</b><br><small class="text-muted">${__("En este viaje usted le vende el flete a la empresa que lo publica y le factura su tarifa.")}</small>`
          );
        return;
      }
      let html = `${__("Comisión de la plataforma")} (${esc(r.porcentaje)} %): <b>${dinero(r.comision)}</b> + IVA · ${__("Ingreso por viaje")}: <b>${dinero(ingreso)}</b>`;
      if (r.por_transportista && r.por_transportista.length > 1) {
        const nota = r.aproximado
          ? __("Estimación con la comisión más alta de sus transportistas; elija el vehículo para ver la de uno solo.")
          : __("La misma comisión para todos sus transportistas.");
        html +=
          `<br><small class="text-muted">${nota}</small><ul class="mb-0 mt-1 small">` +
          r.por_transportista
            .map((t) => `<li>${esc(t.slug || "—")}: ${esc(t.porcentaje)} % · ${__("comisión")} ${dinero(t.comision)} · ${__("ingreso")} ${dinero(t.ingreso)}</li>`)
            .join("") +
          "</ul>";
      }
      $aviso.show().html(html);
    };
    let timer = null;
    const actualizar = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const tarifa = flt(frappe.web_form.get_value("tarifa"));
        if (!tarifa) {
          $aviso.hide();
          return;
        }
        const args = conSlug({ tarifa, viaje: frappe.web_form.get_value("viaje") });
        const vehiculo = frappe.web_form.get_value("vehiculo");
        if (vehiculo) args.vehiculo = vehiculo;
        frappe.call("enfa_marketplace.portal.comision_para_tarifa", args).then(({ message: r }) => {
          if (!r || !r.mostrar) {
            $aviso.hide();
            return;
          }
          pinta(r);
        });
      }, 500);
    };
    frappe.web_form.on("tarifa", actualizar);
    frappe.web_form.on("viaje", actualizar);
    frappe.web_form.on("vehiculo", actualizar);
  };

  // WebForm.make() calls frappe.init_client_script once the fields exist (web_form.js); the synced client_script is superseded
  frappe.init_client_script = () => {
    try {
      setup();
    } catch (e) {
      console.error("Error in the Cotizar Viaje script");
      console.error(e);
    }
  };
})();
