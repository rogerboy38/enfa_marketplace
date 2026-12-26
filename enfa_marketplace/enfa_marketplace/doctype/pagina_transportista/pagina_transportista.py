# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Página pública de un transportista (Landing P1, instructions-26122401; editor y revisión P4, instructions-26122513):
borrador editable con colores, textos, galería, clientes, testimonios y preguntas; la publicación congela una copia en
contenido_publicado. El estado lo maneja el controlador (sin Workflow): solo los métodos del portal y del Desk en
api.landing (guardar_borrador, enviar_revision, aprobar, rechazar) lo cambian, con la bandera
flags.transicion_permitida; un guardado directo de una página existente que mueva el estado o los campos de
publicación se rechaza (N3). Las validaciones se omiten dentro de parches (frappe.flags.in_patch) y nunca recortan ni
modifican los textos: solo rechazan por longitud, color inválido, contraste, imagen no pública (spec 11.4) o límites
del plan. Límites conscientes de una baja de plan (OD-2, spec 3.5): las filas que ya existen se conservan aunque
excedan el plan nuevo (la página pública las recorta al renderizar); solo se rechazan filas nuevas por encima del
límite. Excepción única (instructions-26122517): un logo heredado que no es un archivo público (el parche P1 copió
Supplier.custom_logo, a veces un enlace https://) no bloquea el guardado: se vacía con un aviso en lugar de rechazar
la página entera; un valor externo NUEVO sigue rechazándose."""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from enfa_marketplace.landing import colores

PLAN_LIMITS = {
	"Gratis": {"galeria": 3, "clientes": 0, "testimonios": 0, "preguntas": 0, "rutas": False, "faq": False},
	"Pro": {"galeria": 12, "clientes": 8, "testimonios": 6, "preguntas": 0, "rutas": True, "faq": False},
	"Premium": {"galeria": 24, "clientes": 16, "testimonios": 12, "preguntas": 0, "rutas": True, "faq": True},
}
PLAN_DEFAULT = "Gratis"
MAX_QUIENES_SOMOS = 1500
MAX_TITULO_HERO = 80
MAX_SUBTITULO_HERO = 200
ESTADOS = ("Borrador", "En revisión", "Publicada", "Rechazada")
CAMPOS_PUBLICACION = ("contenido_publicado", "version_publicada", "publicado_en", "publicado_por", "enviado_en")
TABLAS_LIMITADAS = ("galeria", "clientes", "testimonios")
# spec 3.1 text limits of the child rows (the DocType JSON lengths), checked here in Spanish before Frappe's own
# CharacterLengthExceededError and for the Small Text fields Frappe does not cap
LIMITES_FILAS = (
	("galeria", "descripcion", 120),
	("clientes", "nombre", 80),
	("testimonios", "autor", 60),
	("testimonios", "empresa", 80),
	("testimonios", "texto", 400),
	("preguntas", "pregunta", 140),
	("preguntas", "respuesta", 600),
)
ENTERO = re.compile(r"^-?\d+$")
IMAGEN_PUBLICA_PREFIJO = "/files/"  # spec 11.4: only public uploads; never external URLs or /private/files


class DatosInvalidos(frappe.ValidationError):
	"""A value the carrier (or the visitor, for the P3 form) can fix: HTTP 400 in Spanish. frappe.ValidationError alone
	answers 417; the editor, the Desk and the public form all read the message from _server_messages."""

	http_status_code = 400


def imagen_publica(url):
	"""The URL when it is a public upload (/files/...), else "" : external http(s) URLs, /private/files, path tricks and
	control characters are refused. Used by the landing at render time (P2) and by the controller at save time (P4)."""
	url = (url or "").strip()
	if not url.startswith(IMAGEN_PUBLICA_PREFIJO) or ".." in url or "\\" in url:
		return ""
	for caracter in url:
		if caracter.isspace() or ord(caracter) < 32:
			return ""
	return url


class PaginaTransportista(Document):
	def validate(self):
		if not self.estado:
			self.estado = "Borrador"
		if not self.titulo_hero and self.supplier:
			# spec 3.1: the hero title defaults to the supplier name (S2, instructions-26122408)
			sn = frappe.db.get_value("Supplier", self.supplier, "supplier_name") or self.supplier
			self.titulo_hero = sn[:MAX_TITULO_HERO]
		if frappe.flags.in_patch:
			return
		self._validar_estado()
		self._validar_colores()
		self._validar_longitudes()
		self._validar_experiencia()
		self._validar_imagenes()
		self._validar_limites()

	def _validar_estado(self):
		"""N3: estado and the publication fields move only through the whitelisted transitions of api.landing, which
		set flags.transicion_permitida; a direct save of an existing page that changes them is refused. Inserting a
		page with a state (patches, staff, tests) stays allowed: a carrier never inserts one directly (the portal
		endpoints create it as Borrador)."""
		if self.estado not in ESTADOS:
			frappe.throw(_("Estado de página no válido."), DatosInvalidos)
		antes = self.get_doc_before_save()
		if antes is None or self.flags.transicion_permitida:
			return
		cambios = []
		for campo in ("estado", *CAMPOS_PUBLICACION):
			if _normal(self.get(campo)) != _normal(antes.get(campo)):
				cambios.append(campo)
		if cambios:
			frappe.throw(
				_("El estado y la publicación de la página solo cambian con los botones del portal y del Desk ({0}).").format(
					", ".join(cambios)
				),
				DatosInvalidos,
			)

	def _validar_colores(self):
		try:
			colores.resolver(
				{
					"primario": self.color_primario,
					"secundario": self.color_secundario,
					"fondo": self.color_fondo,
					"texto": self.color_texto,
				}
			)
		except ValueError as e:
			frappe.throw(str(e), DatosInvalidos)

	def _validar_longitudes(self):
		# length-only rejection: the text is never stripped nor mutated
		for campo, maximo, etiqueta in (
			("quienes_somos", MAX_QUIENES_SOMOS, _("¿Quiénes somos?")),
			("titulo_hero", MAX_TITULO_HERO, _("Título principal")),
			("subtitulo_hero", MAX_SUBTITULO_HERO, _("Subtítulo")),
		):
			if len(self.get(campo) or "") > maximo:
				frappe.throw(
					_("{0} supera el máximo de {1} caracteres.").format(etiqueta, maximo), DatosInvalidos
				)
		# F3 (spec 3.1): the rows too, server side, in Spanish
		etiquetas = {
			"galeria": _("Galería"),
			"clientes": _("Clientes"),
			"testimonios": _("Testimonios"),
			"preguntas": _("Preguntas frecuentes"),
		}
		for tabla, campo, maximo in LIMITES_FILAS:
			for fila in self.get(tabla) or []:
				if len(fila.get(campo) or "") > maximo:
					frappe.throw(
						_("{0}, fila {1}: {2} supera el máximo de {3} caracteres.").format(
							etiquetas[tabla], fila.idx or "?", campo, maximo
						),
						DatosInvalidos,
					)

	def _validar_experiencia(self):
		# N7: the editor may post text ("5"); only an integer 0-99 is accepted and stored as int. Text like "abc" is
		# refused instead of becoming 0 through cint (review note, instructions-26122514)
		if self.anos_experiencia in (None, ""):
			return
		texto = str(self.anos_experiencia).strip()
		if not ENTERO.match(texto) or not 0 <= cint(texto) <= 99:
			frappe.throw(_("Los años de experiencia deben ser un número entero entre 0 y 99."), DatosInvalidos)
		self.anos_experiencia = cint(texto)

	def _quitar_logo_legado(self):
		"""Migrated logos (instructions-26122517): a logo that is not a public upload and is unchanged since the saved
		page (the P1 patch copied Supplier.custom_logo, often an https:// link) must not block every save. It is
		emptied with a notice: msgprint for the Desk, flags.avisos for the portal editor (api.landing returns them). A
		NEW value outside /files/ is still refused by _validar_imagenes (spec 11.4); the v1_4 patch
		logo_pagina_transportista_legado cleans the stored rows."""
		logo = (self.logo or "").strip()
		if not logo or imagen_publica(logo):
			return
		antes = self.get_doc_before_save()
		if antes is None or (antes.logo or "").strip() != logo:
			return
		self.logo = None
		aviso = _("El logotipo anterior no era un archivo del sitio y se quitó de la página; súbelo de nuevo desde el editor.")
		self.flags.avisos = [*(self.flags.avisos or []), aviso]
		if not self.flags.editor_portal:
			frappe.msgprint(aviso, indicator="orange")

	def _validar_imagenes(self):
		"""Spec 11.4 (P2 deferred the save-time check to P4): image fields and row images hold public uploads only;
		an external URL, a private file or a path trick is refused instead of being dropped silently. The one
		exception is a legacy logo already stored on the page (_quitar_logo_legado)."""
		self._quitar_logo_legado()
		valores = [self.imagen_hero, self.logo]
		valores += [fila.imagen for fila in self.get("galeria") or []]
		valores += [fila.logo for fila in self.get("clientes") or []]
		for url in valores:
			if (url or "").strip() and not imagen_publica(url):
				frappe.throw(
					_(
						"Las imágenes deben subirse desde el editor (archivos públicos en /files/); no se aceptan URLs externas ni archivos privados."
					),
					DatosInvalidos,
				)

	def _validar_limites(self):
		"""Plan caps (spec 3.5) with the downgrade rule OD-2: rows that already exist on the saved page are kept even
		when the current plan allows fewer (the public page renders only the first `limite`); only NEW rows beyond the
		limit are refused, so a downgraded carrier keeps saving its page without deleting anything."""
		plan = frappe.db.get_value("Supplier", self.supplier, "custom_plan") or PLAN_DEFAULT
		limites = PLAN_LIMITS.get(plan) or PLAN_LIMITS[PLAN_DEFAULT]
		antes = self.get_doc_before_save()
		etiquetas = {"galeria": _("Galería"), "clientes": _("Clientes"), "testimonios": _("Testimonios")}
		for tabla in TABLAS_LIMITADAS:
			filas = self.get(tabla) or []
			if len(filas) <= limites[tabla]:
				continue
			if self._filas_nuevas(filas, antes, tabla):
				frappe.throw(
					_(
						"{0}: el plan {1} permite como máximo {2} elementos; las filas que ya tenías se conservan, pero no se pueden añadir más."
					).format(etiquetas[tabla], plan, limites[tabla]),
					DatosInvalidos,
				)
		preguntas = self.get("preguntas") or []
		if preguntas and not limites["faq"] and self._filas_nuevas(preguntas, antes, "preguntas"):
			frappe.throw(
				_("Las preguntas frecuentes no están incluidas en el plan {0}.").format(plan), DatosInvalidos
			)

	@staticmethod
	def _filas_nuevas(filas, antes, tabla):
		"""Rows without a saved name, or with a name the saved page does not have, are new."""
		previas = set()
		if antes is not None:
			for fila in antes.get(tabla) or []:
				if fila.name:
					previas.add(fila.name)
		return [fila for fila in filas if not fila.name or fila.name not in previas]


def _normal(valor):
	"""Empty, 0 and None compare equal for the state guard; everything else as text."""
	if valor in (None, "", 0):
		return None
	return str(valor)
