# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Carrier-admin correction of Viaje.estado_operativo (instructions-26122001, Stage 1, Desk only).

The operational state moves forward only, and the portal / WhatsApp paths stay that way. A wrong click is corrected
here instead: a user of the awarded carrier with the role Transportista Admin, or ENFA staff (System Manager), files a
request with a reason; another admin of that carrier, or staff, approves it and the trip moves to the requested state
(any valid one, earlier states included) with a full audit entry in Viaje.bitacora_operativa (correccion=1, solicitud,
motivo, solicitante, aprobador). Rejecting changes nothing on the trip.

Carrier admins see and act only on their own carrier's requests (User.custom_transportista, a Custom Field created by
the transportista_admin patch) and never resolve their own request. No portal, website or guest access."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now

ROL_ADMIN = "Transportista Admin"
ROL_STAFF = "System Manager"
ESTADOS_CORREGIBLES = ("Asignado", "En Transito", "Entregado")  # tracking statuses of an awarded, live trip
PENDIENTE, APROBADA, RECHAZADA = "Pendiente", "Aprobada", "Rechazada"


def es_staff(user=None):
	return ROL_STAFF in frappe.get_roles(user or frappe.session.user)


def transportista_de(user=None):
	"""The carrier a desk user acts for (User.custom_transportista), or None."""
	user = user or frappe.session.user
	if not user or user == "Guest" or not frappe.get_meta("User").has_field("custom_transportista"):
		return None
	return frappe.db.get_value("User", user, "custom_transportista")


class SolicitudCorreccionEstadoViaje(Document):
	def before_insert(self):
		self.solicitante = frappe.session.user
		self.fecha_solicitud = now()
		self.estado = PENDIENTE
		self.aprobador = self.fecha_resolucion = self.nota_resolucion = None

	def validate(self):
		self.validate_inmutable()
		if self.is_new():
			estados = self.validate_viaje()
			self.validate_estado_solicitado(estados)
			self.validate_solicitante()
			self.validate_unica_pendiente()

	def validate_viaje(self):
		"""Snapshot of the trip at request time; only an awarded, live trip has a state to correct."""
		viaje = frappe.get_doc("Viaje", self.viaje)
		if not viaje.cotizacion_aceptada or viaje.status not in ESTADOS_CORREGIBLES:
			frappe.throw(
				_("Solo se corrige el estado operativo de un viaje adjudicado (Asignado, En Transito o Entregado).")
			)
		self.transportista = viaje.transportista
		self.estado_actual = viaje.estado_operativo
		return viaje.estados_operativos()

	def validate_estado_solicitado(self, estados):
		if self.estado_solicitado not in estados:
			frappe.throw(_("Estado operativo no válido: {0}.").format(self.estado_solicitado))
		if self.estado_solicitado == self.estado_actual:
			frappe.throw(_("El viaje ya está en «{0}»: no hay nada que corregir.").format(self.estado_actual))

	def validate_solicitante(self):
		"""The requester is staff, or an admin of the trip's carrier (the DocType permissions say the same)."""
		roles = frappe.get_roles(self.solicitante)
		if ROL_STAFF in roles:
			return
		if ROL_ADMIN not in roles:
			frappe.throw(_("Solo un Transportista Admin o ENFA pueden solicitar una corrección."), frappe.PermissionError)
		if transportista_de(self.solicitante) != self.transportista:
			frappe.throw(_("El viaje {0} no es de tu transportista.").format(self.viaje), frappe.PermissionError)

	def validate_unica_pendiente(self):
		otra = frappe.db.exists(self.doctype, {"viaje": self.viaje, "estado": PENDIENTE, "name": ["!=", self.name]})
		if otra:
			frappe.throw(_("Ya hay una solicitud pendiente para {0}: {1}.").format(self.viaje, otra))

	def validate_inmutable(self):
		"""Once filed, a request is only resolved (aprobar / rechazar), never edited."""
		before = self.get_doc_before_save()
		if not before or self.flags.resolviendo:
			return
		if before.estado != PENDIENTE:
			frappe.throw(_("Una solicitud {0} ya no se modifica.").format(before.estado))
		if before.estado != self.estado:
			frappe.throw(_("El estado de la solicitud cambia solo con Aprobar o Rechazar."))
		for campo in ("viaje", "transportista", "estado_actual", "estado_solicitado", "motivo", "solicitante",
		              "fecha_solicitud", "aprobador", "fecha_resolucion", "nota_resolucion"):
			if (before.get(campo) or None) != (self.get(campo) or None):
				frappe.throw(_("La solicitud no se edita ({0}): crea otra.").format(_(self.meta.get_label(campo))))


