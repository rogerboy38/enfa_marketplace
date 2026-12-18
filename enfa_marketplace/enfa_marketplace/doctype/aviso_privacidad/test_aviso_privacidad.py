# Copyright (c) 2026, AMB WELLNESS and Contributors
# See license.txt

"""Aviso Privacidad (instructions-26121717): the /privacidad Web Page renders the latest published notice. Every test
rolls back."""

import frappe
from frappe.tests import IntegrationTestCase

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]

# The same query the Web Page main_section runs.
CONSULTA = dict(
	filters={"publicado": 1},
	fields=["titulo", "contenido", "version", "vigente_desde"],
	order_by="vigente_desde desc",
	limit=1,
)


class IntegrationTestAvisoPrivacidad(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def aviso(self, version, vigente_desde, publicado=1):
		return frappe.get_doc(
			{
				"doctype": "Aviso Privacidad",
				"titulo": "Aviso ZZ " + version,
				"contenido": "<p>Texto ZZ " + version + "</p>",
				"version": version,
				"vigente_desde": vigente_desde,
				"publicado": publicado,
			}
		).insert(ignore_permissions=True)

	def test_vigente_es_el_publicado_mas_reciente(self):
		self.aviso("ZZ-1", "2999-01-01")
		self.aviso("ZZ-2", "2999-06-01")
		self.aviso("ZZ-3", "2999-12-01", publicado=0)
		vigente = frappe.get_all("Aviso Privacidad", **CONSULTA)
		self.assertEqual(vigente[0].version, "ZZ-2")

	def test_solo_lectura_para_usuarios(self):
		meta = frappe.get_meta("Aviso Privacidad")
		perms = {p.role: p for p in meta.permissions}
		self.assertTrue(perms["All"].read)
		self.assertFalse(perms["All"].write or perms["All"].create or perms["All"].delete or perms["All"].share)
		self.assertTrue(meta.track_changes)

		aviso = self.aviso("ZZ-4", "2999-01-01")
		usuario = frappe.get_doc(
			{"doctype": "User", "email": "zz.aviso@example.com", "first_name": "ZZ", "user_type": "Website User",
			 "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		frappe.set_user(usuario.name)
		self.assertTrue(frappe.has_permission("Aviso Privacidad", "read", aviso))
		for ptype in ("write", "create", "delete"):
			self.assertFalse(frappe.has_permission("Aviso Privacidad", ptype, aviso), ptype)
