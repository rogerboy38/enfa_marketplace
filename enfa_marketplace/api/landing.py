# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P3 (landing spec v1.2 sections 7, 7.1, 7.2 and 15.4; instructions-26122502): the short lead form of the
landing pages and the snapshot cache.

registrar_contacto is the guest endpoint behind templates/includes/landing_form.html. It never tells the visitor
whether a number exists or is blocked (traps and blocked numbers get the same success answer and create nothing),
never echoes a record id, and sends nothing to the visitor. Staff is alerted only for carrier sign-ups, through
alta_manual.avisar after the request's DB commit. Validation errors answer HTTP 400, a missing published privacy
notice HTTP 503: as JSON for the fetch() path and as a rendered page for the plain POST (no JS), never the 417 that
frappe.throw would give. Review round (instructions-26122503): the phone must have its country's mobile length and be
valid (phonenumbers), a missing render time is a visible 400 instead of a silent trap, an existing Lead keeps its
utm_source, and a known e-mail arriving with another WhatsApp gets a Comment (public.registrar_lead). Final review
(instructions-26122509): a render time carrying a timezone gets the same 400 (it answered 500), and the first-touch
rule covers the four UTM fields and, key by key, the raw JSON in custom_utm_original.

snapshot_publico is the cached reader in front of landing.consultas.snapshot_publico (spec 15.4): one Redis hash per
site, enfa_landing, one field per carrier, cleared by limpiar_cache (the Supplier.on_update hook line recorded since
P1, and P4's aprobar). Each entry also carries the Pagina Transportista `modified` stamp it was read with, so an edit
of the published JSON made outside those two paths (Desk, a patch, a test) refreshes the entry instead of serving
stale content: the cache saves the JSON read and parse, never correctness."""

import io
import json
from functools import partial

import frappe
import phonenumbers
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_to_date, cint, cstr, format_datetime, get_datetime, now_datetime, validate_email_address
from PIL import Image, ImageFile

from enfa_marketplace import alta_manual, bloqueados, referidos, verificacion
from enfa_marketplace.api import public
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.enfa_marketplace.doctype.pagina_transportista.pagina_transportista import (
	DatosInvalidos,
	MAX_QUIENES_SOMOS,
	MAX_SUBTITULO_HERO,
	MAX_TITULO_HERO,
	imagen_publica,
)
from enfa_marketplace.api.whatsapp import E164, normalizar_whatsapp
from enfa_marketplace.landing import colores, consultas

CACHE = "enfa_landing"
ORIGEN = "Landing"  # Lead.custom_origen_widget option added by P1
PERFIL_CLIENTE = "Necesito transporte"
PERFIL_TRANSPORTISTA = "Soy transportista"
PERFILES = (PERFIL_CLIENTE, PERFIL_TRANSPORTISTA)
CARGAS = ("1", "2-10", "11-30", "Más de 30")
PAISES = ("52", "1", "502", "57")  # the form's country selector: MX, US, GT, CO (spec 7.1)
NOMBRES_PAIS = {"52": "México", "1": "Estados Unidos", "502": "Guatemala", "57": "Colombia"}  # the selector's labels
UTM_SOURCE_DEFAULT = "Landing ENFA"  # UTM Source created by patches.v1_3.pagina_transportista_inicial
UTM_MAX = 80  # per raw value kept in custom_utm_original (Small Text, 500 characters in all)
UTM_CONTENT_MAX = 140
UTM_PRIMER_TOQUE = ("utm_source", "utm_medium", "utm_campaign", "utm_content")  # written on an existing Lead only while empty
MOTIVO_ALTA = "alta_landing"  # Solicitud Alta Manual.motivo option added by P1
MENSAJE_ALTA = "Alta desde landing"
SEGUNDOS_MINIMOS = 3  # a form answered faster than this since it was rendered is a bot (spec 7.2)
MAX_NOMBRE = 100
MAX_CORREO = 140
ACEPTA = ("1", "on", "true", "si", "sí", "yes")
RUTA_LANDING = "/transportista/{slug}/landing"


# DatosInvalidos (HTTP 400, Spanish) is defined with the Pagina Transportista controller and shared with the form endpoint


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
	t0 = _t0(d.t0)
	if _es_trampa(d.sitio_web, t0):
		return _exito(perfil if perfil in PERFILES else PERFIL_CLIENTE)  # same answer as a real submission
	if t0 is None:
		# the form always carries its render time: without a readable one the visitor is told to reload, instead of
		# the trap's silent answer that would lose a real submission (Comet, instructions-26122503)
		raise DatosInvalidos(_("No pudimos validar el envío. Recarga la página e inténtalo de nuevo."))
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
	# first-touch attribution for the four UTM fields (Comet's final review, instructions-26122509): an existing Lead
	# keeps every non-empty utm_source / utm_medium / utm_campaign / utm_content (each is written only while empty, so
	# a later visit fills gaps but never replaces); custom_utm_original follows the same rule key by key (the raw
	# value of the first visit that carried each key stays, keys of later visits are added). Since owner decision
	# 1 = (b) (instructions-26122618) registrar_lead applies the same first touch to the origin, the carrier slug and
	# the profile (public.PRIMER_TOQUE): a repeat from the home never erases the carrier; the consent evidence and
	# the cargas answer keep taking the latest value
	lead = public.registrar_lead(
		None, d.slug, nombre, telefono, correo, origen=ORIGEN, extras=extras,
		solo_si_vacio=UTM_PRIMER_TOQUE, fusionar_json=("custom_utm_original",),
	)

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


def _t0(valor):
	"""The render time the form carries (hidden field t0) as the naive site-time datetime landing.html renders, or
	None when it is missing, unparseable or carries a timezone: an aware value cannot be subtracted from the naive
	now_datetime() in _es_trampa, which answered 500 (Comet's final review, instructions-26122509)."""
	inicio = cstr(valor).strip()
	if not inicio:
		return None
	try:
		fecha = get_datetime(inicio)
	except Exception:
		return None
	return None if fecha is None or fecha.tzinfo else fecha


def _es_trampa(sitio_web, t0):
	"""Honeypot filled, or (when the render time is known) the form submitted faster than a person can read it. A
	missing or unreadable t0 is not a trap: _procesar answers it with a visible 400 (instructions-26122503)."""
	if cstr(sitio_web).strip():
		return True
	return t0 is not None and (now_datetime() - t0).total_seconds() < SEGUNDOS_MINIMOS


def _telefono(pais, numero):
	"""E.164 from the country selector plus the typed number (a number typed with its own + is taken as is), then
	the number is checked for its country with phonenumbers (a frappe dependency; 9.0.30 here): the national part must
	have the mobile length of the country from the library's metadata (MX 10, US 10, GT 8, CO 10 digits) and the
	number must be valid there, so "52 55 1234 0005" (+52525512340005, 12 digits) and 8-digit Mexican numbers get a
	400 in Spanish and what passes is a number WhatsApp can reach (Comet, instructions-26122503). A number typed with
	the + of a country the form does not serve is refused too."""
	pais = cstr(pais).strip().lstrip("+")
	if pais not in PAISES:
		raise DatosInvalidos(_("Selecciona el país de tu WhatsApp."))
	digitos = normalizar_whatsapp(cstr(numero)[:25])
	if not digitos:
		raise DatosInvalidos(_("Escribe tu número de WhatsApp."))
	telefono = digitos if digitos.startswith("+") else "+" + pais + digitos.lstrip("0")
	if not E164.match(telefono):
		raise DatosInvalidos(_("WhatsApp no válido: escribe solo dígitos con lada, por ejemplo 55 1234 5678."))
	try:
		numero_e164 = phonenumbers.parse(telefono, None)
	except phonenumbers.NumberParseException:
		numero_e164 = None
	codigo = str(numero_e164.country_code) if numero_e164 else ""
	if codigo not in PAISES:
		raise DatosInvalidos(
			_("WhatsApp no válido: aceptamos números de México, Estados Unidos, Guatemala y Colombia.")
		)
	nacional = telefono[len(codigo) + 1 :]
	longitudes = longitudes_nacionales(codigo)
	if len(nacional) not in longitudes:
		raise DatosInvalidos(
			_("WhatsApp no válido: para {0} escribe {1} dígitos (recibimos {2}), por ejemplo {3}.").format(
				NOMBRES_PAIS[codigo], " u ".join(str(n) for n in longitudes), len(nacional), ejemplo_nacional(codigo)
			)
		)
	if not phonenumbers.is_valid_number(numero_e164):
		raise DatosInvalidos(
			_("WhatsApp no válido: revisa la lada y el número, por ejemplo {0}.").format(ejemplo_nacional(codigo))
		)
	return telefono


def longitudes_nacionales(codigo):
	"""National lengths of the mobile numbers of a country code, from phonenumbers' metadata: (10,) for 52, 1 and
	57, (8,) for 502 with 9.0.30."""
	region = phonenumbers.region_code_for_country_code(int(codigo))
	metadatos = phonenumbers.PhoneMetadata.metadata_for_region(region)
	return tuple(metadatos.mobile.possible_length or metadatos.general_desc.possible_length)


def ejemplo_nacional(codigo):
	"""A mobile number of the country in national format, for the messages (222 123 4567 for Mexico)."""
	region = phonenumbers.region_code_for_country_code(int(codigo))
	ejemplo = phonenumbers.example_number_for_type(region, phonenumbers.PhoneNumberType.MOBILE)
	return phonenumbers.format_number(ejemplo, phonenumbers.PhoneNumberFormat.NATIONAL) if ejemplo else ""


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
	values (and the referral code) always stay in custom_utm_original; utm_content is plain Data. On an existing Lead
	each of the four fields is written only while empty (registrar_lead solo_si_vacio: first touch) and the raw JSON
	is merged key by key into the stored one, stored keys winning (fusionar_json): a repeat visit never erases
	attribution, it only fills what the Lead did not have yet."""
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


# --- P4: portal editor and review (spec 3.4, 3.6, 8, 11, 15.3 C; instructions-26122513) ------------------------
# The write side of the carrier page. Every portal endpoint starts with supplier_del_usuario(slug), the same gate as
# /operacion (the Portal User link; System Manager may act on any slug); the review endpoints need Operaciones or
# System Manager. The state machine (3.4) runs only here and in the controller: Borrador / Rechazada → En revisión
# (enviar_revision) → Publicada (aprobar) or Rechazada (rechazar); saving the draft moves a published or rejected
# page back to Borrador while contenido_publicado keeps the live snapshot. The public read seam above
# (snapshot_publico through the enfa_landing cache) is untouched; aprobar drops the carrier's cached snapshot.

DOCTYPE_PAGINA = "Pagina Transportista"
ROLES_REVISION = {"Operaciones", "System Manager"}
CAMPOS_TEXTO = {"titulo_hero": MAX_TITULO_HERO, "subtitulo_hero": MAX_SUBTITULO_HERO, "quienes_somos": MAX_QUIENES_SOMOS}
CAMPOS_IMAGEN = ("imagen_hero", "logo")
CAMPOS_COLOR = ("color_primario", "color_secundario", "color_fondo", "color_texto")
CAMPOS_MOSTRAR = ("mostrar_unidades", "mostrar_cobertura", "mostrar_rutas", "mostrar_horario")
TABLAS = {
	"galeria": ("imagen", "descripcion"),
	"clientes": ("nombre", "logo", "consentimiento"),
	"testimonios": ("autor", "empresa", "texto", "consentimiento"),
	"preguntas": ("pregunta", "respuesta"),
}
CAMPOS_BORRADOR = (
	frozenset(CAMPOS_TEXTO)
	| {"anos_experiencia"}
	| frozenset(CAMPOS_IMAGEN)
	| frozenset(CAMPOS_COLOR)
	| frozenset(CAMPOS_MOSTRAR)
	| frozenset(TABLAS)
)
CAMPOS_SUBIDA = frozenset(CAMPOS_IMAGEN) | {"galeria", "clientes"}  # where an uploaded image may land (row images too)
CAMPOS_IMAGEN_FILA = ("imagen", "logo")
MAX_IMAGEN_BYTES = 2 * 1024 * 1024
MAX_ARCHIVOS_PAGINA = 60  # a full Premium page (24 photos + 16 client logos + logo + hero) uses 42 slots
MAX_MOTIVO = 2000
MINUTOS_SUBIDA_PENDIENTE = 60  # a fresh upload the editor has not saved into the draft yet is never collected
FIRMAS_IMAGEN = (("jpg", b"\xff\xd8\xff"), ("png", b"\x89PNG\r\n\x1a\n"))  # webp: RIFF....WEBP, checked apart
ESTADOS_REVISABLES = ("En revisión",)  # F1 (spec 3.4): aprobar and rechazar act only on a page sent to review
VERDADERO = (True, 1, "1", "true", "on", "si", "sí")


@frappe.whitelist(methods=["POST"])
def guardar_borrador(slug, datos):
	"""Save the carrier's draft (spec 8 editor). `datos` is a JSON object whose keys must be draft fields (spec 3.1):
	texts, images, colors, the mostrar_* checks and the four tables (a row may carry `name` to keep an existing row).
	Unknown keys, estado and the publication fields included, are refused (N3). The controller validates colors,
	lengths, years (N7), public images (spec 11.4) and plan limits (OD-2). Saving moves the page to Borrador from any
	state; the published snapshot stays live until aprobar."""
	supplier = supplier_del_usuario(slug)
	datos = _datos_borrador(datos)
	doc = _pagina(supplier, crear=True)
	estado_antes = doc.estado
	urls_antes = _urls_borrador(doc)
	_aplicar_borrador(doc, datos)
	_exigir_archivos_existentes(doc)  # a dead /files/ URL is never saved (FAIL 1, instructions-26122517)
	doc.flags.transicion_permitida = True
	doc.flags.editor_portal = True  # the controller's notices come back in `avisos`, not as a Desk msgprint
	doc.estado = "Borrador"
	doc.save(ignore_permissions=True)
	if estado_antes != "Borrador":
		_nota(doc, estado_antes, _("Borrador editado"))  # F2 (spec 3.4): every state change leaves its timeline note
	# uploads the draft stopped using (replaced or removed) are freed, unless the live version still shows them
	_recolectar_archivos(doc, urls_antes - _urls_borrador(doc))
	# `logo`: the editor mirrors it (a legacy logo outside /files/ is emptied by the controller with a notice)
	return {"ok": True, "estado_anterior": estado_antes, "logo": doc.logo or "", **_resumen(doc)}


@frappe.whitelist(methods=["POST"])
def subir_imagen(slug, campo):
	"""Multipart upload of one image for the editor: JPG, PNG or WebP by content (sniffed from the bytes and decoded
	with Pillow, never by extension), up to 2 MB, stored as a PUBLIC File attached to the carrier's page (at most
	MAX_ARCHIVOS_PAGINA files per page; eliminar_imagen frees slots). The upload is recorded on the page
	(archivos_subidos): only recorded uploads are ever collected (FAIL 2, instructions-26122517). Returns the /files/
	URL; the editor writes it into the field or row and guardar_borrador validates it like any image (spec 11.4).
	Every refusal is a 400 in Spanish (DatosInvalidos), never a 500."""
	supplier = supplier_del_usuario(slug)
	if campo not in CAMPOS_SUBIDA:
		frappe.throw(_("Campo de imagen no válido."), DatosInvalidos)
	archivo = _archivo_subido()
	contenido = archivo.stream.read(MAX_IMAGEN_BYTES + 1)
	if not contenido:
		frappe.throw(_("Adjunta una imagen."), DatosInvalidos)
	if len(contenido) > MAX_IMAGEN_BYTES:
		frappe.throw(_("La imagen supera {0} MB.").format(MAX_IMAGEN_BYTES // (1024 * 1024)), DatosInvalidos)
	extension = tipo_imagen(contenido)
	if not extension:
		frappe.throw(_("Solo se aceptan imágenes JPG, PNG o WebP."), DatosInvalidos)
	if not imagen_decodificable(contenido):
		frappe.throw(_("La imagen está dañada o incompleta; vuelve a exportarla e inténtalo de nuevo."), DatosInvalidos)
	doc = _pagina(supplier, crear=True)
	if doc.is_new():
		doc.flags.transicion_permitida = True
		doc.insert(ignore_permissions=True)  # a File attaches to an existing page
	archivos = contar_archivos(doc.name)
	if archivos >= MAX_ARCHIVOS_PAGINA:
		frappe.throw(
			_(
				"La página ya tiene {0} archivos, el máximo es {1}: quita alguna imagen con «Quitar» (se borra el archivo y libera espacio) antes de subir otra."
			).format(archivos, MAX_ARCHIVOS_PAGINA),
			DatosInvalidos,
		)
	nombre = f"{frappe.scrub(slug)}-{campo}-{frappe.generate_hash(length=10)}.{extension}"
	archivo_doc = frappe.get_doc(
		{
			"doctype": "File",
			"attached_to_doctype": DOCTYPE_PAGINA,
			"attached_to_name": doc.name,
			# the field for logo / hero: Frappe's attach_files_to_document hook (every on_update) then recognises the
			# File when the draft saves the URL into that field instead of creating a twin row (one slot per upload)
			"attached_to_field": campo if campo in CAMPOS_IMAGEN else None,
			"folder": "Home/Attachments",
			"file_name": nombre,
			"is_private": 0,
			"content": contenido,
		}
	).insert(ignore_permissions=True)
	_registrar_subida(doc.name, archivo_doc, campo)
	return {
		"ok": True,
		"file_url": archivo_doc.file_url,
		"campo": campo,
		"archivos": contar_archivos(doc.name),
		"maximo": MAX_ARCHIVOS_PAGINA,
	}


@frappe.whitelist(methods=["POST"])
def eliminar_imagen(slug, file_url, campo=None, fila=None):
	"""Remove ONE reference to an image from the DRAFT, the copy the carrier clicked, and free its slot when possible
	(owner decision, instructions-26122514; live rule, instructions-26122515; one reference at a time, FAIL 1 of
	instructions-26122517). `campo` says where: "logo" / "imagen_hero" (the field is blanked), "galeria" (the saved row
	`fila` that shows the image is removed whole: imagen is required) or "clientes" (that row's logo is blanked); a row
	not saved yet has no `fila` and nothing to remove server side. The draft is saved first. The file itself goes
	only when it is one of the editor's own uploads (archivos_subidos) and neither the saved draft (another copy) nor
	the live snapshot (contenido_publicado) uses it; while the live version shows it, the deletion waits for the next
	approval. A URL the draft references whose file is gone is accepted too, so the carrier can drop a dead copy."""
	supplier = supplier_del_usuario(slug)
	url = cstr(file_url).strip()
	if campo not in CAMPOS_SUBIDA:
		frappe.throw(_("Indica de dónde quitar la imagen (logo, imagen principal, galería o clientes)."), DatosInvalidos)
	if fila is not None and not isinstance(fila, str):
		frappe.throw(_("El identificador de la fila no es válido."), DatosInvalidos)
	doc = _pagina(supplier, crear=False)
	subidas = _urls_subidas(doc.name)
	if not url or (url not in subidas and url not in _urls_borrador(doc)):
		frappe.throw(_("Ese archivo no pertenece a tu página."), DatosInvalidos)
	_quitar_referencia(doc, url, campo, fila)
	en_borrador = url in _urls_borrador(doc)
	en_vivo = url in _urls_snapshot(doc)
	eliminado = url in _recolectar_archivos(doc, {url})
	if eliminado:
		mensaje = _("Imagen quitada y archivo borrado.")
	elif en_borrador:
		mensaje = _("Imagen quitada de aquí. El archivo se conserva porque tu borrador lo usa en otra parte.")
	elif en_vivo:
		mensaje = _(
			"Imagen quitada del borrador. El archivo sigue en la versión publicada y se borrará cuando se apruebe la próxima versión."
		)
	elif url in subidas:
		mensaje = _("Imagen quitada del borrador; el archivo ya no existía en el sitio.")
	else:
		mensaje = _("Imagen quitada del borrador. El archivo no se subió desde el editor y se conserva.")
	return {
		"ok": True,
		"eliminado": eliminado,
		"en_uso": en_borrador,
		"diferido": en_vivo and not eliminado and not en_borrador,
		"mensaje": mensaje,
		"archivos": contar_archivos(doc.name),
		"maximo": MAX_ARCHIVOS_PAGINA,
	}


@frappe.whitelist(methods=["POST"])
def enviar_revision(slug):
	"""Borrador / Rechazada → En revisión (spec 3.4); a page already En revisión is re-sent only when its draft changed
	since it was sent (a Desk edit, for instance). Clears the previous rejection reason, stamps enviado_en with the
	sent version (F1) and leaves a timeline note for the reviewers."""
	supplier = supplier_del_usuario(slug)
	doc = _pagina(supplier, crear=False)
	if doc.estado == "Publicada":
		frappe.throw(_("La página ya está publicada; edítala para crear un borrador nuevo."), DatosInvalidos)
	if doc.estado == "En revisión" and not _version_cambiada(doc):
		frappe.throw(_("La página ya está en revisión."), DatosInvalidos)
	_exigir_archivos_existentes(doc)  # the carrier learns about a dead image before the reviewer does
	antes = doc.estado
	doc.flags.transicion_permitida = True
	doc.flags.editor_portal = True
	doc.estado = "En revisión"
	doc.motivo_rechazo = None  # the reason belongs to the previous round; the editor hides it after re-sending
	doc.enviado_en = now_datetime()
	doc.save(ignore_permissions=True)
	_nota(doc, antes, _("Enviada a revisión") if antes != "En revisión" else _("Reenviada a revisión con cambios"))
	# F1: the reviewed version is the draft as sent. enviado_en takes the exact `modified` stamp of this save, so a
	# later save (portal or Desk) moves `modified` away from it and aprobar refuses until the page is re-sent.
	doc.db_set("enviado_en", frappe.db.get_value(DOCTYPE_PAGINA, doc.name, "modified"), update_modified=False)
	doc.reload()
	return {"ok": True, **_resumen(doc)}


@frappe.whitelist(methods=["POST"])
def aprobar(name, enviado_en=None):
	"""Operaciones / System Manager only, on a page En revisión whose draft is the one sent (F1: a later edit, from the
	portal or the Desk, is refused until re-sent). Re-runs the page validations (colors, lengths, N7, public images,
	plan limits with OD-2), freezes the draft as the published snapshot (spec 3.6, schema 1, client and testimonial rows carrying
	`consentimiento` and only those with consent: N2), bumps version_publicada, stamps publicado_en / publicado_por,
	clears motivo_rechazo, syncs the Supplier card, drops the cached snapshot and leaves the timeline note."""
	_solo_revisores()
	doc = frappe.get_doc(DOCTYPE_PAGINA, name)
	_exigir_en_revision(doc, _("aprobar"))
	if _version_cambiada(doc):
		frappe.throw(
			_("La página cambió después de enviarse a revisión (última edición {0}); el transportista debe volver a enviarla antes de aprobarla.").format(
				format_datetime(doc.modified)
			),
			DatosInvalidos,
		)
	if enviado_en and not _mismo_instante(enviado_en, doc.enviado_en):
		# the Desk sends the enviado_en it displayed: a re-send after the reviewer opened the form is refused (recommendation)
		frappe.throw(
			_("La página cambió después de la versión que abriste (reenviada el {0}); recarga el formulario antes de aprobar.").format(
				format_datetime(doc.enviado_en)
			),
			DatosInvalidos,
		)
	_exigir_archivos_existentes(doc)  # a dead /files/ URL is never published (FAIL 1, instructions-26122517)
	antes = doc.estado
	urls_vivas_antes = _urls_snapshot(doc)
	doc.flags.transicion_permitida = True
	doc.contenido_publicado = frappe.as_json(construir_snapshot(doc))
	doc.version_publicada = cint(doc.version_publicada) + 1
	doc.publicado_en = now_datetime()
	doc.publicado_por = frappe.session.user
	doc.motivo_rechazo = None
	doc.estado = "Publicada"
	doc.save(ignore_permissions=True)
	_sincronizar_supplier(doc)
	limpiar_cache(doc.supplier)  # spec 15.4: the public page reads the new snapshot at once
	# files the previous version showed and the new one (nor the draft) no longer uses are deleted now (FAIL 1)
	_recolectar_archivos(doc, urls_vivas_antes - _urls_snapshot(doc))
	_nota(doc, antes, _("Aprobada y publicada (versión {0})").format(doc.version_publicada))
	return {"ok": True, **_resumen(doc)}


@frappe.whitelist(methods=["POST"])
def rechazar(name, motivo=None):
	"""Operaciones / System Manager only: En revisión → Rechazada (F1) with a required reason the carrier reads in
	"Mi página"; the published snapshot, if any, stays live."""
	_solo_revisores()
	motivo = " ".join(cstr(motivo).split())
	if not motivo:
		frappe.throw(_("Indica el motivo del rechazo."), DatosInvalidos)
	doc = frappe.get_doc(DOCTYPE_PAGINA, name)
	_exigir_en_revision(doc, _("rechazar"))
	antes = doc.estado
	doc.flags.transicion_permitida = True
	doc.estado = "Rechazada"
	doc.motivo_rechazo = motivo[:MAX_MOTIVO]
	doc.save(ignore_permissions=True)
	_nota(doc, antes, _("Rechazada: {0}").format(doc.motivo_rechazo))
	return {"ok": True, **_resumen(doc)}


def construir_snapshot(doc):
	"""The published copy (spec 3.6; schema 1, the shape the P1 patch writes and the P2 page reads) from the draft
	fields. Client and testimonial rows carry `consentimiento` and only rows with consent are written: the public page
	renders consentimiento = 1 only, so approved clients appear and rows without consent never reach the snapshot."""
	return {
		"schema": 1,
		"titulo_hero": doc.titulo_hero or "",
		"subtitulo_hero": doc.subtitulo_hero or "",
		"imagen_hero": doc.imagen_hero or "",
		"logo": doc.logo or "",
		"quienes_somos": doc.quienes_somos or "",
		"anos_experiencia": cint(doc.anos_experiencia),
		"colores": _colores_resueltos(doc),  # F5 / spec 3.6: the resolved palette, #RRGGBB with on_* like the P1 patch
		"mostrar": {clave: bool(cint(doc.get("mostrar_" + clave))) for clave in ("unidades", "cobertura", "rutas", "horario")},
		"galeria": [{"imagen": fila.imagen or "", "descripcion": fila.descripcion or ""} for fila in doc.get("galeria") or []],
		"clientes": [
			{"nombre": fila.nombre or "", "logo": fila.logo or "", "consentimiento": 1}
			for fila in doc.get("clientes") or []
			if cint(fila.consentimiento)
		],
		"testimonios": [
			{"autor": fila.autor or "", "empresa": fila.empresa or "", "texto": fila.texto or "", "consentimiento": 1}
			for fila in doc.get("testimonios") or []
			if cint(fila.consentimiento)
		],
		"preguntas": [{"pregunta": fila.pregunta or "", "respuesta": fila.respuesta or ""} for fila in doc.get("preguntas") or []],
	}


def tipo_imagen(contenido):
	"""jpg / png / webp from the file's own bytes (never the extension), or None."""
	for extension, firma in FIRMAS_IMAGEN:
		if contenido.startswith(firma):
			return extension
	if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
		return "webp"
	return None


def imagen_decodificable(contenido):
	"""Pillow opens, verifies and fully decodes the bytes, so a truncated or corrupt file is refused with a 400 here and
	never a 500 later. Frappe switches ImageFile.LOAD_TRUNCATED_IMAGES on globally; it is off for this check so a cut
	file does not decode as a half image."""
	anterior = ImageFile.LOAD_TRUNCATED_IMAGES
	ImageFile.LOAD_TRUNCATED_IMAGES = False
	try:
		with Image.open(io.BytesIO(contenido)) as imagen:
			imagen.verify()
		with Image.open(io.BytesIO(contenido)) as imagen:
			imagen.load()
		return True
	except Exception:
		return False
	finally:
		ImageFile.LOAD_TRUNCATED_IMAGES = anterior


def contar_archivos(nombre):
	"""Slots in use: the editor's recorded uploads that still have a public File row attached to the page. Staff
	attachments never count (they are never the carrier's to free)."""
	urls = _urls_subidas(nombre)
	if not urls:
		return 0
	presentes = frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": DOCTYPE_PAGINA,
			"attached_to_name": nombre,
			"is_private": 0,
			"file_url": ["in", sorted(urls)],
		},
		pluck="file_url",
	)
	return len(urls & set(presentes))


