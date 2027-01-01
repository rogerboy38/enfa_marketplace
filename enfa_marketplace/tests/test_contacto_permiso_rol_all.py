# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Contact: the role All loses create and write (instructions-26122425, security ticket #7, Option A).

Before the patch any signed-in user creates a Contact linked to any Customer or Supplier (stock Frappe: role All with
create / write / read if_owner, and create ignores if_owner), which forges the WhatsApp identity resolved through
Contact Phone. After it a non-staff user neither creates a Contact nor edits its own, still reads its own, the bot
lookup keeps working for staff-created and bot-created (ignore_permissions) Contacts, Frappe's and ERPNext's own
Contact writers keep working, existing Contacts do not change and a second run is a no-op. Runs on a site with
allow_tests (enfa-fresh); every test rolls back to the BaseV5 savepoint and clears the Contact meta cache. The audit
call is mocked because Error Log rows survive the rollback. Self-contained since instructions-26122521: setUp removes
the Contact Custom DocPerm rows inside the test transaction, so every test starts from the stock rules the patch was
written for and verifies it on any site, migrated or not."""

import contextlib
import inspect
import io
import json
from unittest.mock import patch

import frappe

from enfa_marketplace.api import whatsapp
from enfa_marketplace.patches.v1_4 import contacto_permiso_rol_all as parche
from enfa_marketplace.tests.test_plataforma_v5 import BaseV5

COMUN = "zz-contacto-comun@example.com"  # portal carrier user: role Supplier, Website User
OTRO = "zz-contacto-otro@example.com"  # portal customer user: role Customer
STAFF = "zz-contacto-staff@example.com"  # System Manager
BOT = "zz-contacto-bot@example.com"  # the WhatsApp API user: the bot role only, Website User
TEL_STAFF = "+52 1 55 1234 0001"
TEL_BOT = "+52 1 55 1234 0002"
TEL_LEAD = "+52 1 55 1234 0003"
TEL_PERFIL = "+52 1 55 1234 0004"
DERECHOS = (
	"read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "print", "email",
	"share", "select", "if_owner",
)


class TestContactoPermisoRolAll(BaseV5):
	def setUp(self):
		super().setUp()
		for email, roles in ((COMUN, ["Supplier"]), (OTRO, ["Customer"]), (STAFF, ["System Manager"]), (BOT, [whatsapp.ROL_BOT])):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": "ZZ Contacto", "send_welcome_email": 0,
					 "roles": [{"role": r} for r in roles]}
				).insert(ignore_permissions=True)
		# instructions-26122521: every test starts from the stock state the patch was written for, whatever the site has.
		# On a site where the patch already ran (TEST, enfa-fresh after a migrate, a fresh install through install.py) the
		# Contact Custom DocPerm rows are deleted inside the test transaction (by primary key), so the permission system
		# reads the standard DocPerm rows again (role All with create / write / read if_owner); the BaseV5 rollback
		# restores the rows and tearDown clears the Contact meta cache. What each test asserts about the patch is unchanged.
		self.custom_sitio = self.reglas("Custom DocPerm")
		if self.custom_sitio:
			for nombre in frappe.get_all("Custom DocPerm", filters={"parent": "Contact"}, pluck="name"):
				frappe.db.delete("Custom DocPerm", {"name": nombre})
			frappe.clear_cache(doctype="Contact")
		frappe.local.role_permissions = {}  # per-user rule cache of this process, filled by earlier tests
		self.custom_antes = self.reglas("Custom DocPerm")
		self.estandar = self.reglas("DocPerm")

	def tearDown(self):
		super().tearDown()
		frappe.clear_cache(doctype="Contact")  # the rolled-back Custom DocPerm rows must not survive in the meta cache

	# --- helpers -------------------------------------------------------------------------------------------------

	def reglas(self, doctype):
		"""{(role, permlevel): {right: value}} of the Contact rules in DocPerm or Custom DocPerm."""
		return {
			(r.role, r.permlevel): {d: int(r.get(d) or 0) for d in DERECHOS}
			for r in frappe.get_all(doctype, filters={"parent": "Contact"}, fields=["role", "permlevel", *DERECHOS])
		}

	def ejecutar(self):
		"""Run the patch with the audit call captured (no Error Log row) and its output collected."""
		salida = io.StringIO()
		with patch.object(parche.frappe, "log_error") as log_error, contextlib.redirect_stdout(salida):
			parche.execute()
		return log_error.call_args_list, salida.getvalue()

	def contacto(self, nombre, parte=None, telefono=None, **campos):
		doc = frappe.get_doc({"doctype": "Contact", "first_name": nombre, **campos})
		if telefono:
			doc.append("phone_nos", {"phone": telefono, "is_primary_mobile_no": 1})
		if parte:
			doc.append("links", {"link_doctype": parte[0], "link_name": parte[1]})
		return doc

	def como(self, usuario, accion):
		"""accion() as usuario: its result, or the class of the exception it raised."""
		frappe.set_user(usuario)
		try:
			return accion()
		except Exception as e:  # noqa: BLE001 - the class is the assertion
			return type(e)
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []

	def puede(self, usuario, ptype, doc=None):
		frappe.set_user(usuario)
		try:
			return bool(frappe.has_permission("Contact", ptype, doc=doc, user=usuario))
		finally:
			frappe.set_user("Administrator")
			frappe.local.message_log = []

	def contacto_de(self, usuario, nombre, parte):
		"""A Contact owned by usuario, created as stock Frappe allows before the patch (else created for it)."""
		creado = self.como(usuario, lambda: self.contacto(nombre, parte, user=usuario).insert().name)
		if creado is frappe.PermissionError:
			doc = self.contacto(nombre, parte, user=usuario).insert(ignore_permissions=True)
			doc.db_set("owner", usuario, update_modified=False)
			creado = doc.name
		self.assertEqual(frappe.db.get_value("Contact", creado, "owner"), usuario)
		return creado

	# --- tests ---------------------------------------------------------------------------------------------------

	def test_antes_del_parche_un_usuario_comun_crea_contacts_de_cualquier_parte(self):
		if not self.puede(COMUN, "create"):
			self.skipTest("the site already restricts Contact for the role All")
		# the hole: a portal carrier user creates a Contact with a phone, linked to ANOTHER carrier...
		nombre = self.como(COMUN, lambda: self.contacto("ZZ Impostor", ("Supplier", self.t2), TEL_BOT).insert().name)
		self.assertTrue(isinstance(nombre, str) and frappe.db.exists("Contact", nombre), nombre)
		self.assertEqual(frappe.db.get_value("Contact", nombre, "owner"), COMUN)
		self.assertEqual(whatsapp._parte_por_contacto("Supplier", TEL_BOT), self.t2)  # ...and the bot believes it

	def test_parche_retira_crear_y_editar_y_conserva_el_resto(self):
		llamadas, texto = self.ejecutar()
		despues = self.reglas("Custom DocPerm")
		self.assertIn(("All", 0), despues)  # Custom DocPerm rows exist now (copied when the site had none)
		fila = despues[("All", 0)]
		self.assertEqual((fila["create"], fila["write"], fila["read"], fila["if_owner"]), (0, 0, 1, 1))
		# the rest of the All rule and every other rule are what the site had (its Custom DocPerm or the standard rows)
		antes = self.custom_antes or self.estandar
		self.assertEqual(fila, dict(antes[("All", 0)], create=0, write=0))
		self.assertEqual({k: v for k, v in despues.items() if k != ("All", 0)}, {k: v for k, v in antes.items() if k != ("All", 0)})
		# the meta the permission system reads
		meta_all = [p for p in frappe.get_meta("Contact").permissions if p.role == "All" and p.permlevel == 0]
		self.assertEqual([(p.create, p.write, p.read, p.if_owner) for p in meta_all], [(0, 0, 1, 1)])
		self.assertEqual([c.kwargs["title"] for c in llamadas], [parche.TITULO_AUDITORIA])
		self.assertIn("lectura if_owner conservada", texto)

	def test_usuario_comun_no_crea_contacts(self):
		self.ejecutar()
		total = frappe.db.count("Contact")
		for usuario in (COMUN, OTRO, BOT):
			self.assertFalse(self.puede(usuario, "create"), usuario)
			resultado = self.como(usuario, lambda: self.contacto("ZZ Impostor", ("Supplier", self.t2), TEL_BOT).insert().name)
			self.assertIs(resultado, frappe.PermissionError, usuario)
		self.assertEqual(frappe.db.count("Contact"), total)
		self.assertIsNone(whatsapp._parte_por_contacto("Supplier", TEL_BOT))
		# staff still creates
		nombre = self.como(STAFF, lambda: self.contacto("ZZ Staff", ("Supplier", self.t1), TEL_STAFF).insert().name)
		self.assertTrue(isinstance(nombre, str) and frappe.db.exists("Contact", nombre), nombre)

	def test_usuario_comun_lee_su_contact_pero_no_lo_edita_ni_lee_otros(self):
		propio = self.contacto_de(COMUN, "ZZ Propio", ("Supplier", self.t1))
		ajeno = self.contacto_de(OTRO, "ZZ Ajeno", ("Customer", self.cliente))
		self.ejecutar()
		self.assertTrue(self.puede(COMUN, "read", frappe.get_doc("Contact", propio)))
		self.assertFalse(self.puede(COMUN, "write", frappe.get_doc("Contact", propio)))
		self.assertFalse(self.puede(COMUN, "read", frappe.get_doc("Contact", ajeno)))
		self.assertTrue(self.puede(OTRO, "read", frappe.get_doc("Contact", ajeno)))

		def editar():
			d = frappe.get_doc("Contact", propio)
			d.first_name = "ZZ Cambiado"
			d.save()
			return d.name

		self.assertIs(self.como(COMUN, editar), frappe.PermissionError)
		self.assertEqual(frappe.db.get_value("Contact", propio, "first_name"), "ZZ Propio")
		# the owner of the Contact can neither move it to another party
		def enlazar():
			d = frappe.get_doc("Contact", propio)
			d.append("links", {"link_doctype": "Supplier", "link_name": self.t2})
			d.save()

		self.assertIs(self.como(COMUN, enlazar), frappe.PermissionError)
		self.assertFalse(frappe.db.exists("Dynamic Link", {"parent": propio, "link_doctype": "Supplier", "link_name": self.t2}))
		# staff edits it
		def editar_staff():
			d = frappe.get_doc("Contact", propio)
			d.first_name = "ZZ Revisado"
			d.save()
			return d.name

		self.assertEqual(self.como(STAFF, editar_staff), propio)
		self.assertEqual(frappe.db.get_value("Contact", propio, "first_name"), "ZZ Revisado")

	def test_la_busqueda_del_bot_sigue_funcionando(self):
		self.ejecutar()
		# a staff-created Contact
		self.como(STAFF, lambda: self.contacto("ZZ Staff", ("Supplier", self.t1), TEL_STAFF).insert().name)
		self.assertEqual(whatsapp._parte_por_contacto("Supplier", TEL_STAFF), self.t1)
		# a bot-created Contact: the app writes Contacts with ignore_permissions (the bot role has no Contact rights)
		self.assertIs(self.como(BOT, lambda: self.contacto("ZZ Bot", ("Supplier", self.t2), TEL_BOT).insert().name), frappe.PermissionError)
		nombre = self.como(BOT, lambda: self.contacto("ZZ Bot", ("Supplier", self.t2), TEL_BOT).insert(ignore_permissions=True).name)
		self.assertTrue(isinstance(nombre, str) and frappe.db.exists("Contact", nombre), nombre)
		self.assertEqual(whatsapp._parte_por_contacto("Supplier", TEL_BOT), self.t2)

		# the real bot path: a Lead inserted as the bot does and _contacto_del_lead writing the Contact
		def lead_y_contacto():
			lead = frappe.get_doc(
				{"doctype": "Lead", "first_name": "ZZ Lead Bot", "mobile_no": TEL_LEAD, "phone": TEL_LEAD, "status": "Open"}
			)
			lead.insert(ignore_permissions=True)
			contacto, _cambio = whatsapp._contacto_del_lead(lead, TEL_LEAD)
			return contacto

		contacto = self.como(BOT, lead_y_contacto)
		self.assertTrue(isinstance(contacto, str) and frappe.db.exists("Contact", contacto), contacto)
		self.assertTrue(frappe.db.exists("Dynamic Link", {"parent": contacto, "parenttype": "Contact", "link_doctype": "Lead"}))
		self.assertTrue(frappe.db.exists("Contact Phone", {"parent": contacto, "phone": TEL_LEAD}))

	def test_flujos_de_frappe_y_erpnext_siguen_escribiendo_contacts(self):
		"""No portal flow depends on the role All: Frappe syncs a user's Contact when the user saves its profile and
		ERPNext links a Lead's Contact, both with ignore_permissions (the bot path is covered above)."""
		self.ejecutar()

		def perfil():
			u = frappe.get_doc("User", COMUN)
			u.phone = TEL_PERFIL
			u.save()
			return frappe.db.get_value("Contact", {"user": COMUN}, "name")

		contacto = self.como(COMUN, perfil)
		self.assertTrue(isinstance(contacto, str), contacto)
		self.assertEqual(frappe.db.get_value("User", COMUN, "phone"), TEL_PERFIL)
		self.assertTrue(frappe.db.exists("Contact Phone", {"parent": contacto, "phone": TEL_PERFIL}))

		def lead_portal():
			lead = frappe.get_doc({"doctype": "Lead", "first_name": "ZZ Lead Portal", "mobile_no": TEL_LEAD, "status": "Open"})
			lead.insert(ignore_permissions=True)
			return lead.name

		lead = self.como(COMUN, lead_portal)
		self.assertTrue(isinstance(lead, str) and frappe.db.exists("Lead", lead), lead)
		if frappe.db.get_single_value("CRM Settings", "auto_creation_of_contact"):
			self.assertTrue(frappe.db.exists("Dynamic Link", {"parenttype": "Contact", "link_doctype": "Lead", "link_name": lead}))

	def test_contacts_existentes_no_cambian_y_la_auditoria_cuenta(self):
		self.contacto_de(COMUN, "ZZ Comun Cliente", ("Customer", self.cliente))
		self.contacto_de(COMUN, "ZZ Comun Carrier", ("Supplier", self.t2))

		def foto():
			return frappe.db.sql(
				"""select c.name, c.owner, c.modified, c.first_name, dl.link_doctype, dl.link_name
				from `tabContact` c left join `tabDynamic Link` dl on dl.parent = c.name and dl.parenttype = 'Contact'
				order by c.name, dl.idx"""
			)

		antes = foto()
		conteos_antes = parche._conteos(parche.auditoria())
		self.assertGreaterEqual(conteos_antes["con_parte_por_usuarios_comunes"], 1)
		llamadas, texto = self.ejecutar()
		self.assertEqual(foto(), antes)  # no Contact row changes
		self.assertEqual(parche._conteos(parche.auditoria()), conteos_antes)
		datos = json.loads(llamadas[0].kwargs["message"])
		self.assertEqual(datos["antes"], datos["despues"])
		self.assertEqual(datos["antes"], conteos_antes)
		marcados = [d for d in datos["detalle"] if d["link_name"] in (self.cliente, self.t2)]
		self.assertEqual(len(marcados), 2)
		self.assertTrue(all(d["owner"] == "zz-…@example.com" and not d["owner_es_portal_user_de_la_parte"] for d in marcados))
		self.assertNotIn(COMUN, json.dumps(datos))  # owners redacted even in the Error Log row
		self.assertNotIn("@", texto)  # counts only in the migrate output
		self.assertIn("contact(s) de usuarios comunes con enlace a Customer/Supplier", texto)
		# a Portal User of the party is told apart from an intruder
		sup = frappe.get_doc("Supplier", self.t2)
		sup.append("portal_users", {"user": COMUN})
		sup.save(ignore_permissions=True)
		detalle = parche.auditoria()["detalle"]
		self.assertEqual(
			{d["link_name"]: d["owner_es_portal_user_de_la_parte"] for d in detalle if d["link_name"] in (self.cliente, self.t2)},
			{self.cliente: False, self.t2: True},
		)

	def test_idempotente_y_salida_sin_correos(self):
		llamadas, texto = self.ejecutar()
		self.assertEqual(len(llamadas), 1)
		reglas = self.reglas("Custom DocPerm")
		llamadas2, texto2 = self.ejecutar()
		self.assertEqual(llamadas2, [])  # no second audit row
		self.assertIn("sin cambios", texto2)
		self.assertEqual(self.reglas("Custom DocPerm"), reglas)
		self.assertNotIn("@", texto + texto2)
		self.assertEqual(parche._redactar("ana.perez@example.com"), "ana…@example.com")

	def test_instalacion_nueva_corre_el_parche_tras_el_permlevel(self):
		"""install.after_install must call this patch right after the v1_4 permlevel patch (patches are marked as
		executed on a fresh install, never run); under the install flag the meta ignores Custom DocPerm rows, so the
		patch verifies from the DB and must not fail."""
		from enfa_marketplace import install

		fuente = inspect.getsource(install.after_install)
		self.assertLess(fuente.index("usuario_transportista_permlevel.execute()"), fuente.index("contacto_permiso_rol_all.execute()"))
		flag = frappe.flags.in_install
		frappe.flags.in_install = "enfa_marketplace"
		try:
			llamadas, _texto = self.ejecutar()
		finally:
			frappe.flags.in_install = flag
		self.assertEqual(len(llamadas), 1)
		fila = self.reglas("Custom DocPerm")[("All", 0)]
		self.assertEqual((fila["create"], fila["write"], fila["read"], fila["if_owner"]), (0, 0, 1, 1))
		frappe.clear_cache(doctype="Contact")  # a meta built under the flag must not be reused
		self.assertFalse(self.puede(COMUN, "create"))