def _solicitud_pendiente(nombre):
	doc = frappe.get_doc("Solicitud Correccion Estado Viaje", nombre)
	if doc.estado != PENDIENTE:
		frappe.throw(_("La solicitud {0} ya está {1}.").format(doc.name, doc.estado))
	return doc


def _puede_resolver(doc):
	"""Staff, or an admin of the request's carrier; never the requester (four eyes)."""
	user = frappe.session.user
	roles = frappe.get_roles(user)
	admin = ROL_ADMIN in roles and transportista_de(user) == doc.transportista
	if ROL_STAFF not in roles and not admin:
		frappe.throw(
			_("Solo un Transportista Admin de {0} o ENFA pueden resolver esta solicitud.").format(doc.transportista),
			frappe.PermissionError,
		)
	if user == doc.solicitante:
		frappe.throw(_("Quien solicita la corrección no puede resolverla."), frappe.PermissionError)


def _resolver(doc, estado, nota):
	doc.flags.resolviendo = True
	doc.estado = estado
	doc.aprobador = frappe.session.user
	doc.fecha_resolucion = now()
	doc.nota_resolucion = (nota or "").strip() or None
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def aprobar(solicitud, nota=None):
	"""Move the trip to estado_solicitado (earlier states included) with an audited bitácora entry; the Viaje save
	runs with ignore_permissions because the carrier admin has no Viaje write access: the gate is this function."""
	doc = _solicitud_pendiente(solicitud)
	_puede_resolver(doc)
	viaje = frappe.get_doc("Viaje", doc.viaje)
	if viaje.status not in ESTADOS_CORREGIBLES:
		frappe.throw(_("El viaje {0} está {1}: rechaza la solicitud.").format(viaje.name, viaje.status))
	if viaje.estado_operativo == doc.estado_solicitado:
		frappe.throw(_("El viaje ya está en «{0}»: rechaza la solicitud con una nota.").format(doc.estado_solicitado))
	viaje.flags.correccion_estado = frappe._dict(
		solicitud=doc.name, motivo=doc.motivo, solicitante=doc.solicitante, aprobador=frappe.session.user
	)
	viaje.estado_operativo = doc.estado_solicitado
	viaje.save(ignore_permissions=True)
	_resolver(doc, APROBADA, nota)
	return {"solicitud": doc.name, "viaje": viaje.name, "estado_operativo": viaje.estado_operativo, "status": viaje.status}


@frappe.whitelist(methods=["POST"])
def rechazar(solicitud, nota=None):
	"""Close the request without touching the trip; the note is kept for the audit."""
	doc = _solicitud_pendiente(solicitud)
	_puede_resolver(doc)
	_resolver(doc, RECHAZADA, nota)
	return {"solicitud": doc.name, "estado": doc.estado}


# permissions (hooks.py): carrier admins only reach their own carrier's requests, staff reach all


def has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if es_staff(user):
		return True
	transportista = doc.transportista or (doc.viaje and frappe.db.get_value("Viaje", doc.viaje, "transportista"))
	mio = transportista_de(user)
	return bool(mio) and transportista == mio


def permission_query_conditions(user=None):
	user = user or frappe.session.user
	if es_staff(user):
		return ""
	mio = transportista_de(user)
	return f"`tabSolicitud Correccion Estado Viaje`.`transportista` = {frappe.db.escape(mio)}" if mio else "1=0"


def viaje_permission_query_conditions(user=None):
	"""Transportista Admin has `select` on Viaje (to pick a trip in the request form), limited to its own trips;
	anyone who can read Viaje is not restricted here."""
	user = user or frappe.session.user
	if frappe.has_permission("Viaje", "read", user=user):
		return ""
	mio = transportista_de(user)
	return f"`tabViaje`.`transportista` = {frappe.db.escape(mio)}" if mio else "1=0"
