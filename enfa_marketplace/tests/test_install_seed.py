# Copyright (c) 2026, AMB WELLNESS and contributors
# For license information, please see license.txt

"""Landing P3, F1 (instructions-26122503): a fresh install never runs patches (install_app marks them completed), so
install.after_install runs patches.v1_3.pagina_transportista_inicial itself: UTM Source "Landing ENFA", the Landing
Plataforma defaults (menu 5, pasos 3, ENFA colours) and the public page of every published carrier. Without them the
landing form stored Leads with an empty utm_source and the landing menu was empty on a fresh site.

The test runs the seed on a site that already carries it: a second run changes nothing, and the carrier step returns
before querying Supplier when its public fields are not synced yet (after_install runs before sync_fixtures). The
fresh-install run itself is exercised on a disposable site (see the PR). Rolls back to the BaseV5 savepoint; the
patch's own commits are stubbed. Runs on a site with allow_tests (enfa-fresh), never on enfa-test."""

import inspect
from unittest.mock import patch

import frappe

from enfa_marketplace import install
from enfa_marketplace.patches.v1_3 import pagina_transportista_inicial
from enfa_marketplace.tests.test_public_api import BasePublico


class TestSemillaP1(BasePublico):
	def test_after_install_ejecuta_la_semilla_p1_idempotente(self):
		self.assertIn("pagina_transportista_inicial.execute()", inspect.getsource(install.after_install))
		self.assertTrue(frappe.db.exists("UTM Source", "Landing ENFA"))
		plataforma = frappe.get_single("Landing Plataforma")
		self.assertEqual((len(plataforma.menu), len(plataforma.pasos)), (5, 3))

		def estado():
			return (
				frappe.db.count("UTM Source"),
				frappe.db.count("Pagina Transportista"),
				frappe.db.count("Custom Field", {"dt": "Supplier"}),
				frappe.db.get_single_value("Landing Plataforma", "modified"),
				frappe.db.sql("select count(*) from `tabSupplier` where ifnull(custom_verificacion_estado, '') = ''")[0][0],
			)

		# the fixture's published carrier (BasePublico: custom_public_enabled on t1) has no page yet: the first run
		# seeds it, like a migrate would; the second run is a no-op
		self.assertFalse(frappe.db.exists("Pagina Transportista", self.t1))
		with patch.object(frappe.db, "commit") as commit:  # the patch commits each step; not inside a test transaction
			pagina_transportista_inicial.execute()
			self.assertTrue(frappe.db.exists("Pagina Transportista", self.t1))
			antes = estado()
			pagina_transportista_inicial.execute()
		self.assertTrue(commit.called)
		self.assertEqual(estado(), antes)
		plataforma = frappe.get_single("Landing Plataforma")
		self.assertEqual(
			(len(plataforma.menu), len(plataforma.pasos), plataforma.color_primario),
			(5, 3, pagina_transportista_inicial.ENFA["primario"]),
		)
		self.assertEqual(frappe.db.get_value("Pagina Transportista", self.t1, ["estado", "version_publicada"]), ("Publicada", 1))

		# fresh install: the Supplier public fields are not synced yet, so the carrier step must not query them
		has_column = frappe.db.has_column

		def sin_campos_publicos(doctype, column, *args, **kwargs):
			if (doctype, column) == ("Supplier", "custom_public_enabled"):
				return False
			return has_column(doctype, column, *args, **kwargs)

		with patch.object(frappe.db, "has_column", side_effect=sin_campos_publicos), patch.object(
			frappe.db, "commit"
		), patch("frappe.get_all", wraps=frappe.get_all) as get_all:
			pagina_transportista_inicial.execute()
		consultas_supplier = [
			c for c in get_all.call_args_list if c.args[:1] == ("Supplier",) or c.kwargs.get("doctype") == "Supplier"
		]
		self.assertEqual(consultas_supplier, [])
		self.assertEqual(estado(), antes)

		# the seed content itself (owner Q2 copy, instructions-26122506; icons, instructions-26122509): on a single
		# that has no menu yet the step writes the three demo steps with their own icons, not the Select's first
		# option ("documento") for all of them, which is what Frappe fills when a row carries no icono
		plataforma = frappe.get_single("Landing Plataforma")
		plataforma.set("menu", [])
		plataforma.set("pasos", [])
		plataforma.save(ignore_permissions=True)
		with patch.object(frappe.db, "commit"):
			pagina_transportista_inicial._landing_plataforma()
		plataforma = frappe.get_single("Landing Plataforma")
		self.assertEqual(
			[(p.titulo, p.texto, p.icono) for p in plataforma.pasos],
			[tuple(paso) for paso in pagina_transportista_inicial.PASOS],
		)
		self.assertEqual([p.icono for p in plataforma.pasos], ["documento", "camion", "reloj"])
		self.assertEqual(len(plataforma.menu), 5)