def _colores_resueltos(doc):
	"""F5 / spec 3.6: the snapshot carries the resolved palette (#RRGGBB plus on_primario / on_secundario) as the P1
	patch writes it, never raw or empty values; an invalid colour or a weak contrast is the same Spanish error the
	controller gives."""
	try:
		return colores.resolver(
			{
				"primario": doc.color_primario,
				"secundario": doc.color_secundario,
				"fondo": doc.color_fondo,
				"texto": doc.color_texto,
			}
		)
	except ValueError as e:
		frappe.throw(str(e), frappe.ValidationError)


def _exigir_en_revision(doc, accion):
	"""F1 (spec 3.4): the reviewers act only on a page the carrier sent to review."""
	if doc.estado not in ESTADOS_REVISABLES:
		frappe.throw(
			_("Solo se puede {0} una página En revisión (estado actual: {1}).").format(accion, doc.estado), DatosInvalidos
		)


def _version_cambiada(doc):
	"""F1: True when the draft was saved after it was sent to review (enviado_en carries the `modified` of the sent
	version) or when it was never sent."""
	if not doc.enviado_en:
		return True
	return str(get_datetime(doc.modified)) != str(get_datetime(doc.enviado_en))


def resumen_pagina(supplier):
	"""The state block of the editor (operacion.py): estado, rejection reason, published version and stamps."""
	if frappe.db.exists(DOCTYPE_PAGINA, supplier):
		return _resumen(frappe.get_doc(DOCTYPE_PAGINA, supplier))
	return {"existe": False, "estado": "Borrador", "motivo_rechazo": "", "version_publicada": 0, "publicado_en": "", "enviado_en": ""}


