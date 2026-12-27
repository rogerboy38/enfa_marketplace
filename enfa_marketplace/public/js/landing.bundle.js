/* Landing P2 — carrier landing (spec 5.1, 15.2): mobile menu toggle with keyboard support and a header shadow on
   scroll. No dependencies, no network calls; the page works without this file (the <noscript> style of the header
   then shows the menu). F-P6-1 (instructions-26122615): the list starts closed in the CSS below 768 px, so nothing is
   toggled on load and the header keeps its first-paint height (no layout shift).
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
		nav.classList.toggle("lp-header__nav--abierto", abierto);
	};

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

/* Landing P3 (spec 7.1 / 7.2): the lead form. Without this script the form posts normally and the server answers
   with a page; with it the submit goes through fetch() and the answer is shown inline, inside the aria-live wrapper.
   The CSRF token of a signed-in session travels in the X-Frappe-CSRF-Token header (guests have none). */
(function () {
	"use strict";

	var form = document.getElementById("lp-form");
	if (!form || !window.fetch || !window.FormData || !window.URLSearchParams) {
		return;
	}
	var enviar = form.querySelector("[data-lp-enviar]");
	var cargas = form.querySelector("[data-lp-cargas]");
	var etiquetaCliente = form.querySelector(".lp-form__enviar--cliente");
	var etiquetaTransportista = form.querySelector(".lp-form__enviar--transportista");
	var resultado = document.getElementById("lp-form-resultado");
	var radios = form.querySelectorAll('input[name="perfil"]');
	var csrf = form.querySelector('input[name="csrf_token"]');

	var esTransportista = function () {
		var marcado = form.querySelector('input[name="perfil"]:checked');
		return !!marcado && marcado.value === "Soy transportista";
	};

	var ajustar = function () {
		var transportista = esTransportista();
		if (cargas) {
			cargas.hidden = transportista;
		}
		if (etiquetaCliente && etiquetaTransportista) {
			etiquetaCliente.style.display = transportista ? "none" : "inline";
			etiquetaTransportista.style.display = transportista ? "inline" : "none";
		}
	};
	Array.prototype.forEach.call(radios, function (radio) {
		radio.addEventListener("change", ajustar);
	});
	ajustar();

	var mostrar = function (texto, ok, whatsappUrl) {
		if (!resultado) {
			return;
		}
		resultado.textContent = "";
		resultado.className = "lp-form__resultado " + (ok ? "lp-form__resultado--ok" : "lp-form__resultado--error");
		var parrafo = document.createElement("p");
		parrafo.textContent = texto;
		resultado.appendChild(parrafo);
		if (ok && whatsappUrl && /^https:\/\/wa\.me\//.test(whatsappUrl)) {
			var enlace = document.createElement("a");
			enlace.className = "lp-btn lp-btn--wa";
			enlace.href = whatsappUrl;
			enlace.target = "_blank";
			enlace.rel = "noopener";
			enlace.textContent = "Escribirnos por WhatsApp";
			resultado.appendChild(enlace);
		}
		resultado.hidden = false;
		resultado.focus();
	};

	var mensajeServidor = function (cuerpo) {
		// frappe.throw answers (for example the rate limit) carry _server_messages: a JSON list of JSON strings
		try {
			var lista = JSON.parse((cuerpo && cuerpo._server_messages) || "[]");
			var primero = lista.length ? JSON.parse(lista[0]) : null;
			return primero && primero.message ? String(primero.message).replace(/<[^>]+>/g, "") : "";
		} catch (e) {
			return "";
		}
	};

	form.addEventListener("submit", function (ev) {
		ev.preventDefault();
		if (enviar) {
			enviar.disabled = true;
		}
		var cabeceras = {
			"Accept": "application/json",
			"X-Requested-With": "XMLHttpRequest",
			"Content-Type": "application/x-www-form-urlencoded"
		};
		var token = (window.frappe && window.frappe.csrf_token) || (csrf && csrf.value);
		if (token) {
			cabeceras["X-Frappe-CSRF-Token"] = token;
		}
		fetch(form.getAttribute("action"), {
			method: "POST",
			headers: cabeceras,
			body: new URLSearchParams(new FormData(form)).toString(),
			credentials: "same-origin"
		})
			.then(function (respuesta) {
				return respuesta.json().then(
					function (cuerpo) { return { status: respuesta.status, cuerpo: cuerpo }; },
					function () { return { status: respuesta.status, cuerpo: {} }; }
				);
			})
			.then(function (r) {
				var m = r.cuerpo && r.cuerpo.message;
				if (r.status === 200 && m && m.ok) {
					mostrar(m.mensaje, true, m.whatsapp_url);
					form.reset();
					ajustar();
					return;
				}
				var texto = (m && m.mensaje) || mensajeServidor(r.cuerpo) ||
					(r.status === 429 ? "Demasiados intentos. Espera un minuto e inténtalo de nuevo." :
						"No pudimos enviar tus datos. Inténtalo de nuevo o escríbenos por WhatsApp.");
				mostrar(texto, false);
			})
			.catch(function () {
				mostrar("Sin conexión. Revisa tu internet e inténtalo de nuevo.", false);
			})
			.then(function () {
				if (enviar) {
					enviar.disabled = false;
				}
			});
	});
})();

/* Landing P5 F5 (instructions-26122608): the menu rows "Necesito transportistas" (#contacto-cliente) and "Soy
   transportista" (#contacto-transportista) preselect the lead form's profile — on load (a link from another page),
   on hash changes and on clicks on those anchors (a repeated click fires no hashchange). Without JS the anchors still
   land on the form. The radios' change event lets the P3 form script adjust the cargas question and the button. */
(function () {
	"use strict";

	var form = document.getElementById("lp-form");
	if (!form) {
		return;
	}
	var perfiles = { "#contacto-cliente": "Necesito transporte", "#contacto-transportista": "Soy transportista" };

	var marcar = function (hash) {
		var valor = perfiles[hash];
		if (!valor) {
			return;
		}
		var radio = form.querySelector('input[name="perfil"][value="' + valor + '"]');
		if (radio && !radio.checked) {
			radio.checked = true;
			radio.dispatchEvent(new Event("change", { bubbles: true }));
		}
	};

	marcar(window.location.hash);
	window.addEventListener("hashchange", function () {
		marcar(window.location.hash);
	});
	document.addEventListener("click", function (ev) {
		var enlace = ev.target.closest('a[href^="#contacto-"]');
		if (enlace) {
			marcar(enlace.getAttribute("href"));
		}
	});
})();
