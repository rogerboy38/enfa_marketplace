#!/usr/bin/env node
// Test harness of the Cotizar Viaje web form script (web_form/cotizar_viaje/cotizar_viaje.js; tests/test_panel_cotizaciones.py,
// Phase 2C): runs the file under node with stubs of what the page offers (frappe.web_form, frappe.call, jQuery, the
// translation and money helpers), calls frappe.init_client_script as WebForm.make() does, fires the field handlers and
// prints what happened as JSON. Never shipped to the browser.
//
//   node cotizar_arnes.js <script.js> <entrada.json>   entrada = {"search": "?viaje=…&slug=…", "comision": <answer of comision_para_tarifa>}
"use strict";
const fs = require("fs");

const [, , scriptPath, inputPath] = process.argv;
const code = fs.readFileSync(scriptPath, "utf8");
const entrada = JSON.parse(fs.readFileSync(inputPath, "utf8"));

const llamadas = [];
const mensajes = [];
const respuestas = {
  "enfa_marketplace.portal.viajes_abiertos_options": [
    { value: "VIA-2027-00001", label: "VIA-2027-00001 · Saltillo → Monterrey" },
    { value: "VIA-2027-00002", label: "VIA-2027-00002 · Torreón → Saltillo" },
  ],
  "enfa_marketplace.portal.mis_vehiculos_options": [{ value: "TST-V5-1", label: "TST-V5-1 · K T" }],
  "enfa_marketplace.portal.comision_para_tarifa": entrada.comision || { mostrar: false },
};
let inicializadorOriginal = 0;
const frappe = {
  call: (method, args) => {
    llamadas.push({ method, args: args == null ? null : JSON.parse(JSON.stringify(args)) });
    return Promise.resolve({ message: respuestas[method] });
  },
  msgprint: (m) => mensajes.push(String(m)),
  // the synced client_script, as web_form.html defines it before the folder script runs: it must not run any more
  init_client_script: () => { inicializadorOriginal += 1; },
  web_form: {
    success_url: "/viajes-abiertos",
    valores: {},
    propiedades: {},
    manejadores: {},
    set_df_property(fieldname, prop, value) { (this.propiedades[fieldname] = this.propiedades[fieldname] || {})[prop] = value; },
    set_value(fieldname, value) { this.valores[fieldname] = value; },
    get_value(fieldname) { return this.valores[fieldname]; },
    on(fieldname, handler) { this.manejadores[fieldname] = handler; },
  },
};

// jQuery, as far as the script uses it: a node built from HTML (show / hide / html) and a selector whose first() takes after()
let aviso = null;
const nodo = () => ({ visible: false, contenido: "", show() { this.visible = true; return this; }, hide() { this.visible = false; return this; }, html(h) { this.contenido = h; return this; }, first() { return this; }, after() { return this; } });
const $ = (x) => { const n = nodo(); if (String(x).trim().startsWith("<")) aviso = n; return n; };
const __ = (s) => s;
const flt = (v) => Number(v) || 0;
const format_currency = (n) => "$" + Number(n).toFixed(2);
const window = { location: { search: entrada.search || "" } };
const setTimeoutInmediato = (fn) => { fn(); return 0; };
const clearTimeoutNulo = () => {};

new Function("window", "frappe", "$", "__", "flt", "format_currency", "setTimeout", "clearTimeout", code)(window, frappe, $, __, flt, format_currency, setTimeoutInmediato, clearTimeoutNulo);

const flush = () => new Promise((ok) => setImmediate(ok));
(async () => {
  const salida = {};
  frappe.init_client_script();  // what WebForm.make() does once the fields exist
  await flush();
  salida.carga = {
    success_url: frappe.web_form.success_url,
    llamadas: llamadas.map((l) => l.method),
    args: llamadas.map((l) => l.args),
    opciones_viaje: (frappe.web_form.propiedades.viaje || {}).options,
    opciones_vehiculo: (frappe.web_form.propiedades.vehiculo || {}).options,
    valores: Object.assign({}, frappe.web_form.valores),
    manejadores: Object.keys(frappe.web_form.manejadores).sort(),
    inicializador_original: inicializadorOriginal,
    mensajes: mensajes.slice(),
  };
  // the carrier types a price with a trip and a vehicle chosen: the preview is asked with everything it needs
  llamadas.length = 0;
  frappe.web_form.valores.tarifa = "1000";
  frappe.web_form.valores.viaje = frappe.web_form.valores.viaje || "VIA-2027-00001";
  frappe.web_form.valores.vehiculo = "TST-V5-1";
  frappe.web_form.manejadores.tarifa && frappe.web_form.manejadores.tarifa();
  await flush();
  salida.tarifa = { llamadas: llamadas.map((l) => l.method), args: llamadas.map((l) => l.args), aviso_visible: !!(aviso && aviso.visible), aviso_html: aviso ? aviso.contenido : null };
  // an empty price hides the preview without asking the server
  llamadas.length = 0;
  frappe.web_form.valores.tarifa = "";
  frappe.web_form.manejadores.tarifa && frappe.web_form.manejadores.tarifa();
  await flush();
  salida.sin_tarifa = { llamadas: llamadas.map((l) => l.method), aviso_visible: !!(aviso && aviso.visible) };
  process.stdout.write(JSON.stringify(salida));
})();