def _resumen(doc):
	return {
		"existe": not doc.is_new(),
		"estado": doc.estado,
		"motivo_rechazo": doc.motivo_rechazo or "",
		"version_publicada": cint(doc.version_publicada),
		"publicado_en": format_datetime(doc.publicado_en) if doc.publicado_en else "",
		"enviado_en": format_datetime(doc.enviado_en) if doc.enviado_en else "",
		"archivos": contar_archivos(doc.name) if not doc.is_new() else 0,
		"maximo_archivos": MAX_ARCHIVOS_PAGINA,
		"avisos": list(doc.flags.avisos or []),  # Spanish notices of the save (a legacy logo emptied, for instance)
	}


def _solo_revisores():
	if not set(frappe.get_roles()) & ROLES_REVISION:
		frappe.throw(_("Solo Operaciones puede aprobar o rechazar páginas."), frappe.PermissionError)


def _pagina(supplier, crear):
	if frappe.db.exists(DOCTYPE_PAGINA, supplier):
		return frappe.get_doc(DOCTYPE_PAGINA, supplier)
	if not crear:
		frappe.throw(_("Guarda primero tu página."), DatosInvalidos)
	doc = frappe.new_doc(DOCTYPE_PAGINA)
	doc.supplier = supplier
	doc.estado = "Borrador"
	return doc


