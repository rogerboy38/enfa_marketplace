"""Manual-onboarding bridge (instructions-26122212/13): when the bot cannot register someone by itself (ambiguous
role, carrier branch not available yet, channel error, missing data) it files a Solicitud Alta Manual, tells the person
that the team will contact them, and alerts operations. The alert always goes to the desk (assignment + notification
to the users of ENFA Settings.rol_aviso_alta_manual) and, when aviso_alta_manual_por_whatsapp is on, by WhatsApp to
ENFA Settings.whatsapp_aviso_alta_manual through the built-in Kapso client (a template, kapso_plantilla_aviso_alta_manual,
outside Meta's 24 h window). One open request per phone: a person who writes again updates the same request
(intentos, mensaje, ultimo_contacto) and gets no second alert; the hourly job reavisar_pendientes re-alerts requests
still Pendiente after horas_reaviso_alta_manual hours (0 = off). An alert that fails is recorded on the request and
never fails the call: the request is always in the panel."""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, now_datetime

from enfa_marketplace import kapso

DOCTYPE = "Solicitud Alta Manual"
PENDIENTE, EN_PROCESO, RESUELTA, DESCARTADA = "Pendiente", "En proceso", "Resuelta", "Descartada"
ABIERTAS = (PENDIENTE, EN_PROCESO)
ROL_DESCONOCIDO = "Desconocido"
ROLES = {"cliente": "Cliente", "transportista": "Transportista"}
MOTIVO_OTRO = "otro"
ROL_AVISO_DEFAULT = "Operaciones"
HORAS_REAVISO_DEFAULT = 24
MENSAJE_USUARIO_DEFAULT = "Gracias, ya avisé al equipo de Kordinia; una persona te contactará para completar tu registro."
AVISO_WHATSAPP = "Alta manual pendiente · {nombre} ({telefono}), rol {rol}, motivo {motivo}. Solicitud {solicitud}. Último mensaje: {mensaje}"


def config():
	def leer(campo):
		return frappe.db.get_single_value("ENFA Settings", campo)

	return frappe._dict(
		numero=cstr(leer("whatsapp_aviso_alta_manual")).strip(),
		por_whatsapp=bool(cint(leer("aviso_alta_manual_por_whatsapp"))),
		plantilla=cstr(leer("kapso_plantilla_aviso_alta_manual")).strip(),
		rol=cstr(leer("rol_aviso_alta_manual")).strip() or ROL_AVISO_DEFAULT,
		horas=cint(leer("horas_reaviso_alta_manual")),
		mensaje_usuario=cstr(leer("mensaje_alta_manual_usuario")).strip() or MENSAJE_USUARIO_DEFAULT,
	)


def texto_usuario():
	return config().mensaje_usuario


def motivos():
	return [m for m in (frappe.get_meta(DOCTYPE).get_options("motivo") or "").split("\n") if m]


def motivo_canonico(valor):
	"""One of the DocType's reasons, in any case or with spaces; anything else is `otro`."""
	valor = cstr(valor).strip().lower().replace(" ", "_")
	return valor if valor in motivos() else MOTIVO_OTRO


def rol_canonico(valor):
	return ROLES.get(cstr(valor).strip().lower(), ROL_DESCONOCIDO)


def _corto(valor, maximo):
	return " ".join(cstr(valor).split())[:maximo] or None


def solicitud_abierta(telefono):
	"""Name of the Pendiente / En proceso request of a phone (any stored E.164 variant), or None."""
	from enfa_marketplace.api.whatsapp import variantes_telefono

	variantes = variantes_telefono(telefono)
	if not variantes:
		return None
	return frappe.db.get_value(
		DOCTYPE, {"telefono": ["in", variantes], "estado": ["in", ABIERTAS]}, "name", order_by="creation desc"
	)


def registrar(telefono, motivo, rol, nombre, mensaje, codigo=None, lead=None, contacto=None, referido=None, cliente=None, transportista=None):
	"""Create the request, or update the open one of the phone (one open request per phone). Returns (doc, created).
	An update counts the attempt, keeps the latest message, and only fills what the request did not have yet; the
	original motivo stays (it is why the team was alerted)."""
	ahora = now_datetime()
	existente = solicitud_abierta(telefono)
	if existente:
		doc = frappe.get_doc(DOCTYPE, existente)
		doc.intentos = cint(doc.intentos) + 1
		doc.ultimo_contacto = ahora
		if mensaje:
			doc.mensaje = mensaje
		if nombre and not doc.nombre_perfil:
			doc.nombre_perfil = nombre
		if rol != ROL_DESCONOCIDO and doc.rol_declarado == ROL_DESCONOCIDO:
			doc.rol_declarado = rol
		for campo, valor in (
			("codigo_referido", codigo),
			("referido_promocion", referido),
			("lead", lead),
			("contact", contacto),
			("cliente", cliente),
			("transportista", transportista),
		):
			if valor and not doc.get(campo):
				doc.set(campo, valor)
		doc.flags.ignore_permissions = True
		doc.save()
		return doc, False
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"telefono": telefono,
			"nombre_perfil": nombre,
			"rol_declarado": rol,
			"motivo": motivo,
			"mensaje": mensaje,
			"codigo_referido": codigo,
			"referido_promocion": referido,
			"lead": lead,
			"contact": contacto,
			"cliente": cliente,
			"transportista": transportista,
			"estado": PENDIENTE,
			"intentos": 1,
			"fecha_solicitud": ahora,
			"ultimo_contacto": ahora,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc, True


