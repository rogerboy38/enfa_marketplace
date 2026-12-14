import frappe
from frappe.utils import flt

from enfa_marketplace import comisiones
from enfa_marketplace.ordenes import crear_ordenes


def execute():
	"""Spec v5 (13.2): marketplace trips accepted under 4259724 (resale model) move to the commission model.

	For each assigned, undelivered Marketplace Viaje: delete the DRAFT Purchase Order to the carrier and the DRAFT
	freight Sales Order, then create the tracking SO and the draft commission invoice. Submitted documents are left
	untouched and logged for the accountant. One failing trip does not stop the others.
	"""
	# patches run before fixtures sync on migrate: the v5 custom fields must exist first
	from frappe.utils.fixtures import sync_fixtures

	sync_fixtures("enfa_marketplace")
	viajes = frappe.get_all(
		"Viaje",
		filters={"tier": comisiones.TIER_MARKETPLACE, "status": ["in", ["Asignado", "En Transito"]],
		         "cotizacion_aceptada": ["is", "set"], "factura_comision": ["is", "not set"]},
		pluck="name",
	)
	for name in viajes:
		try:
			migrar(name)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"v5_desmontar_reventa {name}", message=frappe.get_traceback())


def migrar(name):
	viaje = frappe.get_doc("Viaje", name)
	cot = frappe.get_doc("Cotizacion Transportista", viaje.cotizacion_aceptada)
	enviados = []
	for doctype in ("Purchase Order", "Sales Order"):
		for doc in frappe.get_all(doctype, filters={"custom_viaje": name}, fields=["name", "docstatus"]):
			if doc.docstatus == 0:
				frappe.delete_doc(doctype, doc.name, ignore_permissions=True, force=True)
			else:
				enviados.append(f"{doctype} {doc.name}")
	if enviados:
		frappe.log_error(
			title=f"v5_desmontar_reventa {name}: documentos validados",
			message="Revisión del contador (no se tocaron): " + ", ".join(enviados),
		)
		return
	porcentaje = comisiones.porcentaje_comision_vigente()
	frappe.db.set_value("Cotizacion Transportista", cot.name, "precio_cliente", flt(cot.tarifa), update_modified=False)
	viaje.db_set(
		{
			"precio_cliente": flt(cot.tarifa),
			"comision_porcentaje": porcentaje,
			"comision_monto": comisiones.monto_comision(cot.tarifa, porcentaje),
			"sales_order": None,
			"purchase_order": None,
		},
		update_modified=False,
	)
	crear_ordenes(viaje, cot)
