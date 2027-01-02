#!/usr/bin/env node
// Test harness of the flete detail page script (tests/test_panel_fletes.py, TestScripts; instructions-26123103): runs the
// inline script of /transportista/<slug>/flete/<viaje> under node with a minimal DOM and a frappe.call stub, replays the F3
// scenario of Comet's PR #22 review (a typed cost row must survive "Guardar datos"; Asignar and Avanzar must ask before
// reloading) and the 2C carries a–c of instructions-27010101 (an amount typed while the save runs, Caja typed but not saved,
// a new row removed again) plus the 2E carries 6 / 7 of instructions-27010108 (Caja typed while the save runs, undone by hand),
// and prints what happened as JSON. Never shipped to the browser.
//
//   node flete_arnes.js <pagina.js> <entrada.json>     entrada = {"ids": [ids present in the page], "ocultos": [ids rendered hidden], "datos": the detail payload}
"use strict";
const fs = require("fs");

const [, , scriptPath, inputPath] = process.argv;
const code = fs.readFileSync(scriptPath, "utf8");
const entrada = JSON.parse(fs.readFileSync(inputPath, "utf8"));
const ids = new Set(entrada.ids || []);
const ocultos = new Set(entrada.ocultos || []);  // ids rendered with the `hidden` attribute
const datos0 = entrada.datos || {};

// jQuery-like deferred: frappe.call answers one of these (then / done / fail / always)
class Deferred {
  constructor() { this.state = "pending"; this.value = undefined; this.cbs = []; }
  _settle(state, value) {
    if (this.state !== "pending") return this;
    this.state = state; this.value = value;
    const cbs = this.cbs; this.cbs = [];
    cbs.forEach((cb) => cb());
    return this;
  }
  resolve(v) { return this._settle("ok", v); }
  reject(e) { return this._settle("err", e); }
  _on(cb) { if (this.state === "pending") this.cbs.push(cb); else cb(); }
  then(ok, err) {
    const d = new Deferred();
    this._on(() => {
      try {
        if (this.state === "ok") {
          const r = ok ? ok(this.value) : this.value;
          if (r && typeof r.then === "function") r.then((v) => d.resolve(v), (e) => d.reject(e)); else d.resolve(r);
        } else if (err) { d.resolve(err(this.value)); } else { d.reject(this.value); }
      } catch (e) { d.reject(e); }
    });
    return d;
  }
  done(fn) { this._on(() => { if (this.state === "ok") fn(this.value); }); return this; }
  fail(fn) { this._on(() => { if (this.state === "err") fn(this.value); }); return this; }
  always(fn) { this._on(() => fn(this.value)); return this; }
}

// minimal DOM: one stub per id the page really has (getElementById answers null for the rest, as a browser would)
const elementos = {};
function elemento(id) {
  if (!elementos[id]) {
    elementos[id] = {
      id, listeners: {}, innerHTML: "", textContent: "", value: "", disabled: false, hidden: ocultos.has(id), className: "", required: false, dataset: {}, files: null,
      addEventListener(tipo, fn) { (this.listeners[tipo] = this.listeners[tipo] || []).push(fn); },
      fire(tipo, ev) { (this.listeners[tipo] || []).forEach((fn) => fn(ev || { target: { dataset: {} }, preventDefault() {} })); },
      closest() { return null; }, querySelector() { return null; }, querySelectorAll() { return []; },
      classList: { add() {}, remove() {}, toggle() {} },
    };
  }
  return elementos[id];
}
const document = { getElementById: (id) => (ids.has(id) ? elemento(id) : null), querySelector: () => null, querySelectorAll: () => [], addEventListener() {} };

let recargas = 0, confirmaciones = 0, respuestaConfirm = false;
const window = {
  location: { reload: () => { recargas += 1; } },
  confirm: () => { confirmaciones += 1; return respuestaConfirm; },
  addEventListener() {},
};

// the server side, as far as the scenario needs it
const servidor = { gastos: [], caja: null };
const llamadas = [];
function responder(method, args) {
  if (method === "enfa_marketplace.api.gastos.guardar_gastos_viaje") {
    if (args.filas != null) {
      servidor.gastos = JSON.parse(args.filas).map((f) => ({ concepto: f.concepto, modo: f.modo, importe: f.importe === "" ? 0 : Number(f.importe), notas: f.notas || null }));
    }
    if (args.caja != null) servidor.caja = args.caja;
    return { ok: true, filas: servidor.gastos.length };
  }
  if (method === "enfa_marketplace.api.fletes.flete") return Object.assign({}, datos0, { gastos: servidor.gastos.slice(), caja: servidor.caja });
  if (method === "enfa_marketplace.api.fletes.mover_flete") return { ok: true, viaje: datos0.viaje, estado_operativo: args.destino, sub_estado_etiqueta: null, avisos: [] };
  if (method === "enfa_marketplace.api.conductores.asignar_conductor") return { ok: true, viaje: datos0.viaje, conductor: args.conductor || null, nombre: args.conductor ? "Operador" : null, avisos: [] };
  return {};
}
let diferir = false;
const pendientes = [];  // answers held back while `diferir` is on (the save in flight of carry a)
const frappe = { call: ({ method, args }) => { llamadas.push({ method, args }); const d = new Deferred(); const respuesta = { message: responder(method, args) }; if (diferir && method === "enfa_marketplace.api.gastos.guardar_gastos_viaje") pendientes.push(() => d.resolve(respuesta)); else d.resolve(respuesta); return d; } };
const setTimeoutInmediato = (fn) => { fn(); return 0; };
class FileReader {}