def usuarios_del_rol(rol):
	"""Enabled desk users with the role (never Administrator or Guest)."""
	if not rol:
		return []
	usuarios = frappe.get_all("Has Role", filters={"role": rol, "parenttype": "User"}, pluck="parent")
	return sorted(
		{u for u in set(usuarios) if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")}
	)


def _asunto(doc, reaviso):
	asunto = _("Alta manual {0}: {1} ({2}), {3}, motivo {4}").format(
		doc.name, doc.nombre_perfil or _("sin nombre"), doc.telefono, doc.rol_declarado, doc.motivo
	)
	return (_("Reaviso") + " · " + asunto) if reaviso else asunto


def _notificar_panel(usuarios, doc, asunto, reaviso):
	"""First alert: a desk assignment (ToDo + its notification) to every user of the role. Re-alert: a desk
	notification per user (the assignment already exists)."""
	if not reaviso:
		from frappe.desk.form.assign_to import add as asignar

		asignar(
			{
				"assign_to": usuarios,
				"doctype": doc.doctype,
				"name": doc.name,
				"description": asunto,
				"notify": 1,
				"priority": "High",
			},
			ignore_permissions=True,
		)
		return
	for usuario in usuarios:
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": usuario,
				"type": "Alert",
				"document_type": doc.doctype,
				"document_name": doc.name,
				"subject": asunto,
				"from_user": frappe.session.user,
				"email_content": asunto,
			}
		).insert(ignore_permissions=True)


def _avisar_whatsapp(cfg, doc):
	"""WhatsApp to the admin number through the Kapso client: the configured template (parameters nombre, telefono,
	rol, motivo, solicitud) or free text. Returns (sent, error_code)."""
	if not cfg.numero:
		return False, "sin_numero_admin"
	if not kapso.configurado():
		return False, "kapso_no_configurado"
	nombre = doc.nombre_perfil or _("sin nombre")
	try:
		if cfg.plantilla:
			kapso.enviar_plantilla(cfg.numero, cfg.plantilla, [nombre, doc.telefono, doc.rol_declarado, doc.motivo, doc.name])
		else:
			kapso.enviar_texto(
				cfg.numero,
				AVISO_WHATSAPP.format(
					nombre=nombre,
					telefono=doc.telefono,
					rol=doc.rol_declarado,
					motivo=doc.motivo,
					solicitud=doc.name,
					mensaje=_corto(doc.mensaje, 200) or "-",
				),
			)
		return True, None
	except Exception:
		frappe.log_error(title=f"ENFA alta manual whatsapp {doc.name}", message=frappe.get_traceback())
		return False, "error_envio"


def avisar(doc, reaviso=False):
	"""Alert operations about a request: desk (always) and WhatsApp (when enabled). Records the alert on the request
	and returns {panel, whatsapp, motivo}: whatsapp is null when the WhatsApp alert is off. Never raises."""
	cfg = config()
	resultado = {"panel": False, "whatsapp": None, "motivo": None}
	usuarios = usuarios_del_rol(cfg.rol)
	if usuarios:
		try:
			_notificar_panel(usuarios, doc, _asunto(doc, reaviso), reaviso)
			resultado["panel"] = True
		except Exception:
			frappe.log_error(title=f"ENFA alta manual panel {doc.name}", message=frappe.get_traceback())
			resultado["motivo"] = "error_panel"
	else:
		resultado["motivo"] = "sin_usuarios_rol"
	canal = "panel" if resultado["panel"] else "ninguno"
	error_whatsapp = None
	if cfg.por_whatsapp:
		resultado["whatsapp"], error_whatsapp = _avisar_whatsapp(cfg, doc)
		if resultado["whatsapp"]:
			canal += "+whatsapp"
		elif resultado["motivo"] is None:
			resultado["motivo"] = error_whatsapp
	doc.db_set(
		{"aviso_admin_enviado": now_datetime(), "canal_aviso": canal, "aviso_whatsapp_error": error_whatsapp},
		update_modified=False,
	)
	return resultado


def reavisar_pendientes():
	"""Hourly job: re-alert requests still Pendiente whose last alert (or creation) is older than
	horas_reaviso_alta_manual; 0 turns it off. Returns how many were re-alerted."""
	cfg = config()
	if cfg.horas <= 0:
		return 0
	limite = add_to_date(now_datetime(), hours=-cfg.horas)
	nombres = frappe.get_all(
		DOCTYPE, filters={"estado": PENDIENTE, "aviso_admin_enviado": ["<", limite]}, pluck="name"
	) + frappe.get_all(
		DOCTYPE, filters={"estado": PENDIENTE, "aviso_admin_enviado": ["is", "not set"], "creation": ["<", limite]}, pluck="name"
	)
	for nombre in nombres:
		avisar(frappe.get_doc(DOCTYPE, nombre), reaviso=True)
	return len(nombres)
