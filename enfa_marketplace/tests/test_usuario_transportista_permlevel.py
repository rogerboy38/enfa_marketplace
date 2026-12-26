# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""User.custom_transportista at permlevel 1 (instructions-26122417, security ticket).

Before the patch any signed-in user (system or website user) can point the field at any carrier by saving its own User
record; after it only System Manager writes it (Document.validate_higher_perm_levels resets other users' edits), the
patch audits the existing mapping and a second run is a no-op. Runs on a site with allow_tests (enfa-fresh); every
test rolls back to the BaseV5 savepoint and clears the User meta cache. The audit call is mocked because Error Log
rows survive the rollback. Self-contained since instructions-26122521: setUp puts the field back at permlevel 0 inside
the test transaction, so the tests verify the patch on any site, migrated or not."""

import json
from unittest.mock import patch

import frappe

from enfa_marketplace.patches.v1_4 import usuario_transportista_permlevel as parche
from enfa_marketplace.tests.test_plataforma_v5 import BaseV5

USUARIO = "zz-permlevel-usuario@example.com"
PORTAL = "zz-permlevel-portal@example.com"
STAFF = "zz-permlevel-staff@example.com"


class TestUsuarioTransportistaPermlevel(BaseV5):
	def setUp(self):
		super().setUp()
		# instructions-26122521: every test starts from the pre-patch state whatever the site has (a migrated site, a
		# fresh install through install.py and the lab all carry permlevel 1): the field goes back to permlevel 0 inside
		# the test transaction, as on a site before the patch, and the User meta is rebuilt; the BaseV5 rollback and
		# tearDown's cache clear restore the site. What each test asserts about the patch is unchanged.
		self.permlevel_sitio = frappe.db.get_value("Custom Field", parche.CAMPO, "permlevel")
		if self.permlevel_sitio != 0:
			frappe.db.set_value("Custom Field", parche.CAMPO, "permlevel", 0, update_modified=False)
			frappe.clear_cache(doctype="User")
		self.permlevel_inicial = frappe.db.get_value("Custom Field", parche.CAMPO, "permlevel")
		for email, tipo, roles in (
			(USUARIO, "System User", []),
			(PORTAL, "Website User", []),
			(STAFF, "System User", ["System Manager"]),
		):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": "ZZ Permlevel", "send_welcome_email": 0,
					 "user_type": tipo, "roles": [{"role": r} for r in roles]}
				).insert(ignore_permissions=True)

	def tearDown(self):
		super().tearDown()
		frappe.clear_cache(doctype="User")  # the rolled-back permlevel must not survive in the meta cache

	def guardar(self, como, usuario, supplier):
		"""Save a User record as `como`, pointing custom_transportista at `supplier`; returns the stored value."""
		frappe.set_user(como)
		try:
			doc = frappe.get_doc("User", usuario)
			doc.custom_transportista = supplier
			doc.save()
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []
		return frappe.db.get_value("User", usuario, "custom_transportista")

	def ejecutar(self):
		"""Run the patch with the audit call captured (no Error Log row is written); returns the captured calls."""
		with patch.object(parche.frappe, "log_error") as log_error:
			parche.execute()
		return log_error.call_args_list

	def test_antes_del_parche_cualquier_usuario_escribe_el_campo(self):
		if self.permlevel_inicial == parche.PERMLEVEL:
			self.skipTest("the site already runs the patch")
		self.assertEqual(self.guardar(USUARIO, USUARIO, self.t1), self.t1)  # the hole the patch closes
		self.assertEqual(self.guardar(PORTAL, PORTAL, self.t1), self.t1)

	def test_parche_restringe_a_system_manager(self):
		self.ejecutar()
		self.assertEqual(frappe.db.get_value("Custom Field", parche.CAMPO, "permlevel"), parche.PERMLEVEL)
		self.assertEqual(frappe.get_meta("User").get_field("custom_transportista").permlevel, parche.PERMLEVEL)
		# a signed-in user saving its own record: the field is reset, nothing is stored
		self.assertIsNone(self.guardar(USUARIO, USUARIO, self.t1))
		self.assertIsNone(self.guardar(PORTAL, PORTAL, self.t1))
		# System Manager (permlevel-1 write rule on User) still sets it
		self.assertEqual(self.guardar(STAFF, USUARIO, self.t1), self.t1)
		# and the restricted user cannot move it elsewhere
		self.assertEqual(self.guardar(USUARIO, USUARIO, self.t2), self.t1)

	def test_auditoria_e_idempotencia(self):
		frappe.db.set_value("User", USUARIO, "custom_transportista", self.t1)
		llamadas = self.ejecutar()
		self.assertEqual(len(llamadas), 1)
		self.assertEqual(llamadas[0].kwargs["title"], parche.TITULO_AUDITORIA)
		datos = json.loads(llamadas[0].kwargs["message"])
		self.assertEqual((datos["permlevel_anterior"], datos["permlevel_nuevo"]), (0, parche.PERMLEVEL))
		# user_type is whatever Frappe derived from the roles (a user without desk roles becomes a Website User)
		fila = [f for f in datos["mapeo"] if f["user"] == USUARIO]
		self.assertEqual([(f["supplier"], f["enabled"]) for f in fila], [(self.t1, 1)])
		self.assertEqual(datos["usuarios_con_transportista"], len(datos["mapeo"]))
		self.assertEqual(frappe.db.get_value("User", USUARIO, "custom_transportista"), self.t1)  # values untouched
		self.assertEqual(self.ejecutar(), [])  # second run: already permlevel 1, no second audit, no error
		self.assertEqual(frappe.db.get_value("Custom Field", parche.CAMPO, "permlevel"), parche.PERMLEVEL)

	def test_instalacion_nueva_corre_el_parche_tras_transportista_admin(self):
		"""install.after_install must call the v1_4 patch right after the v1_2 patch that creates the field (patches
		are marked as executed on a fresh install, never run). The real after_install seeds many records, so the order
		is asserted on its source and the two calls are exercised in that order with the field at permlevel 0."""
		import inspect

		from enfa_marketplace import install
		from enfa_marketplace.patches.v1_2 import transportista_admin

		fuente = inspect.getsource(install.after_install)
		self.assertLess(fuente.index("transportista_admin.execute()"), fuente.index("usuario_transportista_permlevel.execute()"))
		frappe.db.set_value("Custom Field", parche.CAMPO, "permlevel", 0, update_modified=False)  # as on a new site
		frappe.clear_cache(doctype="User")
		with patch.object(parche.frappe, "log_error"):
			transportista_admin.execute()  # field exists: no-op for it
			parche.execute()
		self.assertEqual(frappe.db.get_value("Custom Field", parche.CAMPO, "permlevel"), parche.PERMLEVEL)
		self.assertEqual(frappe.get_meta("User").get_field("custom_transportista").permlevel, parche.PERMLEVEL)

	def test_salida_del_migrate_sin_correos(self):
		import contextlib
		import io

		frappe.db.set_value("User", USUARIO, "custom_transportista", self.t1)
		salida = io.StringIO()
		with contextlib.redirect_stdout(salida):
			llamadas = self.ejecutar()
		texto = salida.getvalue()
		self.assertIn("1 usuario(s) con transportista auditados", texto)
		self.assertNotIn(USUARIO, texto)  # User.name is an e-mail: never printed
		self.assertIn("zz-…@example.com -> " + self.t1, texto)
		self.assertIn(USUARIO, llamadas[0].kwargs["message"])  # the full mapping stays in the Error Log row
		self.assertEqual(parche._redactar("ana.perez@example.com"), "ana…@example.com")
		self.assertEqual(parche._redactar("Administrator"), "Adm…")

	def test_auditoria_lista_el_mapeo_actual(self):
		frappe.db.set_value("User", PORTAL, "custom_transportista", self.t2)
		mapeo = parche.auditoria()
		fila = [f for f in mapeo if f["user"] == PORTAL]
		self.assertEqual([(f["supplier"], f["enabled"], f["user_type"]) for f in fila], [(self.t2, 1, "Website User")])
		self.assertTrue(all(fila["supplier"] for fila in mapeo))
