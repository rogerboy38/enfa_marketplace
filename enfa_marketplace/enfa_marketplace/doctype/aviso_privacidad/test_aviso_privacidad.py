# Copyright (c) 2026, AMB WELLNESS and Contributors
# See license.txt

"""Aviso Privacidad (instructions-26121717): the /privacidad Web Page renders the latest published notice. Every test
rolls back."""

from unittest.mock import patch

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

	def sin_privacidad(self):
		"""Deletes the site's real page and notices inside the test transaction: any commit from here on would make
		that permanent, so commit fails the test (the patch once called reload_doc, whose sync commits)."""
		bloqueo = patch.object(frappe.db, "commit", side_effect=AssertionError("commit inside a privacy test"))
		bloqueo.start()
		self.addCleanup(bloqueo.stop)
		for name in frappe.get_all("Web Page", {"route": "privacidad"}, pluck="name"):
			frappe.delete_doc("Web Page", name, ignore_permissions=True, force=True)
		for name in frappe.get_all("Aviso Privacidad", pluck="name"):
			frappe.delete_doc("Aviso Privacidad", name, ignore_permissions=True, force=True)

	def test_patch_crea_pagina_y_aviso(self):
		from enfa_marketplace.patches.v1_2 import pagina_privacidad

		self.sin_privacidad()
		pagina_privacidad.execute()
		pagina_privacidad.execute()  # idempotent
		avisos = frappe.get_all("Aviso Privacidad", fields=["version", "publicado", "contenido"])
		self.assertEqual(len(avisos), 1)
		self.assertEqual((avisos[0].version, avisos[0].publicado), ("1.0", 1))
		self.assertIn("Derechos ARCO", avisos[0].contenido)
		paginas = frappe.get_all("Web Page", {"route": "privacidad"}, ["published", "dynamic_template", "main_section"])
		self.assertEqual(len(paginas), 1)
		self.assertEqual((paginas[0].published, paginas[0].dynamic_template), (1, 1))
		self.assertIn('frappe.get_all("Aviso Privacidad"', paginas[0].main_section)
		html = frappe.render_template(paginas[0].main_section, {})
		self.assertIn("Derechos ARCO", html)
		self.assertIn("Versión 1.0", html)

	def test_patch_no_sobrescribe(self):
		from enfa_marketplace.patches.v1_2 import pagina_privacidad

		self.sin_privacidad()
		self.aviso("ZZ-9", "2999-01-01")
		frappe.get_doc(
			{"doctype": "Web Page", "title": "Privacidad ZZ", "route": "privacidad", "published": 0,
			 "content_type": "Rich Text", "main_section": "<p>ZZ propia</p>"}
		).insert(ignore_permissions=True)
		pagina_privacidad.execute()
		self.assertEqual(frappe.get_all("Aviso Privacidad", pluck="version"), ["ZZ-9"])
		pagina = frappe.get_all("Web Page", {"route": "privacidad"}, ["published", "main_section"])
		self.assertEqual((pagina[0].published, pagina[0].main_section), (0, "<p>ZZ propia</p>"))
