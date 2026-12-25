# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""portal.get_party hardening (instructions-26122420, security ticket): the party comes only from the Portal Users
table. A website user who creates its own Contact linked to a Supplier or Customer gets None (so /operacion answers
403 and the landing preview, where P2 is present, answers 302); a Portal User row still works. Runs on a site with
allow_tests (enfa-fresh); every test rolls back to the BaseV5 savepoint."""

import importlib.util
from urllib.parse import parse_qsl, urlsplit

import frappe
from frappe.utils import set_request
from frappe.website.serve import get_response

from enfa_marketplace import portal
from enfa_marketplace.api.portal import supplier_del_usuario
from enfa_marketplace.tests.test_public_api import SLUG, BasePublico

INTRUSO = "zz-party-intruso@example.com"
PORTAL = "zz-party-portal@example.com"


class TestGetParty(BasePublico):
	def setUp(self):
		super().setUp()
		for email in (INTRUSO, PORTAL):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": "ZZ Party", "send_welcome_email": 0,
					 "user_type": "Website User"}
				).insert(ignore_permissions=True)

	def contacto_propio(self, email, party_type, party):
		"""The user creates its own Contact linked to the party, as stock Frappe allows (role All: create, if_owner);
		if the site's Contact permissions refuse it, the record is created for it (the fallback is the hole)."""
		doc = frappe.get_doc(
			{"doctype": "Contact", "first_name": "ZZ Intruso", "user": email, "email_ids": [{"email_id": email, "is_primary": 1}],
			 "links": [{"link_doctype": party_type, "link_name": party}]}
		)
		frappe.set_user(email)
		try:
			doc.insert()
			creado_como = email
		except frappe.PermissionError:
			frappe.local.message_log = []
			frappe.set_user("Administrator")
			doc.insert(ignore_permissions=True)
			creado_como = "Administrator"
		finally:
			frappe.set_user("Administrator")
		# the link exists either way: this is exactly what the removed fallback used to trust
		self.assertTrue(frappe.db.exists("Dynamic Link", {"parent": doc.name, "link_doctype": party_type, "link_name": party}))
		return creado_como

	def pagina(self, ruta, usuario):
		frappe.set_user(usuario)
		set_request(method="GET", path=ruta)
		frappe.local.form_dict = frappe._dict(parse_qsl(urlsplit(ruta).query))
		try:
			return get_response()
		finally:
			del frappe.local.request
			frappe.local.form_dict = frappe._dict()
			frappe.set_user("Administrator")

	def test_contacto_propio_no_da_acceso_como_transportista(self):
		self.contacto_propio(INTRUSO, "Supplier", self.t1)
		self.assertIsNone(portal.get_party("Supplier", INTRUSO))
		frappe.set_user(INTRUSO)
		try:
			self.assertIsNone(portal.get_party("Supplier"))
			self.assertRaises(frappe.PermissionError, portal.require_party, "Supplier")
			self.assertRaises(frappe.PermissionError, supplier_del_usuario, SLUG)
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/operacion", INTRUSO).status_code, 403)

	def test_contacto_propio_no_ve_la_vista_previa_de_la_landing(self):
		if importlib.util.find_spec("enfa_marketplace.www.transportista.landing") is None:
			self.skipTest("Landing P2 (feat/landing-carrier) is not on this branch: the ?vista_previa=1 redirect is covered there")
		self.contacto_propio(INTRUSO, "Supplier", self.t1)
		r = self.pagina(f"/transportista/{SLUG}/landing?vista_previa=1", INTRUSO)
		self.assertEqual((r.status_code, r.headers.get("Location")), (302, f"/transportista/{SLUG}/landing"))

	def test_contacto_propio_no_da_acceso_como_cliente(self):
		self.contacto_propio(INTRUSO, "Customer", self.cliente)
		self.assertIsNone(portal.get_party("Customer", INTRUSO))
		frappe.set_user(INTRUSO)
		try:
			self.assertRaises(frappe.PermissionError, portal.require_party, "Customer")
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []

	def test_portal_user_sigue_dando_acceso(self):
		sup = frappe.get_doc("Supplier", self.t1)
		sup.append("portal_users", {"user": PORTAL})
		sup.save(ignore_permissions=True)
		self.assertEqual(portal.get_party("Supplier", PORTAL), self.t1)
		self.assertIsNone(portal.get_party("Customer", PORTAL))
		frappe.set_user(PORTAL)
		try:
			self.assertEqual(supplier_del_usuario(SLUG), self.t1)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.pagina(f"/transportista/{SLUG}/operacion", PORTAL).status_code, 200)
		cli = frappe.get_doc("Customer", self.cliente)
		cli.append("portal_users", {"user": PORTAL})
		cli.save(ignore_permissions=True)
		self.assertEqual(portal.get_party("Customer", PORTAL), self.cliente)
		# a Contact link on top of the Portal User row changes nothing
		self.contacto_propio(PORTAL, "Supplier", self.t2)
		self.assertEqual(portal.get_party("Supplier", PORTAL), self.t1)

	def test_guest_sin_parte(self):
		self.assertIsNone(portal.get_party("Supplier", "Guest"))
		self.assertIsNone(portal.get_party("Customer", "Guest"))
