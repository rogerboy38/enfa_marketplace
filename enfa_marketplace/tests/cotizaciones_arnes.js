#!/usr/bin/env node
// Test harness of the Cotizaciones Abiertas script of /transportista/<slug>/admin (tests/test_panel_cotizaciones.py,
// Phase 2C): runs the page's inline script under node with a minimal DOM (the inline bid form by id, the quote rows with
// their "Cotizar" buttons) and a frappe.call stub, replays the bid scenario and prints what happened as JSON. Never
// shipped to the browser.
//
//   node cotizaciones_arnes.js <pagina.js> <entrada.json>   entrada = {"ids": [ids in the page], "ocultos": [ids rendered hidden], "botones": [trip ids with a Cotizar button], "comision": <answer of comision_para_tarifa>}
"use strict";
const fs = require("fs");

const [, , scriptPath, inputPath] = process.argv;
const code = fs.readFileSync(scriptPath, "utf8");
const entrada = JSON.parse(fs.readFileSync(inputPath, "utf8"));
const ids = new Set(entrada.ids || []);
const ocultos = new Set(entrada.ocultos || []);

class Deferred {
  constructor() { this.state = "pending"; this.value = undefined; this.cbs = []; }
  _settle(state, value) { if (this.state !== "pending") return this; this.state = state; this.value = value; const cbs = this.cbs; this.cbs = []; cbs.forEach((cb) => cb()); return this; }
  resolve(v) { return this._settle("ok", v); }
  reject(e) { return this._settle("err", e); }
  _on(cb) { if (this.state === "pending") this.cbs.push(cb); else cb(); }
  then(ok, err) {
    const d = new Deferred();
    this._on(() => {
      try {
        if (this.state === "ok") { const r = ok ? ok(this.value) : this.value; if (r && typeof r.then === "function") r.then((v) => d.resolve(v), (e) => d.reject(e)); else d.resolve(r); }
        else if (err) { d.resolve(err(this.value)); } else { d.reject(this.value); }
      } catch (e) { d.reject(e); }
    });
    return d;
  }
  done(fn) { this._on(() => { if (this.state === "ok") fn(this.value); }); return this; }
  fail(fn) { this._on(() => { if (this.state === "err") fn(this.value); }); return this; }
  always(fn) { this._on(() => fn(this.value)); return this; }
}

// minimal DOM: stubs by id, the quote rows (tr[data-viaje]) with an action cell and a state pill, the Cotizar buttons
const elementos = {};
function stub(extra) {
  return Object.assign({
    listeners: {}, innerHTML: "", textContent: "", value: "", disabled: false, hidden: false, dataset: {},
    addEventListener(tipo, fn) { (this.listeners[tipo] = this.listeners[tipo] || []).push(fn); },
    fire(tipo, ev) { (this.listeners[tipo] || []).forEach((fn) => fn(ev || { preventDefault() {}, target: this })); },
    focus() {}, scrollIntoView() {}, querySelector() { return null; }, querySelectorAll() { return []; }, closest() { return null; },
  }, extra || {});
}
function elemento(id) {
  if (!elementos[id]) elementos[id] = stub({ id, hidden: ocultos.has(id) });
  return elementos[id];
}
const filas = {};
(entrada.botones || []).forEach((viaje) => {
  const accion = stub({ innerHTML: '<button type="button" class="ws-btn" data-cotizar="' + viaje + '">Cotizar</button>' });
  const estado = stub({ textContent: "Recibida" });
  const fila = stub({ dataset: { viaje }, querySelector(sel) { return sel === ".ws-accion" ? accion : sel === ".ws-estado" ? estado : null; } });
  const boton = stub({ dataset: { cotizar: viaje }, closest() { return fila; } });
  filas[viaje] = { fila, accion, estado, boton };
});
const document = {
  getElementById: (id) => (ids.has(id) ? elemento(id) : null),
  querySelectorAll: (sel) => (sel === "button[data-cotizar]" ? Object.values(filas).map((f) => f.boton) : []),
  querySelector: (sel) => { const m = /^tr\[data-viaje="(.*)"\]$/.exec(sel); return m && filas[m[1]] ? filas[m[1]].fila : null; },
  addEventListener() {},
};
const window = { location: { reload() {} }, addEventListener() {} };

const llamadas = [];
function responder(method, args) {
  if (method === "enfa_marketplace.portal.comision_para_tarifa") return entrada.comision || { mostrar: false };
  if (method === "enfa_marketplace.api.cotizaciones.cotizar") {
    return { ok: true, cotizacion: "COT-2027-00001", actualizada: false, viaje: args.viaje, status: "Enviada", mi_cotizacion: { name: "COT-2027-00001", status: "Enviada", ingreso: 975 }, fila: { estado: "Cotizada", estado_etiqueta: "Con ofertas", accion: "cotizado" } };
  }
  return {};
}
const frappe = { call: ({ method, args }) => { llamadas.push({ method, args }); return new Deferred().resolve({ message: responder(method, args) }); } };
const setTimeoutInmediato = (fn) => { fn(); return 0; };
const clearTimeoutNulo = () => {};

new Function("window", "document", "frappe", "setTimeout", "clearTimeout", code)(window, document, frappe, setTimeoutInmediato, clearTimeoutNulo);

// --- the scenario ---------------------------------------------------------------------------------------------------
const salida = {};
const form = elemento("cotizar-form");
const viaje = (entrada.botones || [])[0];
const foto = (nombre, extra) => { salida[nombre] = Object.assign({ form_oculto: form.hidden, llamadas: llamadas.map((l) => l.method), msg: elemento("cotizar-msg").textContent, aviso_oculto: elemento("cotizar-aviso").hidden, aviso_html: elemento("cotizar-aviso").innerHTML, viaje_txt: elemento("cotizar-viaje").textContent }, extra || {}); };
foto("inicio");
if (viaje) {
  // 1. "Cotizar" on a row opens the inline form for that trip
  filas[viaje].boton.fire("click");
  foto("abierto");
  // 2. a price with the vehicle chosen asks the fee preview (with the slug and the vehicle)
  llamadas.length = 0;
  elemento("cotizar-vehiculo").value = "TST-V5-1";
  elemento("cotizar-tarifa").value = "1000";
  elemento("cotizar-tarifa").fire("input");
  foto("tarifa", { args: llamadas.map((l) => l.args) });
  // 3. an empty price is refused before any call
  llamadas.length = 0;
  elemento("cotizar-tarifa").value = "";
  form.fire("submit");
  foto("vacio");
  // 4. the bid: the call carries the trip, the price, the vehicle, the note and the slug; the row repaints as Cotizado
  llamadas.length = 0;
  elemento("cotizar-tarifa").value = "1000";
  elemento("cotizar-obs").value = "nota";
  form.fire("submit");
  foto("enviado", { args: llamadas.map((l) => l.args), accion_html: filas[viaje].accion.innerHTML, estado_txt: filas[viaje].estado.textContent });
  // 5. Cancelar hides the form
  filas[viaje].boton.fire("click");
  elemento("cotizar-cancelar").fire("click");
  foto("cancelado");
}
process.stdout.write(JSON.stringify(salida));