def _datos_borrador(datos):
	if isinstance(datos, str):
		try:
			datos = json.loads(datos or "{}")
		except ValueError:
			frappe.throw(_("Datos del borrador no válidos."), DatosInvalidos)
	if not isinstance(datos, dict):
		frappe.throw(_("Datos del borrador no válidos."), DatosInvalidos)
	desconocidos = sorted(set(datos) - CAMPOS_BORRADOR)
	if desconocidos:
		frappe.throw(
			_("Campos no permitidos en el borrador: {0}.").format(", ".join(str(c) for c in desconocidos)),
			DatosInvalidos,
		)
	return datos


def _aplicar_borrador(doc, datos):
	"""Write the accepted keys onto the document without trimming or cutting texts (the controller rejects by
	length); images and colors are stripped, checks become 0 / 1, rows keep their saved name when they send it."""
	for campo in CAMPOS_TEXTO:
		if campo in datos:
			doc.set(campo, cstr(datos[campo]) if datos[campo] is not None else None)
	if "anos_experiencia" in datos:
		doc.anos_experiencia = datos["anos_experiencia"]  # N7: the controller applies cint and the 0-99 range
	for campo in CAMPOS_IMAGEN + CAMPOS_COLOR:
		if campo in datos:
			doc.set(campo, (cstr(datos[campo]).strip() or None) if datos[campo] is not None else None)
	for campo in CAMPOS_MOSTRAR:
		if campo in datos:
			doc.set(campo, 1 if datos[campo] in VERDADERO else 0)
	for tabla, campos in TABLAS.items():
		if tabla in datos:
			_aplicar_tabla(doc, tabla, campos, datos[tabla])


