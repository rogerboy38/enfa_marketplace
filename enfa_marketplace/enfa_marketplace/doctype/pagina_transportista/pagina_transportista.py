# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Página pública de un transportista (Landing P1, instructions-26122401): borrador editable con colores, textos,
galería, clientes, testimonios y preguntas; la publicación congela una copia en contenido_publicado. El estado lo
maneja el controlador (sin Workflow). Las validaciones se omiten dentro de parches (frappe.flags.in_patch) y nunca
recortan ni modifican los textos: solo rechazan por longitud, color inválido, contraste o límites del plan."""

import frappe
from frappe import _
from frappe.model.document import Document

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
		self._validar_colores()
		self._validar_longitudes()
		self._validar_experiencia()
		self._validar_limites()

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
			frappe.throw(str(e), frappe.ValidationError)

	def _validar_longitudes(self):
		# length-only rejection: the text is never stripped nor mutated
		for campo, maximo, etiqueta in (
			("quienes_somos", MAX_QUIENES_SOMOS, _("¿Quiénes somos?")),
			("titulo_hero", MAX_TITULO_HERO, _("Título principal")),
			("subtitulo_hero", MAX_SUBTITULO_HERO, _("Subtítulo")),
		):
			if len(self.get(campo) or "") > maximo:
				frappe.throw(
					_("{0} supera el máximo de {1} caracteres.").format(etiqueta, maximo), frappe.ValidationError
				)

	def _validar_experiencia(self):
		if self.anos_experiencia is not None and (self.anos_experiencia < 0 or self.anos_experiencia > 99):
			frappe.throw(_("Los años de experiencia deben estar entre 0 y 99."), frappe.ValidationError)

	def _validar_limites(self):
		# the plan caps what the page may hold; rows are never deleted on a downgrade, saving is blocked instead
		plan = frappe.db.get_value("Supplier", self.supplier, "custom_plan") or PLAN_DEFAULT
		limites = PLAN_LIMITS.get(plan) or PLAN_LIMITS[PLAN_DEFAULT]
		for tabla, etiqueta in (
			("galeria", _("Galería")),
			("clientes", _("Clientes")),
			("testimonios", _("Testimonios")),
		):
			if len(self.get(tabla) or []) > limites[tabla]:
				frappe.throw(
					_("{0}: el plan {1} permite como máximo {2} elementos.").format(etiqueta, plan, limites[tabla]),
					frappe.ValidationError,
				)
		if self.get("preguntas") and not limites["faq"]:
			frappe.throw(
				_("Las preguntas frecuentes no están incluidas en el plan {0}.").format(plan), frappe.ValidationError
			)
