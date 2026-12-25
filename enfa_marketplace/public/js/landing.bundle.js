/* Landing P2 — carrier landing (spec 5.1, 15.2): mobile menu toggle with keyboard support and a header shadow on
   scroll. No dependencies, no network calls; the page works without this file (the menu is then always visible).
   esbuild entry (public/js/landing.bundle.js): bench build writes dist/js/landing.bundle.<hash>.js (see landing.html). */
(function () {
	"use strict";

	var header = document.getElementById("top");
	var toggle = header && header.querySelector(".lp-header__toggle");
	var nav = document.getElementById("lp-nav");
	if (!header || !toggle || !nav) {
		return;
	}

	var abrir = function (abierto) {
		toggle.setAttribute("aria-expanded", abierto ? "true" : "false");
		toggle.setAttribute("aria-label", abierto ? "Cerrar menú" : "Abrir menú");
		nav.classList.toggle("lp-header__nav--cerrado", !abierto);
	};

	// start collapsed on small screens only when JS runs (the CSS shows the list otherwise)
	abrir(false);

	toggle.addEventListener("click", function () {
		abrir(toggle.getAttribute("aria-expanded") !== "true");
	});

	nav.addEventListener("click", function (ev) {
		var enlace = ev.target.closest("a");
		if (enlace && enlace.getAttribute("href") && enlace.getAttribute("href").charAt(0) === "#") {
			abrir(false);
		}
	});

	document.addEventListener("keydown", function (ev) {
		if (ev.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
			abrir(false);
			toggle.focus();
		}
	});

	document.addEventListener("click", function (ev) {
		if (toggle.getAttribute("aria-expanded") === "true" && !header.contains(ev.target)) {
			abrir(false);
		}
	});

	var sombra = function () {
		header.classList.toggle("lp-header--sombra", window.scrollY > 4);
	};
	sombra();
	window.addEventListener("scroll", sombra, { passive: true });
})();