def _aplicar_tabla(doc, tabla, campos, filas):
	if not isinstance(filas, list):
		frappe.throw(_("{0}: se esperaba una lista de filas.").format(tabla), DatosInvalidos)
	existentes = {}
	for fila in doc.get(tabla) or []:
		if fila.name:
			existentes[fila.name] = fila
	doc.set(tabla, [])
	for fila in filas:
		if not isinstance(fila, dict):
			frappe.throw(_("{0}: fila no válida.").format(tabla), DatosInvalidos)
		extra = sorted(set(fila) - set(campos) - {"name", "idx"})
		if extra:
			frappe.throw(
				_("{0}: campos no permitidos en la fila: {1}.").format(tabla, ", ".join(str(c) for c in extra)),
				DatosInvalidos,
			)
		nombre_fila = fila.get("name")
		if nombre_fila is not None and not isinstance(nombre_fila, str):
			frappe.throw(_("{0}: el identificador de la fila no es válido.").format(tabla), DatosInvalidos)  # FAIL 3
		valores = {}
		for campo in campos:
			if campo in fila:
				valores[campo] = _valor_fila(campo, fila[campo])
		_exigir_obligatorios(tabla, len(doc.get(tabla) or []) + 1, valores)
		previa = existentes.get(nombre_fila)
		if previa is not None:
			previa.update(valores)
			previa.idx = None  # re-appended in the posted order
			doc.append(tabla, previa)
		else:
			doc.append(tabla, valores)