new Function("window", "document", "frappe", "setTimeout", "FileReader", "localStorage", code)(window, document, frappe, setTimeoutInmediato, FileReader, undefined);

// --- the scenario ---------------------------------------------------------------------------------------------------
const salida = {};
function foto(nombre, extra) {
  salida[nombre] = Object.assign({
    llamadas: llamadas.map((l) => l.method), recargas, confirmaciones,
    tabla_tiene_500: elemento("fd-gastos").innerHTML.includes('value="500"'),
    sucio_visible: !elemento("fd-gastos-sucios").hidden, datos_sucio_visible: !elemento("fd-datos-sucios").hidden,
    msg_costo: elemento("fd-costo-msg").innerHTML,
    msg_datos: elemento("fd-datos-msg").textContent, msg_estado: elemento("fd-estado-msg").innerHTML, msg_operador: elemento("fd-operador-msg").textContent,
  }, extra || {});
}
foto("inicio");
// 1. a new row with a 500 cost, typed but not saved
elemento("fd-gasto-add").fire("click");
elemento("fd-gastos").fire("input", { target: { dataset: { g: "0", c: "importe" }, value: "500" } });
foto("tras_teclear");
// 2. "Guardar datos" (caja and the dates): the refresh must keep the typed row
elemento("fd-caja").value = "CAJA-1"; elemento("fd-carga").value = "2026-12-20T10:00"; elemento("fd-descarga").value = "";
llamadas.length = 0;
elemento("fd-guardar-datos").fire("click");
foto("tras_datos", { args_guardar: llamadas[0] ? llamadas[0].args : null });
// 3. Avanzar and Asignar with the unsaved row: the carrier says no → nothing happens
respuestaConfirm = false; llamadas.length = 0;
elemento("fd-siguiente").value = "Cargado";
elemento("fd-avanzar").fire("click");
foto("avanzar_cancelado");
llamadas.length = 0;
elemento("fd-conductor").value = "HR-DRI-2026-00001";
elemento("fd-asignar").fire("click");
foto("asignar_cancelado");
// 4. the carrier says yes → the action runs and the page reloads
respuestaConfirm = true; llamadas.length = 0;
elemento("fd-asignar").fire("click");
foto("asignar_aceptado");
// 5. "Guardar gastos": the row reaches the server and the table is clean again
llamadas.length = 0;
elemento("fd-guardar-gastos").fire("click");
foto("tras_guardar_gastos", { filas_enviadas: llamadas[0] ? llamadas[0].args.filas : null, servidor: servidor.gastos });
// 6. a clean table: Avanzar runs without asking
llamadas.length = 0;
elemento("fd-avanzar").fire("click");
foto("avanzar_limpio");
// 7. (carry c) a new row added and removed again: the table is as saved, the mark clears
llamadas.length = 0;
elemento("fd-gasto-add").fire("click");
foto("fila_nueva");
elemento("fd-gastos").fire("click", { target: { dataset: {}, closest: () => ({ dataset: { del: "1" } }) } });
foto("fila_nueva_quitada");
// 8. (carry a) an amount typed while "Guardar gastos" is still running is not lost: the server holds the sent 550, the
//    table keeps the later 600 and the mark stays until the next save
diferir = true; llamadas.length = 0;
elemento("fd-gastos").fire("input", { target: { dataset: { g: "0", c: "importe" }, value: "550" } });
elemento("fd-guardar-gastos").fire("click");
elemento("fd-gastos").fire("input", { target: { dataset: { g: "0", c: "importe" }, value: "600" } });
pendientes.splice(0).forEach((fn) => fn());
diferir = false;
foto("editado_durante_guardado", { servidor: servidor.gastos, tabla_tiene_600: elemento("fd-gastos").innerHTML.includes('value="600"'), filas_enviadas: llamadas[0] ? llamadas[0].args.filas : null });
llamadas.length = 0;
elemento("fd-guardar-gastos").fire("click");
foto("reguardado", { servidor: servidor.gastos });
// 9. (carry b) Caja typed but not saved: Asignar asks first; "Guardar datos" clears the mark and Asignar then runs
respuestaConfirm = false; llamadas.length = 0;
elemento("fd-caja").value = "CAJA-2"; elemento("fd-caja").fire("input");
foto("caja_tecleada");
elemento("fd-asignar").fire("click");
foto("asignar_con_caja_sucia");
llamadas.length = 0;
elemento("fd-guardar-datos").fire("click");
foto("caja_guardada", { caja_servidor: servidor.caja });
llamadas.length = 0;
elemento("fd-asignar").fire("click");
foto("asignar_tras_guardar");
// 10. (2E carry 6, instructions-27010108) Caja typed while "Guardar datos" runs: the server holds the sent value, the input keeps
//     the later one and the mark stays until the next save
diferir = true; llamadas.length = 0;
elemento("fd-caja").value = "CAJA-3"; elemento("fd-caja").fire("input");
elemento("fd-guardar-datos").fire("click");
elemento("fd-caja").value = "CAJA-4"; elemento("fd-caja").fire("input");
pendientes.splice(0).forEach((fn) => fn());
diferir = false;
foto("caja_editada_durante_guardado", { caja_servidor: servidor.caja, caja_input: elemento("fd-caja").value });
// 11. (2E carry 7) undoing by hand clears the mark; typing again sets it
elemento("fd-caja").value = "CAJA-3"; elemento("fd-caja").fire("input");
foto("caja_deshecha");
elemento("fd-caja").value = "CAJA-5"; elemento("fd-caja").fire("input");
foto("caja_retecleada");
process.stdout.write(JSON.stringify(salida));
