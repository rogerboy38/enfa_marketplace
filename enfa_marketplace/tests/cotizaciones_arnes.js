#!/usr/bin/env node
// Test harness of the Cotizaciones Abiertas script of /transportista/<slug>/admin (tests/test_panel_cotizaciones.py,
// Phase 2C; the 2E carries 4a / 4b of instructions-27010108): runs the page's inline script under node with a minimal DOM
// (the inline bid form by id, the quote rows with their "Cotizar" or "Modificar cotización enviada" buttons), a frappe.call
// stub whose answers can be held back (a bid answered late, after the next quote was opened: the PR #25 review,
// instructions-27010201) and queued timers (the debounce of the fee preview and the delayed close of the form fire only when
// the scenario says so), replays the bid scenario and prints what happened as JSON. Never shipped to the browser.
//
//   node cotizaciones_arnes.js <pagina.js> <entrada.json>   entrada = {"ids": [ids in the page], "ocultos": [ids rendered hidden], "botones": [trip ids with a Cotizar button: the first is bid on, the second opened right after it (4b)], "modificar": [trip ids with the modify button (4a)], "comision": <answer of comision_para_tarifa>}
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

// minimal DOM: stubs by id, the quote rows (tr[data-viaje]) with an action cell and a state pill, the row buttons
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
function fila(viaje, tipo) {
  const accion = stub({ innerHTML: tipo === "modificar"
    ? '<span class="ws-badge ws-badge--ok">Cotizado</span> <button type="button" class="ws-btn" data-modificar="' + viaje + '">Modificar cotización enviada</button>'
    : '<button type="button" class="ws-btn" data-cotizar="' + viaje + '">Cotizar</button>' });
  const estado = stub({ textContent: tipo === "modificar" ? "Con ofertas" : "Recibida" });
  const tr = stub({ dataset: { viaje }, querySelector(sel) { return sel === ".ws-accion" ? accion : sel === ".ws-estado" ? estado : null; } });
  const boton = stub({ dataset: tipo === "modificar" ? { modificar: viaje } : { cotizar: viaje }, closest() { return tr; } });
  filas[viaje] = { fila: tr, accion, estado, boton, tipo };
}
(entrada.botones || []).forEach((v) => fila(v, "cotizar"));
(entrada.modificar || []).forEach((v) => fila(v, "modificar"));
const porTipo = (tipo) => Object.values(filas).filter((f) => f.tipo === tipo).map((f) => f.boton);
const document = {
  getElementById: (id) => (ids.has(id) ? elemento(id) : null),
  querySelectorAll: (sel) => (sel === "button[data-cotizar]" ? porTipo("cotizar") : sel === "button[data-modificar]" ? porTipo("modificar") : []),
  querySelector: (sel) => { const m = /^tr\[data-viaje="(.*)"\]$/.exec(sel); return m && filas[m[1]] ? filas[m[1]].fila : null; },
  addEventListener() {},
};
const window = { location: { reload() {} }, addEventListener() {} };

const llamadas = [];
function responder(method, args) {
  if (method === "enfa_marketplace.portal.comision_para_tarifa") return entrada.comision || { mostrar: false };
  if (method === "enfa_marketplace.api.cotizaciones.cotizar") {
    const actualizada = (entrada.modificar || []).includes(args.viaje);
    return { ok: true, cotizacion: "COT-2027-00001", actualizada, viaje: args.viaje, status: "Enviada", mi_cotizacion: { name: "COT-2027-00001", status: "Enviada", ingreso: 975 },
             fila: { estado: "Cotizada", estado_etiqueta: "Con ofertas", accion: "cotizado", viaje_abierto: true } };
  }
  return {};
}
let diferir = false;
const pendientes = [];  // bids whose answer is held back while `diferir` is on: each answers (ok) or fails (error) when the scenario says
const frappe = { call: ({ method, args }) => {
  llamadas.push({ method, args });
  const d = new Deferred(), respuesta = { message: responder(method, args) };
  if (diferir && method === "enfa_marketplace.api.cotizaciones.cotizar") pendientes.push({ ok: () => d.resolve(respuesta), error: (e) => d.reject(e) });
  else d.resolve(respuesta);
  return d;
} };
// queued timers: the scenario decides when the debounce of the preview (400 ms) and the delayed close of the form (1.2 s) fire
const temporizadores = [];
let siguienteId = 0;
const setTimeoutEnCola = (fn, ms) => { const id = ++siguienteId; temporizadores.push({ id, fn, ms }); return id; };
const clearTimeoutEnCola = (id) => { const i = temporizadores.findIndex((t) => t.id === id); if (i >= 0) temporizadores.splice(i, 1); };
const correr = () => { temporizadores.splice(0).forEach((t) => t.fn()); };

new Function("window", "document", "frappe", "setTimeout", "clearTimeout", code)(window, document, frappe, setTimeoutEnCola, clearTimeoutEnCola);