def _valor_fila(campo, valor):
	if campo == "consentimiento":
		return 1 if valor in VERDADERO else 0
	if valor is None:
		return None
	if campo in CAMPOS_IMAGEN_FILA:
		return cstr(valor).strip() or None
	return cstr(valor)


def _sincronizar_supplier(doc):
	"""The Supplier card follows the approved page, empty values included (owner decision, instructions-26122514 item
	4a): custom_color = color_primario, custom_logo = logo, custom_descripcion_publica = quienes_somos[:300]; removing a
	logo or a colour on the page clears the Supplier field and the public page follows. Written with db.set_value (no
	Supplier.validate round trip); the caller drops the cache."""
	frappe.db.set_value(
		"Supplier",
		doc.supplier,
		{
			"custom_color": doc.color_primario or "",
			"custom_logo": doc.logo or "",
			"custom_descripcion_publica": (doc.quienes_somos or "").strip()[:300],
		},
	)


def _nota(doc, antes, texto):
	"""Timeline note on the page's Desk form: who, when, from → to."""
	doc.add_comment(
		"Info",
		_("{0} por {1} el {2}: {3} → {4}.").format(texto, frappe.session.user, format_datetime(now_datetime()), antes, doc.estado),
	)


def _quitar_referencia(doc, url, campo, fila=None):
	"""Drop ONE draft reference to an image, the copy the carrier clicked (FAIL 1, instructions-26122517): the logo /
	hero field is blanked, the saved gallery row `fila` that shows it is removed whole (imagen is required: an emptied
	row would fail to save, FAIL 2), the saved client row `fila` keeps its name and loses its logo. Other copies of the
	same URL in the draft stay. Saved at once when something changed (the save moves `modified`, so a page En revisión
	has to be re-sent). The live snapshot is never touched here. Returns True when a reference was removed."""
	cambiado = False
	if campo in CAMPOS_IMAGEN:
		if doc.get(campo) == url:
			doc.set(campo, None)
			cambiado = True
	elif campo == "galeria" and fila:
		filas = doc.get("galeria") or []
		conservadas = [f for f in filas if not (f.name == fila and f.imagen == url)]
		if len(conservadas) != len(filas):
			doc.set("galeria", [])
			for f in conservadas:
				f.idx = None
				doc.append("galeria", f)
			cambiado = True
	elif campo == "clientes" and fila:
		for f in doc.get("clientes") or []:
			if f.name == fila and f.logo == url:
				f.logo = None
				cambiado = True
	if cambiado:
		doc.save(ignore_permissions=True)
	return cambiado


