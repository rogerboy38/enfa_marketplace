/* ENFA / Kordinia quote widget loader (instructions-26121713/14). Served by
   enfa_marketplace.api.public.cotizador_js, which wraps this file and passes the carrier config as ENFA_COTIZADOR
   ({slug, base, origen, nombre, color}, or null for an unknown slug).

   On the carrier's site:
     <div id="enfa-cotizador"></div>   (optional: hero form here; another element with data-hero="#selector")
     <script src="https://<server>/api/method/enfa_marketplace.api.public.cotizador_js?transportista=<slug>" async></script>
   data-burbuja="0" on the script turns the floating bubble off.

   The widget page (/widget/cotizar?embed=1) runs inside iframes, so the carrier's CSS and ours never mix; the
   bubble lives in a Shadow DOM. The iframes post {fuente: "enfa-cotizador", accion: "altura" | "cerrar"}. */
"use strict";
var script = document.currentScript;
if (!ENFA_COTIZADOR) {
	if (window.console) console.warn("ENFA cotizador: transportista no encontrado o página pública desactivada.");
	return;
}
var cfg = ENFA_COTIZADOR;
window.__enfaCotizador = window.__enfaCotizador || {};
if (window.__enfaCotizador[cfg.slug]) return;  // snippet pasted twice
window.__enfaCotizador[cfg.slug] = true;

var heroSel = (script && script.getAttribute("data-hero")) || "#enfa-cotizador";
var conBurbuja = !script || script.getAttribute("data-burbuja") !== "0";
var iframes = [];

function urlWidget(modo) {
	return cfg.base + "/widget/cotizar?transportista=" + encodeURIComponent(cfg.slug) + "&embed=1&modo=" + modo;
}
function nuevoIframe(modo, titulo) {
	var i = document.createElement("iframe");
	i.src = urlWidget(modo);
	i.title = titulo;
	i.loading = "lazy";
	i.setAttribute("allow", "clipboard-write");
	i.style.cssText = "display:block;width:100%;border:0;background:transparent;";
	iframes.push(i);
	return i;
}

function montarHero() {
	var mount;
	try { mount = document.querySelector(heroSel); } catch (e) { mount = null; }
	if (!mount) return;
	var i = nuevoIframe("hero", "Cotizador de fletes de " + cfg.nombre);
	i.style.height = "780px";
	i.style.maxWidth = "720px";
	i.style.margin = "0 auto";
	mount.appendChild(i);
}

