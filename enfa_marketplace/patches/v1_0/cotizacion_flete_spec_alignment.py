import frappe

# old column -> new column (same meaning); spec "Carga Precisa → ERPNext Tech Spec" 3.1
RENAMES = {
	"costo_por_km": "costo_km_variable",
	"costo_fijo_dia": "costo_dia_fijo",
	"casetas_base": "casetas_ida_api",
	"casetas": "casetas_ida",
	"margen": "margen_objetivo",
	"precio": "precio_sugerido",
	"utilidad": "utilidad_estimada",
	"valida_hasta": "vigencia_hasta",
	"status": "estado",
	"dias": "dias_ida",
}


def execute():
	"""Copy data from the pre-spec Cotizacion Flete columns into the renamed fields (old columns are kept)."""
	for old, new in RENAMES.items():
		if frappe.db.has_column("Cotizacion Flete", old) and frappe.db.has_column("Cotizacion Flete", new):
			frappe.db.sql(f"update `tabCotizacion Flete` set `{new}` = `{old}` where `{old}` is not null")
	# dias used to cover the whole trip; the spec splits it, return defaults to the outbound days
	if frappe.db.has_column("Cotizacion Flete", "dias"):
		frappe.db.sql(
			"update `tabCotizacion Flete` set dias_regreso = dias_ida where ifnull(dias_regreso, 0) = 0"
		)