def _urls_snapshot(doc):
	"""Public files the LIVE version (contenido_publicado) shows: never deleted while that version is live (FAIL 1)."""
	snapshot = doc.contenido_publicado
	if isinstance(snapshot, str):
		try:
			snapshot = json.loads(snapshot or "{}")
		except ValueError:
			snapshot = {}
	if not isinstance(snapshot, dict):
		return set()
	urls = {snapshot.get("logo"), snapshot.get("imagen_hero")}
	for fila in snapshot.get("galeria") or []:
		if isinstance(fila, dict):
			urls.add(fila.get("imagen"))
	for fila in snapshot.get("clientes") or []:
		if isinstance(fila, dict):
			urls.add(fila.get("logo"))
	return {u for u in urls if isinstance(u, str) and u}


def _urls_borrador(doc):
	"""Public files the draft fields and rows reference right now."""
	urls = {doc.get("logo"), doc.get("imagen_hero")}
	urls.update(fila.imagen for fila in doc.get("galeria") or [])
	urls.update(fila.logo for fila in doc.get("clientes") or [])
	return {u for u in urls if u}


def _subidas(nombre):
	"""The editor's uploads recorded on the page (archivos_subidos, written by subir_imagen only): a list of
	{url, archivo (File name), campo, en (upload time)}. Malformed content reads as nothing recorded."""
	crudo = frappe.db.get_value(DOCTYPE_PAGINA, nombre, "archivos_subidos") if nombre else None
	try:
		datos = json.loads(crudo) if crudo else []
	except ValueError:
		datos = []
	if not isinstance(datos, list):
		return []
	return [d for d in datos if isinstance(d, dict) and isinstance(d.get("url"), str) and d["url"]]


def _urls_subidas(nombre):
	return {s["url"] for s in _subidas(nombre)}


def _guardar_subidas(nombre, subidas):
	"""Written apart from the document (no validate, `modified` untouched: an upload is not an edit of the draft)."""
	frappe.db.set_value(
		DOCTYPE_PAGINA, nombre, "archivos_subidos", frappe.as_json(subidas) if subidas else None, update_modified=False
	)


def _registrar_subida(nombre, archivo_doc, campo):
	"""Record an upload. Frappe reuses the URL of an identical file (content hash), so a URL already recorded keeps
	its first record: every later File row with that URL on the page (a re-upload, the twin rows the attach hook
	creates for logo / imagen_hero) is newer than `en` and goes with it."""
	subidas = _subidas(nombre)
	if archivo_doc.file_url in {s["url"] for s in subidas}:
		return
	subidas.append(
		{"url": archivo_doc.file_url, "archivo": archivo_doc.name, "campo": campo, "en": str(archivo_doc.creation)}
	)
	_guardar_subidas(nombre, subidas)


def _recolectar_archivos(doc, candidatos=()):
	"""Delete the editor's OWN uploads (the URLs recorded by subir_imagen) that neither the live snapshot nor the draft
	uses: the ones whose reference was just removed or replaced (`candidatos`) and abandoned uploads older than
	MINUTOS_SUBIDA_PENDIENTE. Never a private file, never a file attached by other means (a staff PDF, a Desk
	attachment): FAIL 2, instructions-26122517. A file the live version still shows is kept whatever the draft says
	(FAIL 1); it goes when a later approval stops using it. For a collected URL every public File row attached to the
	page since the upload goes (the upload and its twin rows), so the file leaves the disk when no other File shares its
	content. Records whose rows are all gone (deleted in the Desk) are dropped. Returns the URLs deleted."""
	subidas = _subidas(doc.name)
	if not subidas:
		return []
	vivos = _urls_snapshot(doc) | _urls_borrador(doc)
	limite = add_to_date(now_datetime(), minutes=-MINUTOS_SUBIDA_PENDIENTE)
	filas = frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": DOCTYPE_PAGINA,
			"attached_to_name": doc.name,
			"is_private": 0,
			"file_url": ["in", sorted({s["url"] for s in subidas})],
		},
		fields=["name", "file_url", "creation"],
	)
	por_url = {}
	for fila in filas:
		por_url.setdefault(fila.file_url, []).append(fila)
	borrados, restantes = [], []
	for subida in subidas:
		url = subida["url"]
		if url not in por_url:
			continue  # nothing of this upload is attached to the page any more: the record goes
		if url in vivos:
			restantes.append(subida)
			continue
		if url not in candidatos and get_datetime(subida.get("en") or now_datetime()) > limite:
			restantes.append(subida)  # uploaded a moment ago: the carrier is still placing it in the draft
			continue
		desde = get_datetime(subida.get("en")) if subida.get("en") else None
		for fila in por_url[url]:
			if fila.name == subida.get("archivo") or desde is None or get_datetime(fila.creation) >= desde:
				frappe.delete_doc("File", fila.name, ignore_permissions=True)
		borrados.append(url)
	if len(restantes) != len(subidas):
		_guardar_subidas(doc.name, restantes)
	return borrados


def _exigir_archivos_existentes(doc):
	"""A /files/ URL whose file no longer exists is never saved nor published (FAIL 1, instructions-26122517): the
	draft's public image URLs must have a File row and the file on disk. Values that are not well-formed public URLs
	are left to the controller's spec 11.4 message."""
	for url in sorted(_urls_borrador(doc)):
		if not imagen_publica(url):
			continue
		nombre = frappe.db.get_value("File", {"file_url": url}, "name")
		if not nombre or not frappe.get_doc("File", nombre).exists_on_disk():
			frappe.throw(
				_("La imagen {0} ya no existe en el sitio: quítala del borrador y súbela de nuevo.").format(url),
				DatosInvalidos,
			)