// --- the scenario ---------------------------------------------------------------------------------------------------
const salida = {};
const form = elemento("cotizar-form");
const [viaje, otro] = entrada.botones || [];
const modificar = (entrada.modificar || [])[0];
const foto = (nombre, extra) => {
  salida[nombre] = Object.assign({
    form_oculto: form.hidden, llamadas: llamadas.map((l) => l.method), msg: elemento("cotizar-msg").textContent, aviso_oculto: elemento("cotizar-aviso").hidden,
    aviso_html: elemento("cotizar-aviso").innerHTML, viaje_txt: elemento("cotizar-viaje").textContent, modo_oculto: elemento("cotizar-modo").hidden,
    boton_txt: elemento("cotizar-enviar").textContent, tarifa_valor: elemento("cotizar-tarifa").value, temporizadores: temporizadores.length,
  }, extra || {});
};
foto("inicio");
if (viaje) {
  // 1. "Cotizar" on a row opens the inline form for that trip
  filas[viaje].boton.fire("click");
  foto("abierto");
  // 2. a price with the vehicle chosen asks the fee preview once the debounce fires (with the slug and the vehicle)
  llamadas.length = 0;
  elemento("cotizar-vehiculo").value = "TST-V5-1";
  elemento("cotizar-tarifa").value = "1000";
  elemento("cotizar-tarifa").fire("input");
  correr();
  foto("tarifa", { args: llamadas.map((l) => l.args) });
  // 3. an empty price is refused before any call
  llamadas.length = 0;
  elemento("cotizar-tarifa").value = "";
  form.fire("submit");
  foto("vacio");
  // 4. the bid: the call carries the trip, the price, the vehicle, the note and the slug; the row repaints as Cotizado with the
  //    modify button; the close of the form waits for its timer
  llamadas.length = 0;
  elemento("cotizar-tarifa").value = "1000";
  elemento("cotizar-obs").value = "nota";
  form.fire("submit");
  foto("enviado", { args: llamadas.map((l) => l.args), accion_html: filas[viaje].accion.innerHTML, estado_txt: filas[viaje].estado.textContent });
  correr();
  foto("cerrado_tras_enviar");
  // 5. (4b) a bid, then "Cotizar" on the next quote and a price typed before the delayed close fires: the form stays, with the price
  if (otro) {
    filas[viaje].boton.fire("click");
    elemento("cotizar-tarifa").value = "1000";
    form.fire("submit");
    filas[otro].boton.fire("click");
    elemento("cotizar-tarifa").value = "2000";
    correr();
    foto("carrera");
    elemento("cotizar-cancelar").fire("click");
  }
  // 5b. (4b, PR #25 review) the answer of a bid arrives after the carrier opened the next quote and typed its price: the bid's
  //     row repaints, but no message and no close timer reach the newer form, and its price stays
  if (otro) {
    llamadas.length = 0;
    filas[viaje].boton.fire("click");
    elemento("cotizar-tarifa").value = "1000";
    diferir = true;
    form.fire("submit");
    diferir = false;
    foto("tardia_pendiente", { pendientes: pendientes.length });
    filas[otro].boton.fire("click");
    elemento("cotizar-tarifa").value = "2000";
    foto("tardia_otro_abierto");
    pendientes.splice(0).forEach((p) => p.ok());
    foto("tardia_respondida", { accion_html: filas[viaje].accion.innerHTML, enviar_deshabilitado: elemento("cotizar-enviar").disabled });
    correr();
    foto("tardia_tras_correr");
    // the same with an error answer: the message is shown and names the bid's trip; the newer form stays as it was
    llamadas.length = 0;
    filas[viaje].boton.fire("click");
    elemento("cotizar-tarifa").value = "1000";
    diferir = true;
    form.fire("submit");
    diferir = false;
    filas[otro].boton.fire("click");
    elemento("cotizar-tarifa").value = "2500";
    pendientes.splice(0).forEach((p) => p.error({ _server_messages: JSON.stringify([JSON.stringify({ message: "Prueba de error" })]) }));
    foto("tardia_error");
    correr();
    foto("tardia_error_tras_correr");
    // and a late answer with no other opening behaves as an instant one: the message, then the close
    llamadas.length = 0;
    filas[viaje].boton.fire("click");
    elemento("cotizar-tarifa").value = "1000";
    diferir = true;
    form.fire("submit");
    diferir = false;
    pendientes.splice(0).forEach((p) => p.ok());
    foto("tardia_misma");
    correr();
    foto("tardia_misma_cerrada");
  }
  // 6. (4a) "Modificar cotización enviada" opens the form for that trip in its mode, the price empty; the same endpoint updates the bid
  if (modificar) {
    llamadas.length = 0;
    filas[modificar].boton.fire("click");
    foto("modificar");
    elemento("cotizar-vehiculo").value = "TST-V5-1";
    elemento("cotizar-tarifa").value = "1200";
    form.fire("submit");
    foto("modificado", { args: llamadas.map((l) => l.args), accion_html: filas[modificar].accion.innerHTML });
    correr();
    foto("cerrado_tras_modificar");
  }
  // 7. Cancelar hides the form
  filas[viaje].boton.fire("click");
  elemento("cotizar-cancelar").fire("click");
  foto("cancelado");
}
process.stdout.write(JSON.stringify(salida));
