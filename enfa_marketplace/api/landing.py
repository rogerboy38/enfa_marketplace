# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P3 (landing spec v1.2 sections 7, 7.1, 7.2 and 15.4; instructions-26122502): the short lead form of the
landing pages and the snapshot cache.

registrar_contacto is the guest endpoint behind templates/includes/landing_form.html. It never tells the visitor
whether a number exists or is blocked (traps and blocked numbers get the same success answer and create nothing),
never echoes a record id, and sends nothing to the visitor. Staff is alerted only for carrier sign-ups, through
alta_manual.avisar after the request's DB commit. Validation errors answer HTTP 400, a missing published privacy
notice HTTP 503: as JSON for the fetch() path and as a rendered page for the plain POST (no JS), never the 417 that
frappe.throw would give.

snapshot_publico is the cached reader in front of landing.consultas.snapshot_publico (spec 15.4): one Redis hash per
site, enfa_landing, one field per carrier, cleared by limpiar_cache (the Supplier.on_update hook line recorded since
P1, and P4's aprobar). Each entry also carries the Pagina Transportista `modified` stamp it was read with, so an edit
of the published JSON made outside those two paths (Desk, a patch, a test) refreshes the entry instead of serving
stale content: the cache saves the JSON read and parse, never correctness."""

import json
from functools import partial

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cstr, get_datetime, now_datetime, validate_email_address

from enfa_marketplace import alta_manual, bloqueados, referidos
from enfa_marketplace.api import public
from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp
from enfa_marketplace.landing import consultas

CACHE = "enfa_landing"
ORIGEN = "Landing"  # Lead.custom_origen_widget option added by P1
PERFIL_CLIENTE = "Necesito transporte"
PERFIL_TRANSPORTISTA = "Soy transportista"
PERFILES = (PERFIL_CLIENTE, PERFIL_TRANSPORTISTA)
CARGAS = ("1", "2-10", "11-30", "Más de 30")
PAISES = ("52", "1", "502", "57")  # the form's country selector: MX, US, GT, CO (spec 7.1)
UTM_SOURCE_DEFAULT = "Landing ENFA"  # UTM Source created by patches.v1_3.pagina_transportista_inicial
UTM_MAX = 80  # per raw value kept in custom_utm_original (Small Text, 500 characters in all)
UTM_CONTENT_MAX = 140
MOTIVO_ALTA = "alta_landing"  # Solicitud Alta Manual.motivo option added by P1
MENSAJE_ALTA = "Alta desde landing"
SEGUNDOS_MINIMOS = 3  # a form answered faster than this since it was rendered is a bot (spec 7.2)
MAX_NOMBRE = 100
MAX_CORREO = 140
ACEPTA = ("1", "on", "true", "si", "sí", "yes")
RUTA_LANDING = "/transportista/{slug}/landing"


class DatosInvalidos(frappe.ValidationError):
	"""A field the visitor can fix: HTTP 400 (frappe.ValidationError alone would be 417)."""

	http_status_code = 400


class FormularioNoDisponible(frappe.ValidationError):
	"""No published Aviso Privacidad to accept: HTTP 503."""

	http_status_code = 503


# --- snapshot cache (spec 15.4) -----------------------------------------------------------------------------------


def snapshot_publico(supplier):
	"""The published snapshot of a carrier through the enfa_landing cache; same contract as
	landing.consultas.snapshot_publico (a dict, or None when nothing is published)."""
	if not supplier:
		return None
	sello = _sello(supplier)
	guardado = frappe.cache.hget(CACHE, supplier)
	if isinstance(guardado, dict) and "snapshot" in guardado and guardado.get("sello") == sello:
		return _copia(guardado["snapshot"])
	snapshot = consultas.snapshot_publico(supplier)
	frappe.cache.hset(CACHE, supplier, {"sello": sello, "snapshot": snapshot})
	return _copia(snapshot)


def limpiar_cache(doc=None, method=None):
	"""Drop a carrier's cached snapshot. Supplier.on_update hook (hooks.py doc_events) and P4's aprobar; `doc` is the
	Supplier document or its name."""
	nombre = doc if isinstance(doc, str) else getattr(doc, "name", None)
	if nombre:
		frappe.cache.hdel(CACHE, nombre)


def limpiar_cache_todo():
	"""Drop every cached snapshot (console or `bench execute` after editing published pages by hand)."""
	frappe.cache.delete_value(CACHE)


def _sello(supplier):
	modificado = frappe.db.get_value("Pagina Transportista", supplier, "modified")
	return str(modificado) if modificado else None


def _copia(snapshot):
	return dict(snapshot) if isinstance(snapshot, dict) else None


# --- the lead form endpoint (spec 7.2) ----------------------------------------------------------------------------


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60)
def registrar_contacto(perfil=None, pais=None, whatsapp=None, nombre=None, correo=None, cargas=None,
                       acepto_aviso=None, slug=None, utm_source=None, utm_medium=None, utm_campaign=None,
                       utm_content=None, ref=None, sitio_web=None, t0=None, **_ignorados):
	"""Short lead form of the landing pages (templates/includes/landing_form.html). Guest, 10 requests per minute per
	IP. Validation order: honeypot or a submit faster than SEGUNDOS_MINIMOS since render → the success answer with
	nothing stored; profile; phone (normalizar_whatsapp + E.164, 400); e-mail (format, disposable domains, MX, 400);
	published Aviso Privacidad (none → 503) and consent (400); blocked number → the success answer with nothing
	stored. Then the Lead (dedup by mobile, then e-mail; origen Landing) and, for "Soy transportista", the
	Solicitud Alta Manual plus the staff alert after the commit. Answers {ok, mensaje, whatsapp_url} as JSON to a
	fetch() (Accept: application/json or X-Requested-With) and as a rendered page to a plain form POST."""
	quiere_json = _quiere_json()
	slug = _slug(slug)
	volver = RUTA_LANDING.format(slug=slug) if slug else "/"
	try:
		respuesta = _procesar(
			frappe._dict(
				perfil=perfil, pais=pais, whatsapp=whatsapp, nombre=nombre, correo=correo, cargas=cargas,
				acepto_aviso=acepto_aviso, slug=slug, utm_source=utm_source, utm_medium=utm_medium,
				utm_campaign=utm_campaign, utm_content=utm_content, ref=ref, sitio_web=sitio_web, t0=t0,
			)
		)
	except (DatosInvalidos, FormularioNoDisponible) as e:
		return _responder_error(str(e), e.http_status_code, quiere_json, volver)
	return _responder(respuesta, quiere_json, volver)


def _procesar(d):
	perfil = _texto(d.perfil, 40)
	if _es_trampa(d.sitio_web, d.t0):
		return _exito(perfil if perfil in PERFILES else PERFIL_CLIENTE)  # same answer as a real submission
	if perfil not in PERFILES:
		raise DatosInvalidos(_("Selecciona tu perfil."))
	telefono = _telefono(d.pais, d.whatsapp)
	correo = _correo(d.correo)
	aviso = _aviso_publicado()
	if not aviso:
		raise FormularioNoDisponible(_("Formulario no disponible."))
	if cstr(d.acepto_aviso).strip().lower() not in ACEPTA:
		raise DatosInvalidos(_("Para continuar acepta el Aviso de Privacidad."))
	if bloqueados.esta_bloqueado(telefono):
		return _exito(perfil)  # never reveals the block

	nombre = _texto(d.nombre, MAX_NOMBRE) or None
	cargas = _texto(d.cargas, 20)
	cargas = cargas if (perfil == PERFIL_CLIENTE and cargas in CARGAS) else None
	extras = {
		"custom_perfil_landing": perfil,
		"custom_cargas_4_semanas": cargas,
		"custom_aviso_aceptado": aviso,
		"custom_aviso_aceptado_en": now_datetime(),
	}
	extras.update(_utm(d))
	lead = public.registrar_lead(None, d.slug, nombre, telefono, correo, origen=ORIGEN, extras=extras)

	if perfil == PERFIL_TRANSPORTISTA:
		solicitud, creada = alta_manual.registrar(
			telefono,
			MOTIVO_ALTA,
			alta_manual.ROLES["transportista"],
			nombre,
			MENSAJE_ALTA,
			codigo=referidos.normalizar_codigo(d.ref),
			lead=lead,
		)
		if creada:
			# operations is alerted once the request is committed; a repeat (open request of the phone) alerts nobody
			frappe.db.after_commit.add(partial(avisar_alta, solicitud.name))
	return _exito(perfil)


def avisar_alta(nombre):
	"""Runs from frappe.db.after_commit once the request's transaction is committed: desk assignment and, when
	ENFA Settings.aviso_alta_manual_por_whatsapp is on, the WhatsApp to the admin number (alta_manual.avisar, which
	never raises). In process rather than a queued job, so a bench without a worker (TEST) alerts too; its own writes
	(assignment, alert stamp) are committed here because the request transaction is already over."""
	if not frappe.db.exists(alta_manual.DOCTYPE, nombre):
		return None
	resultado = alta_manual.avisar(frappe.get_doc(alta_manual.DOCTYPE, nombre))
	if not frappe.flags.in_test:
		frappe.db.commit()
	return resultado


# --- validation ---------------------------------------------------------------------------------------------------


def _texto(valor, maximo):
	return " ".join(cstr(valor).split())[:maximo]


def _slug(valor):
	"""The carrier slug only when it is a public carrier page; anything else is a platform submission (no slug)."""
	slug = cstr(valor).strip().lower()
	if not slug or not public.SLUG.match(slug):
		return None
	return slug if public.supplier_por_slug(slug) else None


def _es_trampa(sitio_web, t0):
	"""Honeypot filled, or the form submitted faster than a person can read it (t0 is the render time the form
	carries). A missing or unparseable t0 counts as a trap: the form always sends it."""
	if cstr(sitio_web).strip():
		return True
	inicio = cstr(t0).strip()
	if not inicio:
		return True
	try:
		inicio = get_datetime(inicio)
	except Exception:
		return True
	return (now_datetime() - inicio).total_seconds() < SEGUNDOS_MINIMOS


def _telefono(pais, numero):
	"""E.164 from the country selector plus the typed number (a number typed with its own + is taken as is)."""
	pais = cstr(pais).strip().lstrip("+")
	if pais not in PAISES:
		raise DatosInvalidos(_("Selecciona el país de tu WhatsApp."))
	digitos = normalizar_whatsapp(cstr(numero)[:25])
	if not digitos:
		raise DatosInvalidos(_("Escribe tu número de WhatsApp."))
	telefono = digitos if digitos.startswith("+") else "+" + pais + digitos.lstrip("0")
	if not E164.match(telefono):
		raise DatosInvalidos(_("WhatsApp no válido: escribe solo dígitos con lada, por ejemplo 55 1234 5678."))
	return telefono


def _correo(valor):
	correo = cstr(valor).strip().lower()[:MAX_CORREO]
	if not correo:
		return None
	if not validate_email_address(correo):
		raise DatosInvalidos(_("Escribe un correo válido, por ejemplo nombre@empresa.com."))
	dominio = correo.rsplit("@", 1)[-1]
	desechables = public.dominios_desechables()
	if dominio in desechables or any(dominio.endswith("." + d) for d in desechables):
		raise DatosInvalidos(_("No aceptamos correos temporales. Usa tu correo personal o de trabajo."))
	if not public.dominio_recibe_correo(dominio):
		raise DatosInvalidos(_("Ese correo no puede recibir mensajes: revisa que el dominio esté bien escrito."))
	return correo


def _aviso_publicado():
	"""Name of the Aviso Privacidad currently published (the one /privacidad renders), or None."""
	filas = frappe.get_all(
		"Aviso Privacidad", filters={"publicado": 1}, fields=["name"], order_by="vigente_desde desc", limit=1
	)
	return filas[0].name if filas else None


def _utm(d):
	"""UTM rules (spec 3.3): utm_source / utm_medium / utm_campaign are Links set only when the master record already
	exists (a guest never creates one); with no matching source the Lead gets UTM Source "Landing ENFA"; the raw
	values (and the referral code) always stay in custom_utm_original; utm_content is plain Data."""
	crudo = {}
	enlaces = {}
	for campo, doctype in (("utm_source", "UTM Source"), ("utm_medium", "UTM Medium"), ("utm_campaign", "UTM Campaign")):
		valor = _texto(d.get(campo), UTM_MAX)
		if valor:
			crudo[campo] = valor
			enlaces[campo] = frappe.db.get_value(doctype, {"name": valor}, "name")
	contenido = _texto(d.get("utm_content"), UTM_CONTENT_MAX)
	if contenido:
		crudo["utm_content"] = contenido
	ref = _texto(d.get("ref"), UTM_MAX)
	if ref:
		crudo["ref"] = ref
	if not enlaces.get("utm_source"):
		enlaces["utm_source"] = frappe.db.get_value("UTM Source", {"name": UTM_SOURCE_DEFAULT}, "name")
	return {
		"utm_source": enlaces.get("utm_source"),
		"utm_medium": enlaces.get("utm_medium"),
		"utm_campaign": enlaces.get("utm_campaign"),
		"utm_content": contenido or None,
		"custom_utm_original": json.dumps(crudo, ensure_ascii=False) if crudo else None,
	}


# --- answers ------------------------------------------------------------------------------------------------------


def _exito(perfil):
	"""The success answer: no record id, no hint about the number. Carriers also get the platform's WhatsApp
	invitation link (Landing Plataforma.invitacion_transportista)."""
	if perfil == PERFIL_TRANSPORTISTA:
		mensaje = _(
			"¡Gracias! Registramos tu solicitud de alta. El equipo de Kordinia te contactará por WhatsApp para "
			"completar tu registro."
		)
		return {"ok": True, "mensaje": mensaje, "whatsapp_url": whatsapp_invitacion()}
	mensaje = _("¡Listo! Recibimos tu solicitud. Un transportista de la red o el equipo de Kordinia te escribirá por WhatsApp.")
	return {"ok": True, "mensaje": mensaje, "whatsapp_url": None}


def whatsapp_invitacion():
	"""wa.me link of the carrier invitation chosen in Landing Plataforma (an Invitacion WhatsApp of tipo
	Transportista, built with enlace_whatsapp on save), when it is active and current; else None."""
	nombre = frappe.db.get_single_value("Landing Plataforma", "invitacion_transportista")
	if not nombre:
		return None
	inv = frappe.db.get_value(
		"Invitacion WhatsApp", nombre, ["activo", "estado_enlace", "enlace", "destino", "codigo_referido"], as_dict=True
	)
	if not inv or not inv.activo or inv.estado_enlace != "Vigente":
		return None
	if inv.enlace:
		return inv.enlace
	if not inv.destino:
		return None
	from enfa_marketplace.enfa_marketplace.doctype.invitacion_whatsapp.invitacion_whatsapp import (
		TEXTO_INVITACION_DEFAULT,
		enlace_whatsapp,
	)

	texto = frappe.db.get_single_value("ENFA Settings", "mensaje_invitacion_whatsapp") or TEXTO_INVITACION_DEFAULT
	return enlace_whatsapp(inv.destino, texto, inv.codigo_referido)


def _quiere_json():
	"""The fetch() path announces itself (Accept: application/json or X-Requested-With); a plain form POST sends
	Accept: text/html and gets a rendered page. Without a request (console) answer JSON."""
	request = getattr(frappe.local, "request", None)
	if request is None:
		return True
	accept = (request.headers.get("Accept") or "").lower()
	if "application/json" in accept:
		return True
	if (request.headers.get("X-Requested-With") or "").lower() == "xmlhttprequest":
		return True
	return not accept.startswith("text/")


def _responder(respuesta, quiere_json, volver):
	if quiere_json:
		return respuesta
	html = f"<p>{frappe.utils.escape_html(respuesta['mensaje'])}</p>"
	if respuesta.get("whatsapp_url"):
		html += (
			f'<p><a class="btn btn-success" href="{frappe.utils.escape_html(respuesta["whatsapp_url"])}" '
			f'target="_blank" rel="noopener">{frappe.utils.escape_html(_("Escribirnos por WhatsApp"))}</a></p>'
		)
	frappe.respond_as_web_page(
		_("¡Listo!"), html, success=True, primary_action=volver, primary_label=_("Volver a la página")
	)
	return None


def _responder_error(mensaje, codigo, quiere_json, volver):
	"""400 / 503 with the Spanish message, as JSON ({ok: false, mensaje}) or as the rendered message page.
	frappe.local.response.http_status_code is honoured by both builders (utils/response.py as_json / as_page)."""
	if quiere_json:
		frappe.local.response["http_status_code"] = codigo
		return {"ok": False, "mensaje": mensaje}
	frappe.respond_as_web_page(
		_("No se pudo enviar"),
		f"<p>{frappe.utils.escape_html(mensaje)}</p>",
		success=False,
		http_status_code=codigo,
		indicator_color="red",
		primary_action=volver,
		primary_label=_("Volver al formulario"),
	)
	return None