def _exigir_obligatorios(tabla, numero, valores):
	"""Required row fields answer a 400 in Spanish before Frappe's mandatory error (417): a gallery row without its
	image, for instance (FAIL 2). Check fields count as present with 0."""
	meta = frappe.get_meta(frappe.get_meta(DOCTYPE_PAGINA).get_field(tabla).options)
	for df in meta.fields:
		if not df.reqd or df.fieldtype in ("Check", "Int"):
			continue
		if not cstr(valores.get(df.fieldname) or "").strip():
			if tabla == "galeria" and df.fieldname == "imagen":
				mensaje = _("Galería, fila {0}: sube una imagen o quita la fila.").format(numero)
			else:
				mensaje = _("{0}, fila {1}: {2} es obligatorio.").format(tabla, numero, _(df.label or df.fieldname))
			frappe.throw(mensaje, DatosInvalidos)


def _mismo_instante(a, b):
	"""Two datetimes agree; when either side lacks microseconds (a Desk value), the comparison is at second level."""
	da, db = get_datetime(a), get_datetime(b)
	if not da or not db:
		return False
	if da.microsecond and db.microsecond:
		return da == db
	return da.replace(microsecond=0) == db.replace(microsecond=0)


def _archivo_subido(mensaje=None):
	request = getattr(frappe.local, "request", None)
	archivos = getattr(request, "files", None) if request is not None else None
	archivo = archivos.get("file") if archivos else None
	if archivo is None:
		frappe.throw(mensaje or _("Adjunta una imagen."), DatosInvalidos)
	return archivo


# --- P4b: carrier verification (spec 3.8, 3.5 with D6 / D9 / D10, 11; instructions-26122522) ------------------------
# The rules live in enfa_marketplace.verificacion; these endpoints resolve the carrier (supplier_del_usuario, the same
# gate as the editor) or the reviewer role and hand over. The documents are PRIVATE Files attached to the Supplier:
# never served by the landing, a snapshot or a guest endpoint; only the badge is public. Verification never publishes
# the page and aprobar never verifies.

CAMPOS_DOCUMENTO_VERIFICACION = tuple(verificacion.CAMPOS_DOCUMENTO)


@frappe.whitelist(methods=["POST"])
def subir_documento_verificacion(slug, campo):
	"""Multipart upload of the tax certificate or the SICT permit document: PDF, JPG or PNG by content (never by
	extension), up to 5 MB, stored PRIVATE and attached to the Supplier field. Points the field at it, sends the
	verification back to Sin verificar (a document changed) and drops the previous upload of that field. Owner only."""
	supplier = supplier_del_usuario(slug)
	if campo not in CAMPOS_DOCUMENTO_VERIFICACION:
		frappe.throw(_("Documento no válido."), DatosInvalidos)
	archivo = _archivo_subido(_("Adjunta el documento."))
	contenido = archivo.stream.read(verificacion.MAX_DOCUMENTO_BYTES + 1)
	if not contenido:
		frappe.throw(_("Adjunta el documento."), DatosInvalidos)
	if len(contenido) > verificacion.MAX_DOCUMENTO_BYTES:
		frappe.throw(
			_("El documento supera {0} MB.").format(verificacion.MAX_DOCUMENTO_BYTES // (1024 * 1024)), DatosInvalidos
		)
	extension = verificacion.tipo_documento(contenido)
	if not extension:
		frappe.throw(_("Solo se aceptan documentos PDF, JPG o PNG."), DatosInvalidos)
	legible = verificacion.documento_legible(contenido, extension)  # a damaged or password-protected file is a 400, never a 500
	if legible == "cifrado":
		frappe.throw(_(verificacion.MENSAJE_CIFRADO), DatosInvalidos)
	if legible != "ok":
		frappe.throw(_(verificacion.MENSAJE_DANADO), DatosInvalidos)
	nombre = f"{frappe.scrub(slug or supplier)}-{campo.replace('custom_', '')}-{frappe.generate_hash(length=10)}.{extension}"
	archivo_doc = frappe.get_doc(
		{
			"doctype": "File",
			"attached_to_doctype": "Supplier",
			"attached_to_name": supplier,
			"attached_to_field": campo,
			"folder": "Home/Attachments",
			"file_name": nombre,
			"is_private": 1,
			"content": contenido,
		}
	).insert(ignore_permissions=True)
	verificacion.guardar_documento(supplier, campo, archivo_doc)
	return {"ok": True, "campo": campo, **verificacion.resumen(supplier)}


@frappe.whitelist(methods=["POST"])
def enviar_verificacion(slug, rfc, permiso, tipo_permiso=None):
	"""Owner only: RFC (12 / 13 characters, SAT format), permit number and type (only SICT qualifies), both documents
	uploaded → En revisión. tax_id is stored only when empty or unchanged; a differing stored RFC stores nothing and
	points the carrier to the staff."""
	supplier = supplier_del_usuario(slug)
	resultado = verificacion.enviar(supplier, rfc, permiso, tipo_permiso)
	limpiar_cache(supplier)
	return {"ok": True, **resultado}


@frappe.whitelist(methods=["POST"])
def verificar(supplier, modificado=None):
	"""Operaciones / System Manager only, on a request En revisión and on the version the reviewer opened (the Desk
	sends the Supplier's `modified` it displayed; a request changed or re-sent since is refused, F1): the four items
	present and valid → Verificado, who / when stamped. Separate from the page review: it never sets the page
	Publicada and aprobar never verifies."""
	supplier = cstr(supplier)
	resultado = verificacion.verificar(supplier, modificado)
	limpiar_cache(supplier)
	return {"ok": True, **resultado}


@frappe.whitelist(methods=["POST"])
def rechazar_verificacion(supplier, motivo=None, modificado=None):
	"""Operaciones / System Manager only, on a request En revisión and on the version the reviewer opened (F1):
	Rechazado with a required reason the carrier reads in its portal."""
	supplier = cstr(supplier)
	resultado = verificacion.rechazar(supplier, motivo, modificado)
	limpiar_cache(supplier)
	return {"ok": True, **resultado}


@frappe.whitelist(methods=["POST"])
def revocar_verificacion(supplier, motivo=None, modificado=None):
	"""Operaciones / System Manager only (owner approved, instructions-26122602): a Supplier Verificado, on the version
	the reviewer opened → Rechazado with a required reason the carrier reads in its portal; who / when recorded as a
	comment on the Supplier's timeline."""
	supplier = cstr(supplier)
	resultado = verificacion.revocar(supplier, motivo, modificado)
	limpiar_cache(supplier)
	return {"ok": True, **resultado}