var panel, launcher, popupIframe, abierto = false;
function montarBurbuja() {
	var host = document.createElement("div");
	host.setAttribute("data-enfa-cotizador", cfg.slug);
	document.body.appendChild(host);
	var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;
	root.innerHTML =
		"<style>" +
		":host{all:initial}" +
		".wr{position:fixed;right:36px;bottom:calc(20px + env(safe-area-inset-bottom,0px));z-index:2147483000;" +
		"--brand:" + cfg.color + ";--navy:#0B2A4A;--danger:#D92D20;font-family:Manrope,system-ui,-apple-system,'Segoe UI',sans-serif}" +
		".launcher{position:relative;width:62px;height:62px;border-radius:50%;border:0;cursor:pointer;padding:0;" +
		"background:var(--brand);color:#fff;display:grid;place-items:center;" +
		"box-shadow:0 12px 30px rgba(16,28,44,.28),0 3px 10px rgba(16,28,44,.18)}" +
		".launcher:hover{transform:translateY(-2px)}" +
		".launcher .ic-close{display:none}.launcher.open .ic-open{display:none}.launcher.open .ic-close{display:block}" +
		".pulse{position:absolute;inset:0;border-radius:50%;border:2px solid var(--brand);opacity:.55;" +
		"animation:p 2.4s ease-out infinite;pointer-events:none}" +
		"@keyframes p{0%{transform:scale(1);opacity:.55}70%{transform:scale(1.45);opacity:0}100%{opacity:0}}" +
		"@media (prefers-reduced-motion:reduce){.pulse{display:none}}" +
		".arch{position:absolute;left:50%;bottom:calc(100% - 14px);transform:translateX(-50%);width:124px;height:58px;" +
		"overflow:visible;pointer-events:none}" +
		".arch text{font-family:Fredoka,Manrope,sans-serif;font-size:19px;font-weight:700;letter-spacing:.5px;fill:#fff;" +
		"stroke:var(--navy);stroke-width:5px;paint-order:stroke;filter:drop-shadow(0 2px 3px rgba(11,42,74,.35))}" +
		".badge{position:absolute;top:-3px;right:-3px;width:23px;height:23px;border-radius:50%;background:var(--danger);" +
		"color:#fff;font-size:13px;font-weight:800;display:grid;place-items:center;border:2.5px solid #fff;box-sizing:border-box}" +
		".launcher.open .arch,.launcher.open .badge,.launcher.open .pulse{display:none}" +
		".panel{position:absolute;right:0;bottom:calc(100% + 14px);width:min(400px,calc(100vw - 24px));" +
		"height:min(720px,calc(100dvh - 130px));border-radius:20px;overflow:hidden;background:#fff;" +
		"box-shadow:0 18px 44px rgba(16,28,44,.16),0 3px 10px rgba(16,28,44,.10)}" +
		".panel[hidden]{display:none}.panel iframe{height:100%!important}" +
		"@media (max-width:640px){.wr{right:32px;bottom:calc(14px + env(safe-area-inset-bottom,0px))}" +
		".launcher{width:58px;height:58px}.arch{width:112px;height:52px}" +
		".panel{width:min(400px,calc(100vw - 44px));height:min(720px,calc(100dvh - 118px))}}" +
		"</style>" +
		"<div class='wr'><div class='panel' hidden></div>" +
		"<button type='button' class='launcher' aria-label='Abrir cotizador de fletes' aria-expanded='false' title='Cotizar'>" +
		"<span class='pulse' aria-hidden='true'></span>" +
		"<svg class='ic-open' width='27' height='27' viewBox='0 0 24 24' aria-hidden='true'><path fill='currentColor' d='M12 2.8C6.6 2.8 2.2 6.7 2.2 11.5c0 2.7 1.4 5.1 3.7 6.7L4.7 22l4.2-2.1c1 .3 2 .4 3.1.4 5.4 0 9.8-3.9 9.8-8.8S17.4 2.8 12 2.8z'/>" +
		"<text x='12' y='15.6' text-anchor='middle' font-family='Manrope,sans-serif' font-size='11' font-weight='800' fill='" + cfg.color + "'>$</text></svg>" +
		"<svg class='ic-close' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.6' stroke-linecap='round' aria-hidden='true'><path d='M18 6 6 18M6 6l12 12'/></svg>" +
		"<svg class='arch' viewBox='0 0 124 58' aria-hidden='true'><defs><path id='enfaArc' d='M7 52 Q62 -8 117 52' fill='none'></path></defs>" +
		"<text><textPath href='#enfaArc' startOffset='50%' text-anchor='middle'>Cotiza aquí</textPath></text></svg>" +
		"<span class='badge' aria-hidden='true'>1</span></button></div>";
	panel = root.querySelector(".panel");
	launcher = root.querySelector(".launcher");
	launcher.addEventListener("click", function () { abierto ? cerrar() : abrir(); });
	document.addEventListener("keydown", function (e) { if (e.key === "Escape" && abierto) cerrar(); });
}
function abrir() {
	if (!popupIframe) {
		popupIframe = nuevoIframe("popup", "Cotizador de fletes de " + cfg.nombre);
		popupIframe.loading = "eager";
		panel.appendChild(popupIframe);
	}
	abierto = true;
	panel.hidden = false;
	launcher.classList.add("open");
	launcher.setAttribute("aria-expanded", "true");
	launcher.setAttribute("aria-label", "Cerrar cotizador");
}
function cerrar() {
	abierto = false;
	panel.hidden = true;
	launcher.classList.remove("open");
	launcher.setAttribute("aria-expanded", "false");
	launcher.setAttribute("aria-label", "Abrir cotizador de fletes");
}

window.addEventListener("message", function (e) {
	if (e.origin !== cfg.origen) return;
	var d = e.data;
	if (!d || d.fuente !== "enfa-cotizador") return;
	if (d.accion === "cerrar" && abierto) cerrar();
	if (d.accion === "altura") {
		for (var n = 0; n < iframes.length; n++) {
			if (iframes[n].contentWindow === e.source && iframes[n] !== popupIframe) {
				iframes[n].style.height = Math.max(420, Math.min(1400, Math.round(+d.altura || 0))) + "px";
			}
		}
	}
});

function iniciar() {
	montarHero();
	if (conBurbuja) montarBurbuja();
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
else iniciar();
