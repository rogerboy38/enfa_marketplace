#!/usr/bin/env node
// Test harness of the Gastos page script (tests/test_panel_gastos.py, Phase 2E, instructions-27010108): runs the inline
// script of /transportista/<slug>/gastos under node with a minimal DOM and a frappe.call stub, replays the fixed-costs
// scenario (the seven concepts with empty amounts, a typed amount, the save that sends only the rows with content, the
// refresh from the server, the mark that clears when an edit is undone by hand and stays when an amount is typed while the
// save runs, a row removed, a row added, a save whose repaint from the server fails: the PR #25 review, instructions-27010201)
// and prints what happened as JSON. Never shipped to the browser.
//
//   node gastos_arnes.js <pagina.js> <entrada.json>     entrada = {"ids": [ids present in the page], "ocultos": [ids rendered hidden], "datos": the page payload}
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

const elementos = {};
function elemento(id) {
  if (!elementos[id]) {
    elementos[id] = {
      id, listeners: {}, innerHTML: "", textContent: "", value: "", disabled: false, hidden: ocultos.has(id), dataset: {},
      addEventListener(tipo, fn) { (this.listeners[tipo] = this.listeners[tipo] || []).push(fn); },
      fire(tipo, ev) { (this.listeners[tipo] || []).forEach((fn) => fn(ev || { target: { dataset: {} }, preventDefault() {} })); },
      closest() { return null; }, querySelector() { return null; }, querySelectorAll() { return []; },
    };
  }
  return elementos[id];
}
const document = { getElementById: (id) => (ids.has(id) ? elemento(id) : null), querySelector: () => null, querySelectorAll: () => [], addEventListener() {} };
const window = { addEventListener() {} };

// the server side, as far as the scenario needs it: the rows it holds and the monthly total
const servidor = { filas: (entrada.datos.fijos.filas || []).filter((f) => f.guardada).map((f) => ({ concepto: f.concepto, descripcion: f.descripcion || null, importe_mensual: f.importe_mensual === "" ? 0 : Number(f.importe_mensual), notas: f.notas || null })) };
const total = () => servidor.filas.reduce((s, f) => s + Number(f.importe_mensual || 0), 0);
const llamadas = [];
function responder(method, args) {
  if (method === "enfa_marketplace.api.gastos.guardar_gastos_fijos") {
    if (args.filas != null) servidor.filas = JSON.parse(args.filas).map((f) => ({ concepto: f.concepto, descripcion: f.descripcion || null, importe_mensual: f.importe_mensual === "" ? 0 : Number(f.importe_mensual), notas: f.notas || null }));
    return { ok: true, filas: servidor.filas.length, total_mensual: total() };
  }
  if (method === "enfa_marketplace.api.gastos.gastos_fijos") return { filas: servidor.filas.map((f) => Object.assign({}, f)), total_mensual: total(), km_por_dia: 500, km_por_dia_fuente: "plataforma" };
  return {};
}
let diferir = false;
const pendientes = [];  // answers held back while `diferir` is on (the save in flight)
let fallarLectura = false;  // the next read of the rows fails: the save worked, the repaint did not (PR #25 review)
const frappe = { call: ({ method, args }) => {
  llamadas.push({ method, args });
  const d = new Deferred();
  if (fallarLectura && method === "enfa_marketplace.api.gastos.gastos_fijos") { fallarLectura = false; return d.reject({ _server_messages: "" }); }
  const respuesta = { message: responder(method, args) };
  if (diferir && method === "enfa_marketplace.api.gastos.guardar_gastos_fijos") pendientes.push(() => d.resolve(respuesta)); else d.resolve(respuesta);
  return d;
} };

new Function("window", "document", "frappe", code)(window, document, frappe);

// --- the scenario ---------------------------------------------------------------------------------------------------
const salida = {};
const tabla = elemento("gf-tabla");
const filasEn = (html) => (html.match(/<tr data-fila=/g) || []).length;
const conImporte = (html) => (html.match(/data-c="importe_mensual" value="[0-9]/g) || []).length;
function foto(nombre, extra) {
  salida[nombre] = Object.assign({
    llamadas: llamadas.map((l) => l.method), filas: filasEn(tabla.innerHTML), con_importe: conImporte(tabla.innerHTML),
    tiene_30000: tabla.innerHTML.includes('value="30000"'), tiene_1500: tabla.innerHTML.includes('value="1500"'),
    sucio_visible: !elemento("gf-sucios").hidden, msg: elemento("gf-msg").textContent, resultado: elemento("gf-resultado").innerHTML,
    total: elemento("gf-total").textContent, servidor: servidor.filas.map((f) => [f.concepto, f.importe_mensual]),
  }, extra || {});
}
const teclear = (fila, campo, valor) => tabla.fire("input", { target: { dataset: { g: String(fila), c: campo }, value: valor } });
const quitar = (fila) => tabla.fire("click", { target: { dataset: {}, closest: () => ({ dataset: { del: String(fila) } }) } });
foto("inicio");
// 1. a typed amount on Pagos (row 1): the mark, no call
teclear(1, "importe_mensual", "1500");
foto("tras_teclear");
// 2. save: only the rows with content travel, the table repaints from the server, the mark clears
llamadas.length = 0;
elemento("gf-guardar").fire("click");
foto("tras_guardar", { enviadas: llamadas[0] ? JSON.parse(llamadas[0].args.filas).map((f) => [f.concepto, f.importe_mensual]) : null });
// 3. an edit undone by hand clears the mark
teclear(1, "importe_mensual", "1600");
foto("editado");
teclear(1, "importe_mensual", "1500");
foto("deshecho");
// 4. an amount typed while the save runs: the server holds the sent value, the table keeps the later one, the mark stays
diferir = true; llamadas.length = 0;
teclear(0, "importe_mensual", "31000");
elemento("gf-guardar").fire("click");
teclear(0, "importe_mensual", "32000");
pendientes.splice(0).forEach((fn) => fn());
diferir = false;
foto("editado_durante_guardado", { tiene_32000: tabla.innerHTML.includes('value="32000"') });
llamadas.length = 0;
elemento("gf-guardar").fire("click");
foto("reguardado");
// 5. the first row (Seguro) removed and saved: the server drops it, the concept comes back as an empty row
llamadas.length = 0;
quitar(0);
foto("quitada");
elemento("gf-guardar").fire("click");
foto("quitada_guardada", { enviadas: llamadas[0] ? JSON.parse(llamadas[0].args.filas).map((f) => [f.concepto, f.importe_mensual]) : null });
// 6. a row added then removed again: the table is as saved
elemento("gf-add").fire("click");
foto("agregada");
quitar(7);
foto("agregada_quitada");
// 7. the save works but the repaint fails (PR #25 review): the message reports the save and the failed repaint, the sent rows
//    count as saved (no mark), the next save repaints as usual
llamadas.length = 0;
teclear(1, "importe_mensual", "1700");
fallarLectura = true;
elemento("gf-guardar").fire("click");
foto("guardado_sin_refresco");
llamadas.length = 0;
elemento("gf-guardar").fire("click");
foto("tras_refresco_fallido", { tiene_1700: tabla.innerHTML.includes('value="1700"') });
process.stdout.write(JSON.stringify(salida));
