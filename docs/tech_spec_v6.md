# Kordinia / ENFA Marketplace → enfa_marketplace: Technical Spec v6.0 (Business Model per Company)

| | |
|---|---|
| Audience | VM3 agent (claude-sandbox), Bunny, cowork-1, QA Manager, accountant, enfa-kapso maintainers |
| Status | **APPROVED by the owner on 2026-12-14** (answers in 0.7). Sections 2.1–2.3, 4.1–4.3, 5 and 7 carry over the v3.1 contract approved on 2026-12-13. Everything marked **[v6]** is new. Code is on branch `feat/v5-marketplace` (see 6.4 and 0.7); it is not merged. |
| Date | 2026-12-14 |
| Baseline | `main` = `27d29a8`. Branch `feat/v5-marketplace`: Bunny's v5 commits `010334f`, `3f29903`, plus the v6 commit described in 6.4. WhatsApp project: `rogerboy38/enfa-kapso` @ `ee4f038` (Section 12). |
| Replaces | Spec v5.0 draft (2026-12-13). v5 fixed the model by Company identity (the platform company is Free, any other company is a Tenant). **v6 makes the business model a setting on each Company:** Marketplace or Reseller. |
| Gate | **No merge until Bunny's final review and the accountant's sign-off of Section 13.** Next: Test (Hostinger), then Production (AWS). |

## 0. What changed in v6.0

### 0.1 Business model per Company

| `Company.custom_modelo_negocio` | Who is the merchant of the freight | Documents when a bid is accepted | Who invoices whom |
|---|---|---|---|
| **Marketplace** (default) | the transporter | submitted **tracking** Sales Order (third-party, never invoiced) + draft **commission** Sales Invoice to the transporter | the transporter invoices the customer (its own CFDI, outside the platform); the platform invoices the transporter for the fee |
| **Reseller** | the Company | draft **Purchase Order** to the transporter (rate = `tarifa`) + draft **Sales Order** to the customer (rate = `precio_cliente`, the Company's price) | the transporter invoices the Company (Purchase Invoice); the Company invoices the customer (Sales Invoice); no platform commission on the trip |

`Viaje.tier` now holds the model of the trip's Company: `Marketplace` or `Reseller`. The v5 value `Tenant` is retired.

### 0.2 Names: do not call these "Model A / Model B"

The owner's note calls Marketplace "Model A" and Reseller "Model B". Since v4.1 those labels already mean the **transporter's operating model** (`custom_modelo_operacion`): A = Transportista Propio, B = Agente de Carga. The two settings are independent; a Reseller can buy from an Agente de Carga, and a Marketplace trip can be won by a Transportista Propio. In code, data and documents:

| Concept | Field | Values | Never call it |
|---|---|---|---|
| Business model of a Company | `Company.custom_modelo_negocio`, `Viaje.tier` | Marketplace · Reseller | Model A / Model B |
| Transporter operating model on a trip | `Supplier.custom_modelo_operacion`, `Cotizacion Transportista.modelo_operacion`, `Viaje.modelo_transportista` | Transportista Propio (Model A) · Agente de Carga (Model B) | Marketplace / Reseller |

### 0.3 Legal notes on the owner's rationale (for the accountant)

- **SICT permit.** The Marketplace model needs no SICT permit **for the platform**, because it does not move goods. The transporter that moves the goods needs its own permit and Carta Porte in **both** models. A Reseller that resells a third party's truck does not move goods either. Under the SAT guidance an intermediary that subcontracts the whole move invoices without Carta Porte, and the transporter it hires issues the Carta Porte ([SAT Carta Porte FAQ](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/Preguntas_frecuentes_CartaPorte.pdf)). A Reseller needs a permit only for trips run with its own vehicles.
- **Liability.** In Reseller mode the Company is the seller of record for the freight: it carries the customer claim, the CFDI to the customer and the withholding on both invoices. This is the trade-off for the margin.
- **Platform duties.** The monthly 18-J information return (10.1) covers trips where the platform **intermediates**, i.e. Marketplace trips. On Reseller trips the Company is a party to the sale, so it does not report them as intermediation.

### 0.4 Changes requested on 2026-12-14 (built on `feat/v5-marketplace`, pending review)

| # | Request | Status in the v6 commit |
|---|---|---|
| 1 | `Company.custom_modelo_negocio` (Select Marketplace/Reseller, default Marketplace) in `fixtures/custom_field.json` | built |
| 2 | `CotizacionTransportista.aceptar()` branches on the Company's model: Marketplace → tracking SO + commission invoice; Reseller → real PO + real SO | built |
| 3 | `Viaje.tier` = Company's model (`Marketplace` / `Reseller`) | built; fixed once a bid is accepted (2.5) |
| 4 | Portal never shows the carrier's `tarifa` to the customer; it shows `precio_cliente` (Marketplace = the bid, Reseller = the Company's price) | built in `3f29903`; v6 adds the Reseller price and a test that covers both models |
| 5 | ENFA Tax Matrix resolved by the Company's model: Marketplace → commission invoice rules; Reseller → Sales Invoice and Purchase Invoice rules | built: new DocType ENFA Tax Matrix and resolver (9) |

### 0.7 Owner's answers to Section 15 (2026-12-14) and the final build **[v6, BUILT]**

| # | Question | Answer | Built |
|---|---|---|---|
| 1 | Tenancy | One site per Reseller Company in Production; a shared site is acceptable for Test | no code change (9.5) |
| 2 | Existing non-platform Companies | Move to Reseller after the patch | patch `v1_2.empresas_existentes_reseller` (14.1): every Company except `company_plataforma` → Reseller; their trips without an accepted bid follow; it prints a migration report and adds an Info comment on each Company changed |
| 3 | Marketplace tracking SO | Keep it, in the trip's Company | unchanged |
| 4 | Reseller payment | Monthly subscription (`modalidad_cobro_tenant = Suscripcion`, already the default) | the billing job is **pending** |
| 5 | Reseller documents on acceptance | Draft on acceptance; staff submits. The PO re-creation button is staff-only and Reseller-only | already so (`ordenes.crear_orden_compra`) |
| 6 | Rename `Flete Tenant` → `Flete Reseller` | Yes, in a later patch | pending |
| 7 | Reseller with own trucks | Outside the bid flow for now | no code |
| 8 | enfa-kapso K1–K6 | Approved; add `Viaje.fecha_limite_cotizacion` | built (2.5, 12) |
| 9 | P1-4 / D6 | Viaje is the trip of record. Load profiles later; ENFA Settings fallback for now | P1-4 closed (6.1); D6 unchanged |

Final build: `Viaje.fecha_limite_cotizacion`; `Supplier.custom_whatsapp_opt_out`; the nine endpoints of 12.1 in `enfa_marketplace/api/whatsapp.py`; the fan-out sends `fecha_limite_cotizacion` as {{7}} of `enfa_nueva_carga`. `custom_whatsapp` on Customer and Supplier was already built (audit, `8f30284`).

Consequence for the audit items on hold (instructions-26121325, items 2 and 6): `Cerrado` stays "delivered and closed" (P1-3). The bid deadline is `fecha_limite_cotizacion`, not a status: no `aceptar()` from `Cerrado` and no daily job that closes open trips.

### 0.5 Changed from v5 (carried decisions)

| Item | v5 | v6 |
|---|---|---|
| Tier source | `company == company_plataforma` → Free; else Tenant | `Company.custom_modelo_negocio` |
| Purchase Order on acceptance | never; staff-only button (Bunny review `3f29903`) | **Reseller: created on acceptance** (owner instruction 2026-12-14). The staff button stays only to re-create a cancelled PO. |
| `precio_cliente` | always = `tarifa` | Marketplace = `tarifa`; Reseller = the Company's price (4.4) |
| Margin guard | removed | Reseller only, as a staff-only timeline comment (4.4) |
| Commission | Free tier only | Marketplace trips only; the commission invoice is always issued by `company_plataforma` |
| Tax Matrix | proposed, Tenant rows with `tipo_tenant` | built; keyed by `modelo_negocio` + `aplica_a` + party keys; `comision_enfa` only on commission rows (9) |
| WhatsApp | not covered | Section 12 |

Unchanged from v5: net orders (F3); server-side `precio_estimado`; transporter operating model and Carta Porte rules (11); Configuracion Plataforma; 18-J report; test rules (14).

### 0.6 Business decisions (2026-12-13, carried from v3.1)

| Item | Decision |
|---|---|
| P1-1, P1-2, P1-3 | **Built** on `feat/v5-marketplace`: `company` required (`010334f`), `precio_cotizado` / `costo_cotizado` (`3f29903`), `Cerrado` + `fecha_cierre`. |
| D1–D5 | Unchanged (Section 5). |
| Naming | Keep `estado` on Cotizacion Flete and `status` on Viaje. |

## 1. Rules and labels

Rule 1: **this document is the contract.** Any name not in Sections 2–3, 8–12 does not exist.

Rule 2: new fields use Spanish `snake_case` with no accents. ERPNext standard names stay as they are. Custom fields on standard DocTypes start with `custom_`.

Rule 3: stored Select values have no accents (`En Transito`). Labels may have accents.

Rule 4: a rename after data exists needs a patch that copies the old column.

Rule 5: tax rates live in Taxes and Charges Templates; matrix rows and commission rates are DATA. Code never hard-codes a percentage.

Rule 6 **[CHANGE v6]**: on a **Marketplace** trip, no document records freight revenue or freight cost for the trip's Company. Only the commission is platform revenue. On a **Reseller** trip the Company records both (PO/PI cost, SO/SI revenue).

Rule 7 **[v6]**: the customer never receives the carrier's `tarifa` or the platform commission, in any channel (web portal, WhatsApp, email).

| Label | Meaning |
|---|---|
| BUILT | On `main` `27d29a8`, or on `feat/v5-marketplace` (Bunny's commits or the v6 commit). |
| CHANGE | Built, and v6 changes its behaviour. |
| PROPOSED | Not built. |
| DATA | A value loaded on the site, not shipped as logic. |

---

## 2. DocTypes and fields

### 2.0 DocType list

| DocType | Role | Naming | Type | Label |
|---|---|---|---|---|
| Cotizacion Flete | Quote engine: `precio_estimado` and the Reseller's own quotes | `CPQ-.YYYY.-.#####` | Submittable | BUILT |
| Tipo de Unidad | Unit class + cost profile | `field:tipo_de_unidad` | Master | BUILT |
| Perfil Costos Negocio / Costo Negocio Linea | Monthly overhead per Company | `field:company` | Master / child | BUILT |
| ENFA Settings | API key, fallback rates, freight item, price-guard threshold | Single | Settings | BUILT |
| Configuracion Plataforma + Tramos Comision | Platform fee: company, tiers by active carriers, item, account, template | Single + child | Settings | BUILT (`010334f`) |
| Viaje | Trip of record | `VIA-.YYYY.-.#####` | Not submittable | CHANGE |
| Cotizacion Transportista | Transporter's bid | `COT-.YYYY.-.#####` | Not submittable | CHANGE |
| Carta Porte | Transporter's freight CFDI and Carta Porte evidence | `CP-.YYYY.-.#####` | Not submittable | PROPOSED changes (11) |
| **ENFA Tax Matrix** | Per Company: tax template of the commission invoice (Marketplace) or of the sales and purchase invoices (Reseller) | `ETM-.#####` | Master | **BUILT [v6]** |
| Script Report "Informativa Plataformas 18-J" | Monthly return on intermediated (Marketplace) trips | — | Report | BUILT (`010334f`) |

Code outside DocTypes: `comisiones.py` (model, tier, fee), `ordenes.py` (orders per model), `impuestos.py` (net orders, matrix resolver, invoice templates), `portal.py`, `estimacion.py`, `rates.py`. PROPOSED: `api/whatsapp.py` (12).

### 2.1 Cotizacion Flete

| Fieldname | Type | Req / RO | Default | Notes |
|---|---|---|---|---|
| `naming_series` | Select | R | `CPQ-.YYYY.-.#####` | |
| `cliente` | Link Customer | R | | |
| `fecha` | Date | R | Today | |
| `company` | Link Company | R | user default → Global Defaults | set in `before_validate` |
| `vigencia_hasta` | Date | | | daily job expires `Enviada` quotes past this date |
| `estado` | Select `Borrador/Enviada/Aceptada/Rechazada/Expirada` | R | Borrador | draft must be `Borrador`; submit → `Enviada`; `Aceptada` after submit creates a Viaje; locked once the Viaje exists |
| `viaje` | Link Viaje | RO | | |
| `origen`, `destino` | Data | R | | |
| `fecha_viaje` | Date | | | |
| `tipo_de_unidad` | Link Tipo de Unidad | R | | filter `activo = 1` |
| `carga` | Small Text | | | |
| `fuente_ruta` | Select `Manual/Google Maps` | R | Manual | |
| `distancia_km` | Float | R | | one way |
| `duracion_horas` | Float | | | one way; if empty, `distancia_km / velocidad_promedio_kmh` |
| `casetas_ida_api` | Currency | | | toll price from Google (car price) |
| `factor_casetas` | Float | | from unit | multiplies the API price only |
| `casetas_ida` | Currency | | `casetas_ida_api × factor_casetas` | one-way tolls actually used; type the truck price here (SCT) |
| `horas_operacion_dia` | Float | | 10 | snapshot from unit |
| `dias_ida` | Float | | `duracion_horas / horas_operacion_dia` | typed value = override |
| `dias_regreso` | Float | | `= dias_ida` | typed value = override |
| `dias_maniobra` | Float | | `horas_carga_descarga / horas_operacion_dia` | typed value = override |
| `tarifas_manuales` | Check | | 0 | 1 = type Cv/Cf yourself |
| `costo_km_variable` | Currency | RO unless manual | from unit profile | **Cv** |
| `costo_dia_fijo` | Currency | RO unless manual | from unit + overhead | **Cf** |
| `precio_diesel_usado` | Currency | RO | | snapshot |
| `overhead_dia_usado` | Currency | RO | | snapshot |
| `riesgo_regreso_vacio` | Percent 0–100 | | **60** | slider `riesgo_slider` (HTML) |
| `costo_ida` | Currency | RO | | km × Cv + casetas |
| `costo_fijo_ida` | Currency | RO | | |
| `costo_regreso_completo` | Currency | RO | | |
| `costo_regreso_esperado` | Currency | RO | | |
| `costo_total` | Currency | RO | | |
| `margen_objetivo` | Percent | | from unit `margen_default` | < 100 |
| `moneda` | Link Currency | R | MXN | |
| `precio_sugerido` | Currency | RO | | |
| `utilidad_estimada` | Currency | RO | | |
| `amended_from` | Link Cotizacion Flete | RO | | |

### 2.2 Tipo de Unidad

| Fieldname | Type | Default | Used in |
|---|---|---|---|
| `tipo_de_unidad` | Data (name) | | |
| `activo` | Check | 1 | quote filter |
| `descripcion` | Small Text | | |
| `capacidad_ton` | Float | | |
| `ejes` | Int | | |
| `factor_casetas` | Float | 1 | quote default |
| `margen_default` | Percent | 25 | quote default |
| `precio_diesel` | Currency (MXN/L) | | Cv |
| `rendimiento_km_l` | Float | | Cv; **empty = unit has no profile** (quote falls back to ENFA Settings). Required when `precio_diesel` is set. |
| `llantas_km`, `mantenimiento_km`, `operador_km`, `otros_variables_km` | Currency (MXN/km) | | Cv |
| `costo_km_variable` | Currency RO | | computed on save, same as `rates.costo_km_variable()` |
| `operador_dia` | Currency (MXN/día) | | Cf |
| `costo_fijo_unidad_dia` | Currency (MXN/día) | | Cf |
| `dias_operativos_mes` | Int | 24 | overhead per day |
| `horas_operacion_dia` | Float | 10 | días ida, maniobra |
| `horas_carga_descarga` | Float | | días maniobra |
| `velocidad_promedio_kmh` | Float | 60 | duration fallback |

### 2.3 Perfil Costos Negocio / Costo Negocio Linea

| DocType | Fieldname | Type | Notes |
|---|---|---|---|
| Perfil Costos Negocio | `company` | Link Company, R | also the name |
| | `unidades_activas` | Int, R | typed; not counted from Vehicle |
| | `overhead_mensual_total` | Currency RO | Σ `lineas.importe_mensual` |
| | `overhead_unidad_mes` | Currency RO | total / max(units, 1) |
| | `lineas` | Table Costo Negocio Linea | |
| Costo Negocio Linea | `concepto` | Data, R | |
| | `importe_mensual` | Currency, R | |
| | `cuenta` | Link Account | optional; can feed a GL-based overhead later |

### 2.4 ENFA Settings

| Fieldname | Type | Default | Notes | Label |
|---|---|---|---|---|
| `google_maps_api_key` | Password | | | BUILT |
| `costo_por_km_default`, `costo_fijo_dia_default` | Currency | 12 / 2,500 | quote fallbacks for a unit without a cost profile (patch `costos_baseline_cotizacion`, then `perfiles_costos_unidades`) | BUILT |
| `dias_regreso_minimo` | Float | 0.5 | the return leg of a quote counts at least this many days when `dias_regreso` is empty (`calcular_dias`; instructions-26122007) | BUILT |
| `ruta_cache_dias` | Int | 30 | days a route (distance, duration, car tolls) stays cached per normalised origen → destino in `estimacion.calcular_ruta`, shared by WhatsApp, widget and the desk button; 0 = no cache; OpenStreetMap entries live 1 day at most (instructions-26122008) | BUILT |
| `item_servicio_flete` | Link Item | | item on the tracking SO (Marketplace) and on the Reseller's SO and PO | BUILT |
| `umbral_aviso_precio` | Percent | 25 | Marketplace price note (4.4) | BUILT |
| ~~`impuestos_en_orden_de_venta`~~, ~~`plantilla_impuestos_factura`~~ | — | — | retired (net orders; matrix) | retired |
| ~~`tipo_operacion`~~ | — | — | **never add**: the business model is per Company and the operating model per bid | — |

### 2.5 Viaje **[CHANGE v6]**

BUILT: `naming_series`, `cliente` (R), `fecha` (R), `status` (`Borrador/Abierto/Asignado/En Transito/Entregado/Cerrado/Cancelado`), `fecha_cierre`, `fecha_entrega`, `company` (R), `consolidado`, `tipo_de_unidad`, `origen`, `destino`, `distancia_km`, `carga`, `precio_estimado`, `fuente_estimado`, `cotizacion_flete`, `cotizacion_aceptada`, `tarifa` / `moneda` / `transportista` / `vehiculo` (RO, fetched from the accepted bid), `precio_cliente` (RO), `precio_cotizado`, `costo_cotizado`, `modelo_transportista`, `comision_porcentaje`, `comision_monto`, `factura_comision`, `cfdi_transportista_uuid`, `sales_order`, `purchase_order`, `rating`, `comentario`, `enfa_legacy_id`.

| Fieldname | Change in v6 |
|---|---|
| `fecha_limite_cotizacion` | **[v6 final, BUILT]** Datetime, the bid deadline (K2). Set when the trip opens for bids (a new `Abierto` trip, or `Borrador` → `Abierto`) to now + `Configuracion Plataforma.horas_limite_cotizacion` (Int, default 24; 0 = no deadline). Staff may change it. After it passes: no new bids and no `tarifa` / `vehiculo` change on a sent bid (`Cotizacion Transportista.validate_fecha_limite`, portal and WhatsApp alike); the customer can still accept a bid already sent; the fan-out invites nobody. |
| `tier` | Select **`Marketplace/Reseller`**, RO. Set in `before_validate` from `Company.custom_modelo_negocio` while the trip has no accepted bid. `aceptar()` re-reads it under the row lock. After acceptance it **never changes**, even if the Company switches model; the trip finishes under the model it was accepted with. |
| `precio_cliente` | Marketplace = `tarifa`; Reseller = the Company's price (4.4) |
| `purchase_order` | Reseller only; created on acceptance. Always empty on Marketplace trips. |
| `comision_porcentaje`, `comision_monto`, `factura_comision` | Marketplace only; empty on Reseller trips |

### 2.6 Cotizacion Transportista **[CHANGE v6]**

BUILT: `viaje` (R), `status`, `transportista` (R), `vehiculo` (R, must belong to the transporter), `tarifa` (R; the transporter's net price), `moneda`, `precio_cliente` (RO), `comision_estimada` (RO), `observaciones`, `enfa_legacy_id`. Fields locked after acceptance: `viaje`, `transportista`, `vehiculo`, `tarifa`, `moneda`, `precio_cliente`.

`calcular_precio_cliente()` (on save while `Enviada`, and again under the lock in `aceptar()`):

| Trip tier | `precio_cliente` | `comision_estimada` |
|---|---|---|
| Marketplace | `tarifa` | `tarifa × porcentaje / 100` (8.4); shown only to the transporter |
| Reseller | `precio_reseller()` (4.4) | 0 |

PROPOSED (unchanged from v4.1/v5): `modelo_operacion`, `subcontratista_nombre`, `subcontratista_rfc` (11.2). The v6 commit still snapshots `Viaje.modelo_transportista` from `Supplier.custom_modelo_operacion`.

### 2.7 Custom fields on standard DocTypes

| DocType | Fieldname | Type | Notes | Label |
|---|---|---|---|---|
| Company | **`custom_modelo_negocio`** | Select `Marketplace/Reseller`, reqd, default Marketplace | **[v6]** the business model; decides `Viaje.tier`, the acceptance documents and which matrix rules apply | BUILT (v6) |
| Company | `custom_regimen_fiscal`, `custom_tipo_tenant` | Select | `custom_tipo_tenant` is now descriptive only; the matrix keys on `modelo_negocio` and `modelo_transportista` instead | BUILT |
| Customer, Supplier | `custom_regimen_fiscal` | Select (2.8) | matrix keys | BUILT |
| Supplier | `custom_modelo_operacion`, `custom_curp`, `custom_clabe`, `custom_cliente_comision` | | (11, 10.1, 8.3) | BUILT |
| Supplier, Customer | `custom_whatsapp`, Supplier `custom_whatsapp_opt_out` | Data (unique, E.164 with +), Check | **[v6]** WhatsApp identity and opt-out (12); the fan-out excludes opted-out carriers | BUILT |
| Sales Order | `custom_viaje`, `custom_orden_de_terceros`, `custom_estado_viaje` | | | BUILT |
| Sales Invoice | `custom_viaje`, `custom_tipo_factura` | | | BUILT |
| Purchase Order | `custom_viaje` | Link Viaje | | BUILT |
| Purchase Invoice | **`custom_viaje`** | Link Viaje, RO | **[v6]** copied from the PO by the standard mapper | BUILT (v6) |
| Sales Invoice, Purchase Invoice | **`custom_regla_fiscal`**, **`custom_revision_fiscal`** | Link ENFA Tax Matrix (RO), Check (RO) | **[v6]** the rule applied at creation; 1 = no rule, accountant to review | BUILT (v6) |
| Vehicle | `custom_transportista` | Link Supplier | owner | BUILT |

### 2.8 SAT regime catalog (Select options, stored as the code only)

Source: SAT catalog `c_RegimenFiscal` (CFDI 4.0). The stored value is the 3-digit code, and the field description shows this table.

| Code | Regime | Class |
|---|---|---|
| 601 | General de Ley Personas Morales | Moral |
| 603 | Personas Morales con Fines no Lucrativos | Moral |
| 605 | Sueldos y Salarios e Ingresos Asimilados a Salarios | Física |
| 606 | Arrendamiento | Física |
| 607 | Régimen de Enajenación o Adquisición de Bienes | Física |
| 608 | Demás ingresos | Física |
| 610 | Residentes en el Extranjero sin Establecimiento Permanente en México | Moral or Física |
| 611 | Ingresos por Dividendos (socios y accionistas) | Física |
| 612 | Personas Físicas con Actividades Empresariales y Profesionales | Física |
| 614 | Ingresos por intereses | Física |
| 615 | Régimen de los ingresos por obtención de premios | Física |
| 616 | Sin obligaciones fiscales | Física |
| 620 | Sociedades Cooperativas de Producción que optan por diferir sus ingresos | Moral |
| 621 | Incorporación Fiscal | Física |
| 622 | Actividades Agrícolas, Ganaderas, Silvícolas y Pesqueras | Moral or Física |
| 623 | Opcional para Grupos de Sociedades | Moral |
| 624 | Coordinados | Moral |
| 625 | Actividades Empresariales con ingresos a través de Plataformas Tecnológicas | Física |
| 626 | Régimen Simplificado de Confianza (RESICO) | Moral or Física (use `customer_type` / `supplier_type`) |

The accountant can extend the list, because the options live in the custom field, not in code.

### 2.9 ENFA Tax Matrix **[BUILT v6]**: per Company

The matrix answers one question: **which tax template goes on an invoice of this Company for this trip**. Rows are filtered by the Company's **current** `custom_modelo_negocio`, so a Company that switches model stops using its old rows without any data change.

| Fieldname | Type | Req | Default | Notes |
|---|---|---|---|---|
| `activo` | Check | | 1 | |
| `company` | Link Company | R | | the Company whose invoices the row taxes; every lookup filters on it |
| `regla` | Data | R | | short name |
| `modelo_negocio` | Select `Marketplace/Reseller` | R | | must match the Company's model for the row to be read |
| `aplica_a` | Select `Factura de Comision/Factura de Venta/Factura de Compra` | R | | Marketplace → `Factura de Comision` only; Reseller → `Factura de Venta` or `Factura de Compra` (validated) |
| `prioridad` | Int | | 10 | lower wins at equal specificity |
| `customer_regimen` | Select (2.8 + `*`) | R | `*` | forced to `*` unless `aplica_a = Factura de Venta` (only the Reseller's Sales Invoice is addressed to the end customer) |
| `customer_persona` | Select `Cualquiera/Fisica/Moral` | R | Cualquiera | same rule |
| `carrier_regimen` | Select (2.8 + `*`) | R | `*` | the transporter's regime |
| `carrier_persona` | Select `Cualquiera/Fisica/Moral` | R | Cualquiera | from `supplier_type` |
| `modelo_transportista` | Select `*/Transportista Propio/Agente de Carga` | R | `*` | the operating model on the trip (11) |
| `tax_template` | Link Sales Taxes and Charges Template | R for Comision / Venta | | must belong to `company` |
| `purchase_tax_template` | Link Purchase Taxes and Charges Template | R for Compra | | must belong to `company` |
| `comision_enfa` | Percent | | empty | empty or 0 = the current tier rate (8.4); only on `Factura de Comision` rows (cleared elsewhere); 0–100; **only System Manager may change it** |
| `clave_prod_serv` | Data | | | SAT code expected on that CFDI |
| `fundamento` | Small Text | | | legal basis |
| `aprobado_por`, `fecha_aprobacion` | Link User, Date | | | accountant sign-off |

Naming `ETM-.#####`. Permissions: System Manager (all), Accounts Manager (create/write, not `comision_enfa`), Accounts User (read). Validation also refuses a second active row with the same company, model, document type, keys and `prioridad`.

Changed from v5: `tipo_tenant` → `modelo_transportista`; `modelo_negocio` and the value `Factura de Comision` added; the fee permission is System Manager (the v5 "Kordinia Admin" role was never created).

### 2.10 Configuracion Plataforma **[BUILT `010334f`]**: Single

| Fieldname | Type | Default | Notes |
|---|---|---|---|
| `company_plataforma` | Link Company | | the ENFA/Kordinia company: it issues every commission invoice. **[CHANGE v6]** it no longer decides the tier; it is normally a Marketplace Company. |
| `grupo_transportistas` | Link Supplier Group | Carrier | active Suppliers of this group count for the fee tier |
| `momento_factura_comision` | Select `Al entregar/Al aceptar` | Al entregar | when the draft commission invoice is submitted |
| `cobro_por_plataforma` | Check, RO | 0 | out of scope (10.2) |
| `porcentaje_comision` | Percent | 1.8 | fallback when no tier matches |
| `transportistas_activos`, `porcentaje_comision_vigente` | Int, Percent (RO) | | current count and current rate |
| `tramos_comision` | Table Tramos Comision | 1–100 → 1.8 %; 101–500 → 2.5 %; 501+ → 3.5 % | DATA seeded by `after_install`; overlaps refused |
| `item_comision`, `cuenta_comision`, `clave_prod_serv_comision` | Link Item, Link Account, Data | | commission item and income account in `company_plataforma` |
| `plantilla_impuestos_comision` | Link Sales Taxes and Charges Template | "Plataforma - IVA 16" | **[CHANGE v6]** fallback when no `Factura de Comision` matrix row matches |
| `porcentaje_iva_informativo` | Percent | 16 | IVA shown separately on bids (10.1) |
| `modalidad_cobro_tenant`, `suscripcion_mensual`, `porcentaje_comision_tenant_default` | Select, Currency, Percent | Suscripcion, 0, — | **[v6]** how a **Reseller** Company pays the platform (subscription billing is PROPOSED, Question 4) |

---

## 3. Retired names

All v3.1 and v5 retired names still apply (v5 Section 3). Added in v6:

| Retired | Current |
|---|---|
| `Viaje.tier` value `Tenant` | `Reseller`; patch `v1_2.modelo_negocio_por_empresa` (14) |
| `comisiones.TIER_TENANT`; "tier = Marketplace if company = company_plataforma" | `comisiones.modelo_negocio(company)` / `tier_de_company(company)` |
| "Free tier" / "Paid tier" (v5 wording) | Marketplace / Reseller |
| Matrix `tipo_tenant` (v5 proposal) | `modelo_transportista` + `modelo_negocio` |
| v5 rule "PO is staff-only, never on acceptance" (`3f29903`) | Reseller: PO on acceptance; staff button only re-creates it |
| `Company.custom_tipo_tenant` as a matrix key | descriptive only |
| `Sales Invoice.custom_tipo_factura` value `Flete Tenant` | still an option; the Reseller's Sales Invoice is recognised by `custom_viaje` + the Company's model. Rename to `Flete Reseller` in a later patch (Question 6). |

---

## 4. Calculation contract

4.1–4.3 are unchanged from v3.1/v5 (below). 4.4 is new.

### 4.1 Rates (when `tarifas_manuales = 0` and the unit has `rendimiento_km_l`)

```
Cv = precio_diesel / rendimiento_km_l + llantas_km + mantenimiento_km + operador_km + otros_variables_km
overhead_dia = overhead_mensual_total / (max(unidades_activas, 1) × dias_operativos_mes)   # 0 if no Perfil for the company (orange alert)
Cf = operador_dia + costo_fijo_unidad_dia + overhead_dia
```

The rates are snapshotted on every draft save. After submit they are frozen.

### 4.2 Quote

```
casetas_ida      = casetas_ida_api × factor_casetas      # only if casetas_ida is empty or zero while an API price exists
dias_ida         = duracion_horas / horas_operacion_dia   # if empty
dias_regreso     = dias_ida                               # if empty
dias_maniobra    = horas_carga_descarga / horas_operacion_dia  # if empty

costo_ida              = distancia_km × Cv + casetas_ida
costo_fijo_ida         = (dias_ida + dias_maniobra) × Cf
costo_regreso_completo = distancia_km × Cv + casetas_ida + dias_regreso × Cf
costo_regreso_esperado = riesgo_regreso_vacio / 100 × costo_regreso_completo
costo_total            = costo_ida + costo_fijo_ida + costo_regreso_esperado
precio_sugerido        = costo_total / (1 − margen_objetivo / 100)
utilidad_estimada      = precio_sugerido − costo_total
```

Validation: `margen_objetivo < 100`; `0 ≤ riesgo_regreso_vacio ≤ 100`; a draft must be `Borrador`; `Aceptada` needs `precio_sugerido > 0`.

**[v4] Taxes are not part of the quote.** Every amount in 4.1 and 4.2 (`costo_total`, `precio_sugerido`, `utilidad_estimada`) is **net of IVA and of any retention**. Cotizacion Flete, Viaje (`precio_estimado`, `precio_cotizado`, `precio_cliente`), Cotizacion Transportista (`tarifa`, `precio_cliente`), Sales Order and Purchase Order all carry net amounts. IVA and retentions are calculated only on the invoices, with the templates chosen in Section 9. Diesel at 26.98 MXN/L gross (D2) is a **cost input** that includes the IVA paid at the pump. It is not a tax line on the quote.

### 4.3 Reference test vector (reference quote CF-2026-00001, Tortón · 3 ejes, Torreón → Cancún)

| Input | Value | Output | Value |
|---|---|---|---|
| `distancia_km` | 2,586.8 | Cv | 13.30 |
| `casetas_ida` (SCT Camión 3 ejes) | 7,025.00 | Cf | 2,883.33 |
| `dias_ida` / `dias_regreso` (typed) | 2 / 2 | `costo_ida` | 41,429.44 |
| `dias_maniobra` | 0.4 | `costo_fijo_ida` | 6,920.00 |
| `riesgo_regreso_vacio` | 60 % | `costo_regreso_completo` | 47,196.11 |
| `margen_objetivo` | 25 % | `costo_regreso_esperado` | 28,317.66 |
| Tortón profile (DATA) | diesel 24.50, 2.5 km/L, 1.50 / 1.00 / 0.50 / 0.50 per km, 800 + 1,500 per day | `costo_total` | 76,667.10 |
| Perfil Enfa (DATA) | 140,000 / month, 10 units, 24 days | `precio_sugerido` | 102,222.81 |

I recomputed every value independently, and each one matches to the cent. These are the values **before** decision D2.

Expected values **after D2** (diesel 26.98, everything else unchanged). Use them as the acceptance check once the Tortón profile is updated:

| Output | Value |
|---|---|
| Cv | 14.2920 (26.98 / 2.5 + 3.50) |
| Cf | 2,883.33 (unchanged) |
| `costo_ida` | 43,995.55 |
| `costo_fijo_ida` | 6,920.00 |
| `costo_regreso_completo` | 49,762.21 |
| `costo_regreso_esperado` | 29,857.33 |
| `costo_total` | 80,772.87 |
| `precio_sugerido` | 107,697.16 |
| `utilidad_estimada` | 26,924.29 |
| Price per km | 41.63 |

Note: a draft quote re-snapshots the rates on its next save, so it picks up D2 automatically. A submitted quote keeps its old rates; cancel and amend it, or create a new quote, to see the D2 values.

---

### 4.4 Amounts per business model **[v6]**

**Marketplace** (unchanged from the v5 Free tier):

```
precio_cliente   = tarifa                                   # accepted bid, net; the customer pays it to the transporter
comision_monto   = round(tarifa × comision_porcentaje / 100, 2)
neto_transporter = tarifa − comision_monto                  # shown only to the transporter
```

Example (tier rate 1.8 %, tarifa 20,000.00): commission 360.00 + IVA 57.60 = 417.60 invoiced by `company_plataforma` to the transporter; the transporter's own CFDI to the customer is 20,000.00 + its taxes.

**Reseller** (`cotizacion_transportista.precio_reseller()`; v4 F1 priority, with no platform fee):

```
precio_cliente = Cotizacion Flete.precio_sugerido     # Viaje.cotizacion_flete, docstatus = 1 and estado = Aceptada
              or Viaje.precio_estimado                 # server-side estimate (v3.1)
              or round(tarifa / (1 − Tipo de Unidad.margen_default / 100), 2)
comision_estimada = 0
margen = precio_cliente − tarifa                      # Company's gross margin, never shown to the customer
```

Example (accepted CF 25,000.00, tarifa 20,000.00): PO 20,000.00 net to the transporter; SO 25,000.00 net to the customer; margin 5,000.00. Taxes come only on the invoices (9).

**Guards**

| Guard | Model | Behaviour |
|---|---|---|
| Price note | Marketplace | when `precio_estimado > 0` and `tarifa > precio_estimado × (1 + umbral_aviso_precio / 100)`, the customer sees "Esta oferta es N % mayor que el precio estimado"; does not block. `umbral_aviso_precio` default 25, now also seeded by `after_install` (fresh sites never ran the v1_1 patch). |
| Margin alert | Reseller | when `tarifa ≥ precio_cliente`, a Comment "Alerta de margen…" is added to the Viaje timeline (staff only); does not block; the customer gets no note. |

## 5. Data decisions (resolved, see 0.6)

| # | Item | Decision | Action | Owner |
|---|---|---|---|---|
| D1 | Days | Keep typed 2 + 2 on the reference quote; default `duracion_horas / 10` | none (code already does this) | — |
| D2 | Diesel | 26.98 MXN/L gross | set `Tipo de Unidad · Tortón · 3 ejes · precio_diesel = 26.98` on TEST | VM3 |
| D3 | Fuel economy | 2.5 km/L for now | revisit with fleet fuel logs | business |
| D4 | Operating days | 24 | none | — |
| D5 | Driver cost | base 800/day + 0.50/km bonus, both kept | none | — |
| D6 | Other 10 unit types | still open: load profiles or accept the ENFA Settings fallback | — | business |

---

## 6. Proposed changes

### 6.1 P1 status

| # | Change | Status |
|---|---|---|
| P1-1 | `Viaje.company` required | BUILT (`010334f`) |
| P1-2 | `precio_cotizado`, `costo_cotizado` | BUILT (`3f29903`) |
| P1-3 | `Cerrado` + `fecha_cierre` | BUILT |
| P1-4 | Viaje vs VSD Fleet MS as trip of record | **Closed (2026-12-14): Viaje is the trip of record** |

### 6.2 P2

| # | Change |
|---|---|
| P2-1 | Viaje: `km_reales` (Float), `regreso_cargado` (Check). |
| P2-2 | Cotizacion Flete: `precio_por_km` (RO) = `precio_sugerido / distancia_km`. |
| P2-3 | Perfil Costos Negocio: optional auto-count of `unidades_activas` from Vehicle. |
| P2-4 | Typed 0 is overwritten: `dias_maniobra`, `factor_casetas`, `costo_km_variable` / `costo_dia_fijo` (manual) treat 0 as "empty". Add a way to keep an explicit 0. |
| P2-5 | Indexes: `Cotizacion Flete (company, fecha)`, `(estado)`; `Viaje (status)`, `(fecha_cierre)`; `GL Entry (viaje_flete)`. |

### 6.3 P3 (Carga Precisa parity, not scheduled)

Spot / Proyecto toggle with multi-route table; Places autocomplete; monthly fixed-cost table per unit (insurance, depreciation, GPS); minimum fare and rounding; positioning km; conversion to Quotation / Sales Order.

---

### 6.4 The v6 commit (`5073cd2` on `feat/v5-marketplace`)

| File | Change |
|---|---|
| `fixtures/custom_field.json` | `Company.custom_modelo_negocio` (reqd, default Marketplace); `Purchase Invoice.custom_viaje`; `custom_regla_fiscal` / `custom_revision_fiscal` on Sales Invoice and Purchase Invoice |
| `comisiones.py` | `MODELO_*`, `TIER_MARKETPLACE` / `TIER_RESELLER`, `modelo_negocio(company)` (empty = Marketplace), `tier_de_company`, `porcentaje_comision_viaje()` (matrix `comision_enfa` > current tier) |
| `ordenes.py` | Marketplace: tracking SO + commission invoice. Reseller: draft SO (`precio_cliente`) + draft PO (`tarifa`) on acceptance. Documents are built as Administrator after the permission check in `aceptar()` (ERPNext v16 checks Item read inside `get_item_details` even with `ignore_permissions`); the accepting user is logged on the Viaje. `crear_orden_compra` (staff) is Reseller-only and only re-creates a missing PO. |
| `cotizacion_transportista.py` | `calcular_precio_cliente()` per model; `precio_reseller()`; `aceptar()` re-reads the model under the lock, snapshots the price, returns the price note (Marketplace) or none (Reseller); `alerta_margen()` |
| `viaje.py`, `viaje.json`, `viaje.js` | `tier` options `Marketplace/Reseller`, fixed after acceptance; PO button only on Reseller trips |
| `enfa_tax_matrix/` (new DocType) | 2.9 |
| `impuestos.py` | net SO and PO for Viaje orders; `resolver_regla(company, aplica_a, llaves)`; `llaves_de_viaje()`; commission SI → `Factura de Comision`; Reseller SI → `Factura de Venta`; Reseller PI → `Factura de Compra` (new `aplicar_impuestos_compra`) |
| `hooks.py` | fixtures; `before_validate` on Purchase Order and Purchase Invoice |
| `portal.py`, `web_form/cotizar_viaje` | `comision_para_tarifa(tarifa, viaje)` returns `modelo`; Reseller bids show no platform fee |
| `Configuracion Plataforma.mostrar_comision_transportista` **[26121602]** | Check, default off (sandbox MVP). Off: `comision_para_tarifa` returns only `{"mostrar": false}`, Cotizar Viaje shows only the neutral line under Tarifa ("Su tarifa es el precio sin impuestos neto que el cliente le paga a usted; usted le factura el flete."), Viajes Abiertos hides the commission / net columns, WhatsApp `registrar_cotizacion` omits `comision_estimada`. Display only: the fee is still computed from `porcentaje_comision` / tiers / Tax Matrix and invoiced. On: the v6 fee preview. **[26121603]** When `comision_monto` is 0 no commission Sales Invoice is created at all (draft or submitted); the tracking Sales Order is unchanged |
| `install.py` | seeds `umbral_aviso_precio` |
| `patches/v1_2/modelo_negocio_por_empresa.py` | 14 |
| `tests/test_modelo_negocio_v6.py` (new), `tests/test_plataforma_v5.py`, `test_cotizacion_flete.py` | 14 |

---

## 7. Dashboard / report SQL: names to use

| Concept | Use |
|---|---|
| Quote status | `` `tabCotizacion Flete`.estado `` |
| Decided quotes | `estado IN ('Aceptada','Rechazada','Expirada')` |
| Quote price / cost | `precio_sugerido`, `costo_total` |
| Valid quotes | `docstatus < 2` |
| Trip status | `` `tabViaje`.status `` |
| Trips in progress | `status IN ('Asignado','En Transito')` |
| Closed trips | `status = 'Cerrado'` (needs P1-3) |
| Trip baseline | `precio_cotizado`, `costo_cotizado`, `fecha_cierre` (need P1-2, P1-3) |
| Trip km | `distancia_km` |
| Trip carrier / vehicle | `transportista`, `vehiculo` |
| Trip company | `company` (needs P1-1) |

```sql
-- NC3 Precio promedio por km (mes)
SELECT SUM(precio_sugerido) / NULLIF(SUM(distancia_km), 0) AS value
FROM `tabCotizacion Flete`
WHERE company = %(company)s AND docstatus = 1 AND estado = 'Aceptada'
  AND distancia_km > 0 AND fecha BETWEEN %(d1)s AND %(d2)s;

-- NC2 Tasa de aceptación (90 días)
SELECT 100.0 * SUM(estado = 'Aceptada')
       / NULLIF(SUM(estado IN ('Aceptada','Rechazada','Expirada')), 0) AS value
FROM `tabCotizacion Flete`
WHERE company = %(company)s AND docstatus = 1 AND fecha BETWEEN %(d1)s AND %(d2)s;

-- NC4 Viajes en curso (company filter after P1-1)
SELECT COUNT(*) AS value FROM `tabViaje` WHERE status IN ('Asignado','En Transito');
```

Accounting dimension: unchanged design, `label = "Viaje Flete"`, `document_type = "Viaje"`, `fieldname = viaje_flete`, created by an idempotent patch after P1-4.

---

---

## 8. Order and invoice flows **[CHANGE v6]**

### 8.1 Common steps

| # | Actor | Action | Result |
|---|---|---|---|
| 1 | Customer (portal or WhatsApp) | Requests a trip | Viaje `Abierto`, `tier` = its Company's model, server-side `precio_estimado` |
| 2 | Transporter | Bids `tarifa` (net) | Cotizacion Transportista; Marketplace bids show the fee and the net; Reseller bids show no fee |
| 3 | Customer | Sees each bid's `precio_cliente` only, never `tarifa` (Rule 7) | — |
| 4 | Customer or staff | Accepts one bid | row lock; model re-read; price snapshot; other bids `Rechazada`; Viaje `Asignado` |
| 5 | System | Creates the model's documents | 8.2 or 8.3 |
| 6 | Transporter | `En Transito` → `Entregado` | carried to the SO (`custom_estado_viaje`) |
| 7 | Staff | `Cerrado` | SO closed |

### 8.2 Marketplace

Unchanged from v5 8.1–8.3: a submitted tracking SO in the trip's Company (`custom_orden_de_terceros = 1`, rate = `tarifa`, net) that can never be invoiced, and a draft commission Sales Invoice from `company_plataforma` to the transporter's Customer record (`custom_cliente_comision`, Party Link), submitted by `momento_factura_comision`. No PO. The transporter invoices the customer outside the platform. On cancellation the draft commission invoice is deleted and the SO closed.

### 8.3 Reseller

| Document | Company | Party | Rate | Status at acceptance | Taxes |
|---|---|---|---|---|---|
| Purchase Order | the trip's Company | the transporter | `tarifa` | draft | none (net) |
| Sales Order | the trip's Company | the customer | `precio_cliente` | draft | none (net) |
| Purchase Invoice (from the PO, by staff) | same | transporter | | draft | matrix `Factura de Compra` (9) |
| Sales Invoice (from the SO, by staff) | same | customer | | draft | matrix `Factura de Venta` (9) |

No commission invoice is created per trip. How the Reseller pays the platform (subscription or monthly commission) is PROPOSED (Question 4). The Reseller's Carta Porte duties follow 11.

### 8.4 Commission rate (Marketplace)

```
comision_porcentaje = matched "Factura de Comision" row of the trip's Company .comision_enfa   # if > 0
                   or Configuracion Plataforma.porcentaje_comision_vigente                     # tier by active carriers
```

Snapshot on the Viaje at acceptance; later tier or matrix changes do not touch accepted trips.

---

## 9. ENFA Tax Matrix: logic **[BUILT v6]**

### 9.1 Which invoices use the matrix

| Model | Invoice | `aplica_a` | Company of the rows | Fallback when no row matches |
|---|---|---|---|---|
| Marketplace | commission Sales Invoice (platform → transporter) | Factura de Comision | `company_plataforma` (the invoice's company) | `Configuracion Plataforma.plantilla_impuestos_comision`, if it belongs to that company |
| Reseller | Sales Invoice to the customer | Factura de Venta | the Reseller Company | none; `custom_revision_fiscal = 1` |
| Reseller | Purchase Invoice from the transporter | Factura de Compra | the Reseller Company | none; `custom_revision_fiscal = 1` |

Orders (SO, PO) linked to a Viaje are always net (F3). The freight CFDI of a Marketplace trip is the transporter's, outside the platform, so the matrix never taxes it.

Note: the commission **rate** is read from the trip Company's rows (8.4), while the commission **tax template** is read from `company_plataforma`'s rows, because the invoice belongs to that company. When the trip's Company is `company_plataforma` (the normal case) both are the same row set.

### 9.2 Keys

| Key | Source |
|---|---|
| `customer_regimen`, `customer_persona` | the invoice's customer (`custom_regimen_fiscal`, `customer_type`); only on Factura de Venta |
| `carrier_regimen`, `carrier_persona` | the trip's transporter (`custom_regimen_fiscal`, `supplier_type`) |
| `modelo_transportista` | `Viaje.modelo_transportista` (or the bidder's Supplier before acceptance) |

### 9.3 Resolution (`impuestos.resolver_regla(company, aplica_a, llaves)`)

```
rows = ENFA Tax Matrix where activo = 1 and company = company and aplica_a = aplica_a
       and modelo_negocio = Company(company).custom_modelo_negocio
keep rows whose every key is a wildcard ('*' / 'Cualquiera') or equals the trip's key   # an empty trip key matches only a wildcard
order by number of non-wildcard keys DESC, prioridad ASC, name ASC
return first or None
```

Applied once, when the invoice is created (`before_validate`, new drafts only); the accountant's later edits stand. The invoice stores `custom_regla_fiscal` and `custom_revision_fiscal` (1 = nothing applied).

### 9.4 Example seed (DATA; TEST only; to be signed by each accountant)

Marketplace, `company_plataforma` (persona moral, 601):

| Rule | aplica_a | Keys | Template | `comision_enfa` |
|---|---|---|---|---|
| P-C1 | Factura de Comision | all `*` | Plataforma - IVA 16 | empty (tier rate) |
| P-C2 | Factura de Comision | carrier 626 + Fisica | Plataforma - IVA 16 | e.g. 1.5 (promotional, System Manager only) |

Reseller "Yarco Logistic" (601, persona moral): the v5 rows Y-V1…Y-C2 apply unchanged, with `modelo_negocio = Reseller` and `tipo_tenant` read as `modelo_transportista` (Transportista → Transportista Propio). Worked totals on 20,000.00 net, all rows On Net Total:

| Template | Total |
|---|---|
| Venta - IVA 16 Ret IVA 4 | 20,000 + 3,200 − 800 = 22,400.00 |
| Venta - IVA 16 | 23,200.00 |
| Compra - IVA 16 Ret IVA 4 Ret ISR 1.25 | 20,000 + 3,200 − 800 − 250 = 22,150.00 |
| Compra - IVA 16 Ret IVA 4 | 22,400.00 |

SAT facts the rows encode (unchanged from v5 9.1): 4 % IVA retention by a persona moral on ground freight ([LIVA art. 1o-A](https://www.sat.gob.mx/articulo/18243/articulo-1-a); [RLIVA art. 3](https://www.hacienda.gob.mx/LASHCP/MarcoJuridico/MarcoJuridicoGlobal/Reglamentos/26_reg_liva.pdf)); 1.25 % ISR retention from a RESICO persona física ([LISR art. 113-J](https://www.sat.gob.mx/articulo/59511/articulo-113-j); [CROL](https://ayuda.crol.mx/portal/es/kb/articles/retenci%C3%B3n-del-1-25-de-isr-en-el-r%C3%A9gimen-simplificado-de-confianza-resico-6-12-2023)).

### 9.5 Isolation

Unchanged from v5 9.5: rows, templates, invoices and Viajes are filtered by `company`; Customer, Supplier and Item are not company-scoped, so a shared site needs User Permissions on Company, Customer and Supplier (Question 1).

---

## 10. Platform obligations (Marketplace) **[v5, CHANGE v6]**

Being "only a software platform" does not mean no tax duties. A Mexican digital intermediation platform has its own obligations.

### 10.1 Always (even without collecting payment)

- **Monthly information return on the transporters.** The platform reports to the SAT the transporters in whose operations it acted as intermediary, **even when it did not collect** the price or the IVA. The deadline is the 10th of the following month ([SAT, declaración informativa por plataformas tecnológicas](https://www.sat.gob.mx/declaracion/41038/presenta-tu-declaracion-informativa); [LIVA art. 18-J fr. III](http://omawww.sat.gob.mx/plataformastecnologicas/Paginas/PlataformasTecnologicas_Intermediacion/documentos/DisposicionesFiscales_intermediacion.pdf)). Built: Script Report **"Informativa Plataformas 18-J"** (`010334f`); **[v6]** it counts only `tier = Marketplace` trips (Reseller trips are the Company's own sales, not intermediation, see 0.3). It lists, per transporter and month: name, RFC, CURP (personas físicas), fiscal address, the number of trips (`status` in `Entregado/Cerrado`) and their total `tarifa`, and the bank account (CLABE) if known. It is exported in the SAT's layout. Data source: Viaje + Supplier + Address (+ PROPOSED `Supplier.custom_curp`, `custom_clabe`).
- **Show the IVA separately on the offered price.** 18-J fr. I requires the platform to publish the IVA "en forma expresa y por separado" on the offered price ([LIVA 18-J](http://omawww.sat.gob.mx/plataformastecnologicas/Paginas/PlataformasTecnologicas_Intermediacion/documentos/DisposicionesFiscales_intermediacion.pdf)). The accountant should confirm this applies to a Mexican resident. Portal **[CHANGE v6]**: every bid shows `precio_cliente` (on Marketplace equal to the transporter's net price), "IVA 16 %" (`porcentaje_iva_informativo`) and the total as three separate amounts. The label is never "tarifa" (Rule 7).

### 10.2 Only if the platform collects payment (out of scope; `cobro_por_plataforma` stays 0)

If the platform ever collects the freight price on behalf of transporters (an escrow or payment link, as Mercado Libre does), it must withhold:
- From personas físicas: 50 % of the IVA, and ISR at the art. 113-A rate. The rate is 2.1 % for ground transport of passengers and delivery of goods, if freight is classified that way. Without an RFC it is 20 % ISR and 100 % of the IVA ([Siempre al Día, plataformas 2026](https://siemprealdia.co/mexico/fiscal/regimen-fiscal-de-plataformas-digitales/); [LISR 113-A](https://wwwmat.sat.gob.mx/articulo/05058/articulo-113-a)).
- From personas morales: retentions under the 2026 Ley de Ingresos ([RSM, Paquete Económico 2026](https://rsmmx.mx/docs/RSM-Mexico-Paquete-Economico-2026.pdf)).

It would also need to issue retention CFDIs. That is a separate design (payments, retention engine, CFDI de retenciones), and it changes the platform's legal role. v6 keeps `cobro_por_plataforma` read-only at 0.

---

## 11. Transporter operating model and Carta Porte **[v4.1, kept; v6 wording]**

### 11.1 Terms

| Model | Meaning on a trip | The transporter's CFDI (to the customer on Marketplace, to the Reseller on Reseller) | Who issues the Carta Porte |
|---|---|---|---|
| **A · Transportista Propio** | moves the goods with its own vehicle and SICT permit | income CFDI **with** Carta Porte | the transporter |
| **B · Agente de Carga** | hires a subcontractor | income CFDI **without** Carta Porte (`78141501`) | the subcontractor, to the transporter |

### 11.2 Validation when a bid is saved and accepted (unchanged from v4.1)

| Supplier `custom_modelo_operacion` | Allowed on the bid | Checks |
|---|---|---|
| Transportista Propio | fixed to A | A1 permit on the Supplier or Vehicle; A2 `Vehicle.custom_transportista` = the bid's transporter |
| Agente de Carga | fixed to B | B1 registration, only if `exigir_registro_agente_carga = 1` (the Secretaría de Economía registry is still a bill: [Cámara de Diputados initiative](http://sil.gobernacion.gob.mx/Archivos/Documentos/2026/11/asun_5190871_20261109_1794418474.pdf)) |
| Ambos | the transporter chooses per bid | A1 + A2, or B1 |
| empty | bid refused | — |

B2: before `En Transito`, a Model B bid has `subcontratista_nombre` and `subcontratista_rfc`. On Reseller trips the same checks run on the transporter that sells to the Reseller. A Reseller that runs a trip with its own vehicles is outside this app's bid flow (Question 7).

### 11.3 Carta Porte record **[CHANGE v5]**

The Carta Porte record is **evidence the platform keeps**; the platform never stamps anything.

| Fieldname | Type | Notes |
|---|---|---|
| `modalidad` | Select `Generada/Subcontratista`, RO | from `Viaje.modelo_transportista` |
| `rfc_emisor` | Data, RO | Model A: the transporter's RFC; Model B: `subcontratista_rfc` |
| `permiso_sict_tipo`, `permiso_sict_numero` | Data, RO | Model A |
| `cfdi_flete_xml`, `cfdi_flete_uuid` | Attach, Data | **Marketplace, required**: the transporter's freight CFDI to the customer (with Carta Porte in Model A, without in Model B). Its receiver RFC must equal the customer's `tax_id`. |
| `cp_xml`, `cp_pdf`, `uuid_cfdi` | Attach, Attach, Data | Model B: the subcontractor's CFDI with Carta Porte (XML required) |
| `estado_cp` | Select `Pendiente/Completa`, RO | `Completa` = the required uploads present and their RFCs match |

Rules:
- **Model A:** the app may pre-fill the Carta Porte data under the transporter's RFC to help it, but does not stamp it.
- **Model B:** pre-filling under the transporter's RFC is refused ("El transportista opera como Agente de Carga: cargue la Carta Porte del subcontratista").
- **Marketplace, from the customer's side:** the customer downloads the transporter's CFDI from Mis Viajes.
- **Reseller:** the transporter's CFDI is addressed to the Reseller (receiver RFC = the Reseller Company's RFC) and matches the Purchase Invoice; the Reseller's own Sales Invoice is its CFDI to the customer, stamped by its PAC outside this app. When the Reseller subcontracts the whole move it invoices without Carta Porte.
- **Gate:** Viaje → `En Transito` requires `estado_cp = Completa`.

### 11.4 Example: Yarco Logistic

| Trip | `tier` | Operating model | Yarco's CFDI | Carta Porte | Platform documents |
|---|---|---|---|---|---|
| VIA-…-001 | Marketplace | A (own Tortón) | income with Carta Porte, Yarco → customer | Yarco's | tracking SO; commission invoice to Yarco (tier rate on the tarifa + IVA) |
| VIA-…-002 | Marketplace | B (subcontracted) | income without Carta Porte (`78141501`), Yarco → customer | the subcontractor's, uploaded by Yarco | same |
| VIA-…-003 | Reseller = Yarco's Company | B (Yarco hires a carrier) | Yarco's Sales Invoice to the customer, row Y-V3; carrier's invoice to Yarco = Purchase Invoice, row Y-C2 | the carrier's | PO + SO on acceptance; no per-trip commission |

---

---

## 12. WhatsApp channel (enfa-kapso) **[v6, BUILT in this app]**

Project: [`rogerboy38/enfa-kapso`](https://github.com/rogerboy38/enfa-kapso) @ `ee4f038` (three Kapso workflows: `enfa-inbound-router`, `enfa-carrier-bid`, `enfa-carrier-award`; Meta templates `enfa_nueva_carga`, `enfa_adjudicacion`, `enfa_cotizacion_no_adjudicada`). It was read against `main` `27d29a8`; this section aligns it with v6.

### 12.1 API this app exposes (`enfa_marketplace/api/whatsapp.py`, BUILT)

Common contract (all nine): `POST /api/method/enfa_marketplace.api.whatsapp.<name>`.
- **Auth (K3):** header `Authorization: token <api_key>:<api_secret>` of a dedicated API user whose only role is **`ENFA WhatsApp Bot`** (created by patch `v1_2.rol_whatsapp_bot`; it has no DocType permission, the endpoints act on the caller's own records with `ignore_permissions`). When `ENFA Settings.whatsapp_secreto_firma` is set, every call also needs `X-ENFA-Timestamp` (Unix seconds, ±300 s) and `X-ENFA-Signature` = HMAC-SHA256 hex of `"<timestamp>.<raw body>"`. Failures: HTTP 403 `{"error": "no_autorizado"}`. The shared `X-API-Key` of enfa-kapso is **not** accepted.
- **Caller:** `phone` at the body root, else `phone_number`, `context.phone_number` or `context.contact.wa_id` (**[26121404]**; injected by the workflow from the WhatsApp context, never an agent argument) (E.164, or the WhatsApp wa_id without +; Mexican numbers match with or without the legacy 1 after +52). The phone inside the agent's tool arguments (`input`) is ignored, so a model cannot act for another number. Tool arguments may come at the root or under `input`.
- **Responses:** the JSON body itself (no Frappe `message` wrapper). Business errors are HTTP 200 `{"error": "<code>", ...}`, the codes the enfa-kapso prompts use.


| Endpoint | Caller | Contract (v6) |
|---|---|---|
| `identify_contact(phone)` | router | **[26121401]** match the caller against `tabContact Phone` (digits only on both sides: `+`, spaces, dashes, dots, parentheses dropped; Mexico with or without the legacy 1 and the bare 10-digit number), then the Contact's Dynamic Links to an enabled Customer / Supplier; `custom_whatsapp` is the fallback when installed. The same lookup authorises every endpoint. Always returns `{role, customer, supplier, display_name, open_bid_request, open_viajes, locale}` (role customer/carrier/both/unknown; null when not applicable; `locale` = the party's language, else System Settings); `open_bid_request` is always null (invitations are not tracked here); never returns other parties |
| `cotizar_y_crear_viaje(...)` | customer | creates Cotizacion Flete + Viaje through the existing server code; returns the estimate **labelled as an estimate** |
| `listar_cotizaciones(viaje)` | customer | returns `precio_cliente` per bid **only**; never `tarifa`, `comision_estimada` or carrier names beyond what the portal shows (Rule 7) |
| `aceptar_cotizacion(cotizacion)` | customer | **must call `CotizacionTransportista.aceptar()`**, never reimplement it, so the lock, the model branch and the documents are identical to the portal |
| `estado_viaje(viaje)` | customer, carrier | status + dates |
| `registrar_cotizacion(viaje, tarifa, vehiculo, tarifa_incluye_iva)` | carrier | stores `tarifa` **net**: if `tarifa_incluye_iva = 1`, divide by 1.16 (from `porcentaje_iva_informativo`) before saving; validates the vehicle owner |
| `datos_carga(viaje)` | carrier (awarded only) | server-formatted pickup data |
| `mis_vehiculos()` | carrier | vehicles where `custom_transportista` = the carrier |
| `baja_notificaciones(motivo, reactivar)` | carrier | sets `custom_whatsapp_opt_out = 1` (`reactivar` → 0); Info comment on the Supplier; returns `supplier`, `whatsapp_opt_out`, `efectivo_desde` |
| `rol_de_contacto()` | router | **[26122010]** `{cliente, carrier, transportista, vinculo}`: whether the caller's number stands for a customer and/or a carrier. `carrier` is true for the carrier's own line (`vinculo` = `whatsapp`), for an enabled Transportista Admin user with that mobile (`usuario`) and for the carrier whose `custom_cliente_comision` is the caller's Customer (`cliente_comision`). Only the caller's own links; existing endpoints unchanged |
| `rol_viaje_para_telefono(viaje)` | router | **[26122011]** read-only: how the caller's number relates to one trip (VIA-, COT- or CPQ- reference): `{viaje, es_viaje_del_cliente, asignado_al_transportista_vinculado, transportista (awarded carrier, null until awarded), estado_operativo (null until awarded), siguientes (forward states; [] when delivered or cancelled)}`. A number that is neither a customer nor linked to a carrier, or related to the trip in neither way, gets `no_autorizado` and learns nothing; `viaje_no_encontrado`, `falta_campo`. The router opens the Sí/No cycle only on `es_viaje_del_cliente = false` and `asignado_al_transportista_vinculado = true` |
| `notificar_cambio_estado_transportista(viaje, estado_reportado?, nota?, nombre_cliente?)` | customer whose number stands for a carrier | **[26122010]** the "No" of the second cycle: `viaje` (VIA-, COT- or CPQ- reference) must be the linked carrier's awarded trip (`viaje_del_transportista`). Sends the carrier a notice with the customer's display name (`nombre_cliente`, else the WhatsApp context's contact name, else the Customer), the trip, its current state, the reported state (canonical state when it names one, else the phrase) and how to reply; through `enfa_whatsapp_sender` (plantilla `enfa_aviso_cliente_estado`, `variables.texto`) when registered, else Kapso's Cloud API from ENFA Settings `kapso_*` (template when configured, else the free text of `mensaje_aviso_cliente_transportista`). Trace: a bitácora row with no state change (`origen` "Aviso cliente WhatsApp <phone>", `correccion` 0, nota with the Customer's name) and a Comment. Returns `{ok, viaje, transportista, notificado, estado_actual, canal (hook/kapso/null), motivo (sin_canal_salida/error_envio/null)}`; a failed send is logged (Error Log) and still traced |

Error codes: `falta_campo` (+`campo`, `opciones`), `origen_igual_destino`, `fecha_pasada`, `peso_invalido`, `ruta_no_encontrada`, `ruta_demorada` (timeout / network: retry later), **`ruta_no_configurada`** (routing provider answered 401/403: fix the key in ENFA Settings, do not retry), `sin_perfil_costos`, `viaje_no_encontrado`, `sin_cotizaciones`, `viaje_no_adjudicable` (+`status`), `cotizacion_no_encontrada`, `cotizacion_no_enviada` (+`status`), `viaje_no_abierto` (+`status`), **`cotizaciones_cerradas`** (+`fecha_limite`), `tarifa_invalida`, `vehiculo_ajeno`, `sin_vehiculos`, `no_autorizado`, `no_procesado` (+`mensaje`), **`transportista_sin_whatsapp`** (+`transportista`; the linked carrier has no `custom_whatsapp`). `estado_viaje` answers `{"puede_ver": false}` for anything the caller may not see. `datos_carga` returns `existe: false` until Carta Porte (11.3) holds the pickup address, time and contact.

Fan-out: `fanout_nueva_carga` calls the `enfa_whatsapp_sender` hook as `sender(viaje, destinatario, plantilla="enfa_nueva_carga", parametros=[7 strings], variables={...})`; `parametros_nueva_carga` pre-formats {{1}}–{{7}} (dates dd/mm/yyyy, whole km, weight in tonnes, {{7}} = `fecha_limite_cotizacion` dd/mm/yyyy HH:mm). `variables` also carries `segundos_para_cierre` for W2's wait node. No sender is registered yet (the Kapso executions client is not built).

Outbound notices **[26122010]**: `enfa_marketplace/kapso.py` is the built-in sender through Kapso's Meta Cloud API proxy (`POST {kapso_api_url}/{kapso_phone_number_id}/messages`, header `X-API-Key`, Cloud API payload; text, or the template `kapso_plantilla_aviso_transportista` in `kapso_plantilla_idioma` with the body parameters cliente, viaje, estado actual, estado reportado). It is used only when no `enfa_whatsapp_sender` hook is registered, and only by the carrier notice so far; the fan-out keeps waiting for the adapter. Outside Meta's 24-hour window a text send fails and the endpoint answers `notificado: false, motivo: error_envio` (Error Log has the reply): configure the template for production.

Fields needed (2.7): `custom_whatsapp` (Data, unique) on Customer and Supplier; `custom_whatsapp_opt_out` (Check) on Supplier; plus a bid deadline on Viaje (12.2).

### 12.2 Corrections for enfa-kapso

| # | Item in enfa-kapso | Correction |
|---|---|---|
| K1 | README: "`precio_estimado` does not exist — the number is `precio_sugerido`" | true on `main` `27d29a8`, **not** on `feat/v5-marketplace`: `Viaje.precio_estimado` exists (server-side). Quote `precio_sugerido` / `precio_estimado` to the customer only as an **estimate**. On Marketplace the final price is the accepted bid's `precio_cliente` (= `tarifa`); on Reseller it is the Reseller's price (4.4). |
| K2 | Template `enfa_nueva_carga` {{7}} "Cotizaciones cierran" filled from `Viaje.fecha_cierre` | **Wrong field.** `fecha_cierre` is read-only and set when the trip reaches `Cerrado` (P1-3). **Resolved:** {{7}} = `Viaje.fecha_limite_cotizacion` (BUILT), variable `fecha_limite_cotizacion` of W2. The template can be submitted once enfa-kapso renames the parameter (patch prepared, see the review letter). `Cerrado` in the prompts means delivered and closed, not "bids closed"; a closed bid window is `cotizaciones_cerradas`. |
| K3 | Auth: one shared `X-API-Key` | **BUILT:** dedicated API user with role `ENFA WhatsApp Bot` (token auth) plus an optional HMAC signature (12.1). enfa-kapso must send `Authorization: token …` instead of `X-API-Key`, and `phone` at the body root of every tool call. |
| K4 | Customer messages | must never include the carrier's `tarifa` or the commission (Rule 7), in either model |
| K5 | `aceptar_cotizacion` | 12.1: call `aceptar()`; reply with its return value (the Marketplace price note) or nothing |
| K6 | Reseller bids | carrier messages must not mention a platform fee when `comision_para_tarifa` returns `modelo = Reseller` |

Checklist status from the owner (2026-12-14): workflows v2 "built, needs 3 checks"; Meta templates "ready to submit after `fecha_cierre`". With K2, the second item waits for `fecha_limite_cotizacion`, not `fecha_cierre`.

### 12.3 Public carrier page and public quote folio (`enfa_marketplace/api/public.py`, BUILT 2026-12-17)

Fields (fixtures, so fresh installs get them):

| DocType | Fields |
|---|---|
| Supplier (section "Página Pública") | `custom_slug` (unique, lowercase-hyphen), `custom_plan` (Gratis / Pro / Premium), `custom_public_enabled`, `custom_descripcion_publica`, `custom_logo`, `custom_color`, `custom_whatsapp_publico` (E.164) |
| Vehicle | `custom_tipo_de_unidad` (Link Tipo de Unidad): capacity and axles come from the type |
| Lead | `custom_folio_cotizacion`, `custom_origen_widget` (Widget / WhatsApp / Portal), `custom_transportista_slug` |
| Cotizacion Flete (doctype JSON) | `custom_folio_publico` (unique, read-only), `custom_origen_publico`, `custom_transportista_slug` |

Guest endpoints (rate-limited per IP):

- `get_transportista_publico(slug)` (GET): only Suppliers with the page enabled and not disabled; else 404. Returns
  - `supplier`: name, description, logo (public files only), color, plan, operating model
  - `whatsapp`: the public number, else `custom_whatsapp`. The private number is never sent when a public one is set.
  - `vehiculos`: type, capacity, axles, make and model. No plates.
  - `features`: the same keys for every plan.
- `buscar_folio_publico(folio)`: folio is case-insensitive; cancelled quotes are excluded.
  - Guests get the quote's status, route, unit type, price and validity, plus the lead's id only.
  - The bot role and desk sales staff also get `cliente`, `viaje` and the lead's name, mobile and email.
- Supplier validate: normalizes the slug, refuses an enabled page without a slug, and validates the public WhatsApp.

Public page (BUILT 2026-12-17): `/transportista/<slug>` and `/transportista/<slug>/landscape` both render `www/transportista/landscape` (website_route_rules).
- Data: from `transportista_publico()`, the endpoint's core without the HTTP rate limit. The limiter keys on the request, so calling the decorated endpoint from a page would count every page view.
- Not cached.
- Escaping: every carrier-entered value is escaped (Frappe's Jinja does not autoescape). The accent color must be a plain hex value, otherwise #f97316 is used.
- Not found: an unknown, disabled or invalid slug gets a 302 (not a cached 301) to `/transportista-no-encontrado`.
- CTAs:
  - WhatsApp: `api.whatsapp.com/send` with the public number and a prefilled message.
  - "Cotizar flete": `/solicitar-viaje/new?transportista=<slug>`, through `/login?redirect-to=` for guests. The web form needs a customer login, so a guest would get 403.

### 12.4 Carrier operation onboarding and carrier-page requests (BUILT 2026-12-17, instructions-26121703)

**Data model:**
- DocType **Ruta Transportista**: supplier, vehiculo, tipo_de_unidad, origen, destino, tarifa_base (never public), dias_disponibles (`L,M,X,J,V,S,D`), disponible_desde / hasta, notas.
- Child tables **Horario Transportista** (dia, apertura, cierre, cerrado) and **Cobertura Transportista** (estado, ciudad, notas).
- Supplier (section "Operación"): `custom_horario`, `custom_cobertura`, `custom_operacion_cargada`, `custom_plantilla_version`.
- Vehicle: `custom_capacidad_ton` and `custom_ejes` override the Tipo de Unidad values; the public page uses them.
- Viaje: `transportista_slug`.

**`api/portal.py`:**
- `download_plantilla_transportista(tipo)` plus `download_plantilla_{rutas,horario,cobertura}_transportista`: signed-in carrier (26121704 prefers portal auth), 60/min. The CSV is UTF-8 with a BOM, with the exact upload columns and example rows.
- `upload_operacion_transportista`: a base64 .csv (`,` or `;`, UTF-8 or CP1252) or .xlsx, or JSON rows.
  - The template type is detected from the headers, which are case-, accent- and space-insensitive.
  - Returns `ok`, `valid_rows`, `errors` (`{row, field, message}`), `warnings`, `preview` (5 rows) and the normalized `rows`. Writes nothing.
  - The page accepts the three files in one upload.
- `guardar_operacion_transportista`: re-validates every table. Any error returns `{ok: false, errors: {tabla: [...]}}` and nothing is written.
  - Otherwise vehicles are upserted per plate (never deleted), the carrier's routes are replaced, and the schedule and coverage tables are replaced.
  - It then sets `custom_operacion_cargada = 1` and the template version.
- `get_operacion_transportista`.
- Access: every endpoint, downloads included, needs the Supplier's portal user, and the slug must be the user's own Supplier. System Manager can act on any slug.
- Plates: a plate registered to another carrier (or to none) is an error, never a takeover.

**Validation:**
- tipo_de_unidad must be an active type.
- Numbers must be ≥ 0, and ejes must be a whole number.
- Days must be in `LMXJVSD`. Dates are `AAAA-MM-DD` or `dd/mm/aaaa`, with desde ≤ hasta.
- A row needs both origen and destino, or neither. A vehicle-only row needs placas.
- At most 500 rows and 1 MB.
- Schedule: Lunes to Domingo with no duplicates. A day is either open (apertura before cierre) or marked cerrado.

**Page `/transportista/<slug>/operacion`:** the public landing page shows an "Editar mi operación" link to the carrier's own signed-in user.
- Guests are sent to login; another carrier's page returns 403.
- Contents: the downloads, "Prueba con datos demo" (fills the tables with no plates and saves nothing), an upload with an error list or preview, editable route/vehicle, schedule and coverage tables, and a "Guardar operación" button whose errors highlight the table rows.

**Solicitar Viaje with `?transportista=<slug>`:**
- The client script sets the hidden `transportista_slug` and calls `api.public.opciones_transportista(slug)` (guest; unit types and routes, no prices).
- It prefills the unit type and shows the carrier's routes as chips.
- Server side, the slug is kept only for an enabled public carrier.
- Folio quote: with the route cached, `after_insert` creates a Cotizacion Flete. Otherwise the background estimate job creates it once the route is known.
  - Fields: `custom_folio_publico = KOR-XXXXXX` (6 characters, no 0/O/1/I/L), `custom_origen_publico = Widget`, `custom_transportista_slug`.
  - It is submitted, set to Aceptada and linked to the trip, the same as the WhatsApp channel. No second Viaje is created.
- Mis Viajes shows the folio.
- The trip itself stays a marketplace trip open to every carrier: the slug records where the customer came from; it does not assign the carrier.

### 12.5 Public quote form `/cotizar-flete[?transportista=<slug>]` (BUILT 2026-12-17, instructions-26121705)

Decisions confirmed by the owner (26121705):
- A plate owned by another carrier blocks the row.
- Saving replaces the routes; vehicles are added or updated only.
- Folio is `KOR-` plus 6 characters, no 0/O/1/I/L.
- A trip from a carrier page stays open to every Marketplace carrier; the slug is provenance only.
- In production the worker creates a deferred folio.

**The form:** no login.
- Fields: origen, destino, unit type (the carrier's types first), optional date and cargo, optional name, WhatsApp and email.
- A honeypot field catches bots.
- The carrier's frequent routes appear as chips (no prices).
- The landing page's "Cotizar flete" button opens this form; it no longer goes to the login page.

**`api.public.cotizar_publico`** (guest, POST, 10 per 10 minutes per IP):
- Validation: inputs, an active unit type, a future date, WhatsApp in E.164, email format.
- Route and engine via `calcular_estimado`. No route or no rate returns `{ok: false, mensaje}` and creates nothing.
- Otherwise it creates a submitted Cotizacion Flete (estado Enviada), via `crear_cotizacion_folio`, shared with the portal-trip path:
  - `custom_folio_publico`
  - `custom_origen_publico`: Widget with a slug, Portal without
  - `custom_transportista_slug`
  - `vigencia_hasta` = today + 7, which the daily job expires
  - `cliente` empty: it is mandatory only without a public folio (`mandatory_depends_on`), and `crear_viaje` refuses until a customer is assigned
- With any contact data it creates or updates a Lead (`custom_folio_cotizacion`, `custom_origen_widget`, `custom_transportista_slug`). A returning WhatsApp or email number keeps one Lead, which takes the newest folio.
- Returns folio, price, distance, duration, validity and `whatsapp_url`.

**"Quiero que me atiendan por WhatsApp":**
- Text: "Hola, coticé la ruta {origen} → {destino} ({unidad}). Folio: {folio}. Quiero que me atiendan por WhatsApp."
- Number: `ENFA Settings.whatsapp_plataforma` (the Kapso channel, E.164) when set, else the carrier's public WhatsApp; otherwise no button.

`buscar_folio_publico` accepts the 6-character folios in any case. Guests get no contact data.

### 12.6 WhatsApp channel additions for carriers and folios (BUILT 2026-12-17, instructions-26121708)

- **`viajes_abiertos_transportista`** (bot auth; caller must be a carrier; optional `tipo_de_unidad`, `limite` 1-50, default 10):
  - Returns `{"viajes": [...]}`: trips with status `Abierto` whose bid deadline has not passed (the portal's rule), soonest deadline first.
  - Each item: `{name, origen, destino, tipo_de_unidad, fecha (dd/mm/yyyy), fecha_limite_cotizacion (dd/mm/yyyy HH:mm or ""), status, distancia_km (whole km, text), carga, ya_cotizado}`. `ya_cotizado` means the caller has an `Enviada` bid on the trip.
  - No trips returns `[]`; an unknown phone returns `no_autorizado`.
- **`registrar_lead_folio`** (bot auth; body `folio` required, `nombre` optional; phone from the body root):
  - The folio must belong to a non-cancelled Cotizacion Flete, otherwise `folio_no_encontrado {folio}`.
  - A Lead whose `mobile_no` or `whatsapp_no` matches one of the phone's E.164 variants is updated (`created: false`; a placeholder "Prospecto …" name takes `nombre`). Otherwise a Lead is created.
  - `custom_folio_cotizacion`, `custom_transportista_slug` and `custom_origen_widget` come from the quote (`custom_origen_publico`), never from the caller.
  - Returns `{ok, lead, created, cotizacion, folio}`. Errors: `falta_campo folio|phone`.
- **`identify_contact`** adds `supplier_slug` (the carrier's `custom_slug` or null) and `viajes_abiertos` (the carrier's open trips as objects, as above, first 10). `open_viajes` is unchanged: the customer's own trips as strings.
- **Folio format:** generated as `KOR-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}`, which every `KOR-[A-Z0-9]{6}` check matches. Lookups are case-insensitive.

Next: Kapso's "Coticé la ruta / folio" intent calling `buscar_folio_publico`.

### 12.7 Lead for unknown WhatsApp numbers (BUILT 2026-12-17, instructions-26121709)

- **`registrar_lead_whatsapp`** (bot auth; phone from the body root; optional `nombre`, `folio`, `transportista_slug`, `origen` (Widget | WhatsApp | Portal, default WhatsApp), `mensaje`):
  - The caller's Lead is found with `lead_de(phone)`: `mobile_no`, `phone` or `whatsapp_no` matching digit-only (same variants as Contact Phone identity), else a Contact linked to a Lead with a matching Contact Phone. If there is none and the folio's Lead from the public form has no phone, that Lead is used. A folio Lead with another number is never taken over.
  - **Found:** only empty fields are filled (`mobile_no`, `whatsapp_no`, `custom_origen_widget`, `custom_folio_cotizacion`, `custom_transportista_slug`). `nombre` replaces only a made-up name ("WhatsApp 1234", "Prospecto KOR-…"). Returns `created: false`, and `updated: true` when something changed.
  - **Not found:** a Lead is created with `lead_name` = `nombre` (letters, accents, spaces, ' . -, 2–120 characters) or "WhatsApp " + the last 4 digits. It also gets `mobile_no`, `phone` and `whatsapp_no` set to the E.164 number, `status` Open, and `company` from Global Defaults, else Configuracion Plataforma. `utm_source` is set to WhatsApp only when that UTM Source exists. `mensaje` is saved as a comment.
  - **Contact:** the Lead always ends with a linked Contact whose Contact Phone is the caller's (primary mobile), whether it was created by ERPNext's CRM Settings auto-contact or by this endpoint.
  - **Folio and slug:** a valid folio of a non-cancelled Cotizacion Flete gives `folio` and `cotizacion`. An unknown folio gives `folio: null`, `folio_error: "folio_no_encontrado"` and is still `ok`. `transportista_slug` must be an enabled public carrier's slug, else the folio quote's slug, else it is ignored.
  - **Response:** `{ok, lead, created, updated, contact (Contact ID), lead_name, folio, folio_error, cotizacion, origen_widget, transportista_slug}`.
  - **Errors:** `falta_campo phone`; `no_procesado` on an unexpected error (rolled back and written to the Error Log).
  - Runs with ignore_permissions behind the bot token; no DocPerm was added to ENFA WhatsApp Bot.
- **`identify_contact`** adds `lead` (the caller's Lead or null, for every role) and `whatsapp_registered` (true when the number is a customer, carrier or Lead). `role` stays `unknown` for a caller who is only a Lead, so existing routing is unchanged.
- **`actualizar_lead_whatsapp`** (instructions-26121710; bot auth; `nombre` and/or `email` (alias `email_id`)): the caller's own data from the chat ("Quiero darte mis datos").
  - Unlike `registrar_lead_whatsapp`, it overwrites. `nombre` replaces any name, and `email` sets the email; the linked Contact's first name and primary email follow.
  - If the caller has no Lead, one is created first (`created: true`).
  - Returns `{ok, lead, created, updated, contact, lead_name, email_id}`.
  - Errors: `falta_campo phone|nombre` (neither field given), `nombre_invalido`, `email_invalido`, `email_en_uso` (another Lead has the email, unless CRM Settings allows duplicates), `no_procesado`.
- **`get_lead_por_telefono`** (bot auth): the caller's own Lead as `{"lead": {name, lead_name, email_id, custom_folio_cotizacion, custom_origen_widget, custom_transportista_slug}}`, or `{"lead": null}`.

### 12.8 CRM flow: Lead → Opportunity → Customer → Viaje → Cotizacion Transportista (BUILT 2026-12-17, instructions-26121711)

- **Decision:** the customer's quote stays Cotizacion Flete + Viaje, and carriers keep bidding with Cotizacion Transportista on the Viaje (it plays the Supplier Quotation role). Buying > Request for Quotation and Supplier Quotation are not used. The Customer is created right before the Viaje (the D2 "create Customer immediately" variant), so a Viaje always has a cliente.
- **Sales Stage "Cotizar"** is created by patch `v1_2.etapa_venta_cotizar` and by after_install.
- **`convertir_lead_a_oportunidad`** (bot auth; the caller's own Lead, which must exist):
  - Returns the Lead's open Opportunity (any status except Lost / Closed; an Open one is moved to Quotation / Cotizar), else creates one with ERPNext's Lead → Opportunity mapping: status Quotation, sales_stage Cotizar, opportunity_type Sales, the Lead's company or the default company, contact_mobile and whatsapp.
  - Returns `{ok, lead, opportunity, created, status, sales_stage, customer}`. Error: `lead_no_encontrado`.
- **`oportunidad_a_customer`** (bot auth; optional `opportunity`, which must belong to the caller's Lead):
  - A caller who already is a customer gets that Customer back.
  - Otherwise the Customer already made from the Lead (`Customer.lead_name`) is returned, or one is created with ERPNext's Lead → Customer mapping: customer_name from lead_name, lead_name, opportunity_name, custom_whatsapp (unless another Customer holds the number), and the default group and territory.
  - ERPNext links the Lead's Contact (with the caller's Contact Phone) to the Customer and marks the Lead Converted, so `identify_contact` returns `role: "customer"` from then on.
  - Returns `{ok, customer, created, lead, opportunity}`. Errors: `lead_no_encontrado`, `oportunidad_no_encontrada`, `falta_campo phone`.
- **`cotizar_y_crear_viaje`:** a caller who is not a customer but has a Lead is converted first (Opportunity + Customer). The conversion is rolled back with the quote if the quote fails. Callers without a Lead still get `no_autorizado`. The response adds `customer` and `customer_created`, and a comment on the Opportunity names the Viaje.

### 12.9 Embeddable quote widget (BUILT 2026-12-17, instructions-26121713 / 26121714)

- **Decisions (26121714):**
  - Folio only: the widget creates a Cotizacion Flete, a Lead and a folio, never a Viaje. The Viaje comes later on WhatsApp (`cotizar_y_crear_viaje` converts the Lead).
  - Lead-first: Nombre + Correo are required before any price.
  - Backend is enfa_marketplace; kordinia_b2a is not installed and no Lead/Carrier/Quote DocTypes are duplicated. Leads are ERPNext CRM Leads, linked to the carrier by `custom_transportista_slug`.
  - Front end is Victoria's approved widget (mockup v30), wired to `cotizar_widget`.
- **`/widget/cotizar?transportista=<slug>&embed=1[&modo=hero|popup]`:** a standalone page with no site header or footer.
  - Carrier branding: name, color, logo, and the Kordinia credit (hidden when the plan's `marca_blanca` feature is on: Pro and Premium).
  - Unit tabs come from active Tipo de Unidad, the carrier's own types first. Victoria's icons are chosen by keywords in the unit name; camionetas and unknown types use the small truck.
  - City suggestions come from the carrier's routes.
  - Unknown slug → 302 to /transportista-no-encontrado. No slug → a platform widget.
  - The hero iframe reports its height to the loader; the popup's close button closes the bubble.
- **`cotizar_widget`** (guest POST, 10 per 10 minutes per IP, honeypot `sitio_web`):
  - Arguments: `nombre`, `email` (both required), `origen`, `destino`, `tipo_de_unidad` (active), optional `transportista`, `fecha` (not past), `notas`, `peso_kg` (0–80,000).
  - The Lead (one per email; it takes the newest folio and slug) is saved with a new folio before the estimate.
  - Priced: a submitted Cotizacion Flete with that folio (origin Widget/Portal, valid for 7 days).
  - Unpriced (no route, or no cost data for the unit): no Cotizacion Flete; the Lead keeps the folio plus a comment "Solicitud sin tarifa …", and the response has `priced: false`.
  - Returns `{ok, priced, folio, cotizacion, viaje: null, precio_sugerido, moneda, distancia_km, incluye_casetas, origen, destino, tipo_de_unidad, fecha, fecha_larga, vigencia_hasta, whatsapp_url}`. No cost, commission or carrier prices.
  - `whatsapp_url` is `https://api.whatsapp.com/send/?phone=<n>&text=<msg>&type=phone_number&app_absent=0`. The number is `whatsapp_destino(slug)` at quote time: ENFA Settings `whatsapp_plataforma`, else the carrier's public WhatsApp. The message is Victoria's exact text: "Hola, soy {Nombre}. Coticé la Ruta: {Origen} → {Destino} • Unidad: {Unidad} • Fecha de carga: {fecha larga} • Folio: {folio} ¿Me pueden confirmar la tarifa final y disponibilidad por favor?"
  - `buscar_folio_publico` finds both priced folios (cotizacion + lead) and unpriced ones (lead only).
- **Loader `cotizador_js?transportista=<slug>`** (guest GET):
  - Returns `public/js/cotizador-loader.js` wrapped with the carrier's config. It puts the hero iframe in `#enfa-cotizador` (or `data-hero`) and Victoria's floating bubble in a Shadow DOM (`data-burbuja="0"` turns it off).
  - The widget is always served by the platform, so updates reach every site.
  - Embed URLs use `url_publica()`: the site's host_name, because get_url appends the bench port in developer mode.
- **/transportista/<slug>/operacion** section 6 "Comparte tu cotizador": the iframe snippet, the script snippet, "Copiar código" buttons and the direct /cotizar-flete link. Shown only when the public page is enabled.
- `/cotizar-flete` and `cotizar_publico` are unchanged (`registrar_lead` now takes the folio instead of the quote).

### 12.10 Widget decisions (BUILT 2026-12-17, instructions-26121715)

- **WhatsApp destination:** `whatsapp_destino(slug)` uses the carrier's saved `custom_whatsapp_publico`, else `custom_whatsapp`, read at quote time. ENFA Settings.whatsapp_plataforma is used only when the carrier has none, or when there is no carrier. This applies to the widget and /cotizar-flete. The message and folio are unchanged.
- **Carrier-editable WhatsApp:** `portal.guardar_whatsapp_publico(slug, whatsapp)` (logged-in carrier portal user for its own slug; System Manager for any slug; POST; 20/min).
  - `whatsapp_mexico` normalizes the number to +52 and 10 digits (accepts 10 digits, 52+10, or 521+10). Empty clears it, falling back to custom_whatsapp.
  - Each change adds an Info comment on the Supplier: old → new, by whom; the comment is timestamped.
  - UI: /transportista/<slug>/operacion section 6 "WhatsApp para cotizaciones".
- **Plan gating:** the embeddable widget is the `widget_embebible` feature (Pro, Premium).
  - For a carrier on another plan, /widget/cotizar redirects to its /cotizar-flete link, the loader returns `null` (does nothing), and the operation page shows only the direct link, with no snippet.
  - The Kordinia credit shows on Gratis and on the platform widget, and is hidden by `marca_blanca` (Pro, Premium).
- **Framing:** the `after_request` hook `encabezados.encabezados_marco` sends `Content-Security-Policy: frame-ancestors *` and no X-Frame-Options for /widget/… (and /transportista-no-encontrado); every other response gets `X-Frame-Options: SAMEORIGIN`.
  - An nginx in front must not add its own X-Frame-Options for /widget/.
- **Email checks in `cotizar_widget`, before any Lead is created:**
  - Disposable domains, and their subdomains, from ENFA Settings.dominios_correo_desechable (one per line; seeded by patch v1_2.dominios_correo_desechable).
  - An MX check (dnspython, an app dependency): NXDOMAIN, a null MX, or no MX and no A/AAAA record is refused. Timeouts fail open. Answers are cached for a day.
  - The in-widget typo correction is unchanged.
- **Privacy:** the widget links "Aviso de privacidad" to /privacidad only when a published Web Page has that route. On enfa-test the page exists unpublished, with placeholder text, until the approved text is added.
- **Infrastructure on VM3 (enfa-test):**
  - /etc/gai.conf has `precedence ::ffff:0:0/96 100` (IPv4 first; backup /etc/gai.conf.bak-20261217). The gravatar lookup that ERPNext runs on Lead/Contact save fell from about 10 s to about 0.2 s. Frappe has no switch to turn gravatar off.
  - nginx conf.d/enfa-test.conf trusts X-Forwarded-For only from 127.0.0.1/::1, the ngrok agent (`set_real_ip_from`, `real_ip_recursive on`), and forwards `X-Forwarded-For $remote_addr`. A client-sent X-Forwarded-For can no longer choose its rate-limit key.
  - Production needs the same pattern: trust X-Forwarded-For only from its own load balancer or proxy addresses.

---

### 12.11 Referral promotion on WhatsApp registration (BUILT 2026-12-22, instructions-26122201 / 26122204)

- **Code:** `REF-<digits>`, the referrer's WhatsApp number as WhatsApp sends it (country code, no `+`), e.g. `REF-528714765066`; the single referral link pre-fills "… Ref: REF-528714765066". `enfa_marketplace/referidos.py` normalises: prefix in any case, with or without `-` `_` `:`, the number with or without `+`, spaces, dashes or dots, found anywhere in a text (`extraer_codigo`); a bare number (`+52…`, `52…`) is a code only when passed as `codigo_referido`, never from free text. Mexican 52 / 521 variants are the same referrer (`variantes_digitos`).
- **`registrar_lead_whatsapp`** takes the code from `codigo_referido` (root or `input`), else from `mensaje` (the first message); without a code the flow and the existing keys are unchanged. The response always adds: `codigo_referido` (canonical or null), `referido_por` (Customer / Supplier ID or null), `referidor_tipo` (`Customer` | `Supplier` | null), `promocion_aplicada`, `dias_acreditados`, `motivo` (null on a fresh credit), `referido_promocion` (row name), `promocion_free_hasta` (the referrer's window end, yyyy-mm-dd). `ok` stays true and the Lead is created or updated in every case.
- **Rules:** referrer = enabled Customer (`cliente_de`) or carrier (`transportista_de`) with that number; a Lead is not a referrer yet. The referred number must be new (no Customer, Supplier, Lead or Contact Phone before the call); one credit per referred number; no self-referral. Days = `ENFA Settings.dias_promocion_por_referido` (seeded 5; 0 = off); `tope_dias_promocion_referidos` (seeded 0 = none) caps the referrer's accumulated days, the last referral credits only the remainder. The referrer's `custom_referidos_count`, `custom_dias_promocion_acumulados` and `custom_promocion_free_hasta` (max(today, current end) + days) are updated without bumping `modified`.
- **`motivo`:** `sin_codigo`, `codigo_invalido`, `referidor_no_encontrado`, `referidor_no_valido` (the code's number is only a Lead), `auto_referido`, `referido_duplicado` (credited to another referrer before), `referido_existente`, `promocion_desactivada`, `tope_alcanzado`, `ya_acreditado` (the same registration again: `promocion_aplicada: true` with the original days, nothing added), `error_referido` (unexpected; rolled back to the referral's savepoint and written to the Error Log). A code that arrives after the number is registered does not credit (decision 6: first message only).
- **Referido Promocion** (`REFP-YYYY-#####`, module ENFA Marketplace): one row per attempt that carried a code: `codigo_referido`, `referidor_tipo` / `referidor` (Dynamic Link), `referidor_telefono`, `referido_telefono` (digits), `referido_lead`, `referido_contact`, `estado` (Acreditado | Rechazado), `motivo`, `dias_acreditados`, `fecha_acreditacion`, `promocion_free_hasta`, `origen` (WhatsApp link), `notas`. System Manager full, Operaciones read / write / report. The Customer a referred Lead later becomes is `Customer.lead_name`.
- What the Free window grants is not wired to billing or plans yet: the date is stored for prompts and a later rule. The carrier plan (`custom_plan` Gratis) and `custom_widget_grace_until` are unchanged.

### 12.12 Invitation links and QR codes (BUILT 2026-12-22, instructions-26122203 / 26122204)

- **DocType `Invitacion WhatsApp`** (`INV-YYYY-#####`, desk only, module ENFA Marketplace; System Manager and Operaciones): `tipo` (Proveedor | Cliente | Transportista | General), `nombre`, `activo`, `referidor_tipo` / `referidor` (Dynamic Link to Customer / Supplier) or `telefono_referidor`, `nota`, `foto` (Attach Image), `ubicacion` (Geolocation) + `url_mapa`. Computed on save, read-only: `codigo_referido`, `destino`, `enlace`, `mensaje_compartir`, `qr` (public PNG attached to the row, generated with the `qrcode` library; regenerated only when the link changes, the previous file removed), `generado_en`.
- **Link:** `https://wa.me/<destino>?text=<texto>` for General (type or name "General"); with a referrer `…<texto>%20Ref%3A%20REF-<digits>`, e.g. `https://wa.me/15559020200?text=Hola%2C%20quiero%20cotizar%20un%20flete%20Ref%3A%20REF-528714765066`. The referrer's number comes from the party (`custom_whatsapp`, else mobile, else the primary Contact's mobile) or from the typed phone, normalised to `REF-<digits>` (`referidos.codigo_de`); the QR decodes exactly `enlace`. A General invitation ignores any referrer.
- **Settings (ENFA Settings):** `whatsapp_invitaciones` (destination; the Meta sandbox +15559020200 on enfa-test, the production line when Meta confirms; `whatsapp_plataforma` is not used for these links and nothing is seeded), `mensaje_invitacion_whatsapp` (seeded "Hola, quiero cotizar un flete"), `mensaje_compartir_invitacion` (seeded). Saving ENFA Settings with a change in any of them regenerates every active invitation (`regenerar_activas`); inactive ones keep their last link. Without a destination an invitation cannot be saved.
- **Form buttons:** Compartir por WhatsApp (`https://wa.me/?text=<mensaje_compartir>`: WhatsApp asks whom to send it to), Copiar enlace, Descargar QR; the link is the form headline. The server sends nothing; the referred number's registration is 12.11.

### 12.13 Manual-onboarding bridge: Solicitud Alta Manual (BUILT 2026-12-22, instructions-26122212 / 26122213)

- **Purpose:** while the carrier branch is not wired and the production WABA is pending, the bot hands a person to the team when it cannot register them itself (ambiguous role after the clarification question, carrier without a VM3 contract, channel not enabled, endpoint error, missing data). The router asks the role question first; the request is filed only after that.
- **`solicitar_alta_manual`** (bot auth; phone from the root): `motivo` required (`rol_ambiguo` | `transportista_sin_contrato` | `canal_no_habilitado` | `error_endpoint` | `datos_incompletos` | `otro`; unknown values become `otro`), optional `rol_declarado` (cliente | transportista), `nombre_perfil` (else the WhatsApp context name), `mensaje`, `codigo_referido`, `crear_lead` (default 1). A number that is not a customer or carrier yet gets its Lead + Contact (same path and referral rules as `registrar_lead_whatsapp`, so the response also carries the eight referral keys); an existing customer / carrier is linked instead (`cliente` / `transportista`). **One open request per phone** (E.164 variants): a second call updates the open request (`intentos` + 1, latest `mensaje`, missing fields filled, the original `motivo` kept) and sends no second alert. Response: `{ok, solicitud, created, estado, intentos, lead, contact, cliente, transportista, aviso_admin: {panel, whatsapp, motivo}, mensaje_usuario, …referral keys}`; `mensaje_usuario` is `ENFA Settings.mensaje_alta_manual_usuario`. Errors: `falta_campo motivo|phone`. HTTP 200 always.
- **Alert (`enfa_marketplace/alta_manual.py`):** desk always: an assignment (ToDo + notification) to every enabled user of `ENFA Settings.rol_aviso_alta_manual` (seeded Operaciones); no users → `panel: false, motivo: sin_usuarios_rol`. WhatsApp optional (`aviso_alta_manual_por_whatsapp`, off by default) to `whatsapp_aviso_alta_manual` through the Kapso client: the template `kapso_plantilla_aviso_alta_manual` (parameters nombre, teléfono, rol, motivo, solicitud) or free text inside the 24 h window; `whatsapp` is `true`, `false` (reason in `motivo`: `sin_numero_admin`, `kapso_no_configurado`, `error_envio`) or `null` when off. A failed alert is recorded on the request (`aviso_whatsapp_error`) and never fails the call. The request stores `aviso_admin_enviado` and `canal_aviso` (`panel`, `panel+whatsapp`, `ninguno`).
- **Re-alert:** the hourly scheduler job `alta_manual.reavisar_pendientes` re-alerts requests still Pendiente whose last alert is older than `horas_reaviso_alta_manual` (seeded 24; 0 = off): a desk notification per user and the WhatsApp alert when enabled. The scheduler must run on the site for this (enfa-test runs no worker; the job is covered by tests and can be called from the console).
- **DocType `Solicitud Alta Manual`** (`SAM-YYYY-#####`): `telefono` (E.164), `nombre_perfil`, `rol_declarado`, `motivo`, `estado` (Pendiente | En proceso | Resuelta | Descartada), `intentos`, `fecha_solicitud`, `ultimo_contacto`, `mensaje`, `codigo_referido`, `referido_promocion`, `lead`, `contact`, alert fields, `atendido_por`, `fecha_resolucion`, `cliente`, `transportista`, `notas`. Desk buttons En proceso / Resuelta (needs the Customer or Supplier created, or a note) / Descartada (`cambiar_estado`, write permission): resolving records who and when and closes the assignments; afterwards the same phone can file a new request. The controller also refuses a second open request for a phone. System Manager full; Operaciones create / read / write.
- **`identify_contact`** adds `alta_manual_pendiente` (true while the number has an open request).
- **ENFA Settings** section "Alta manual (puente)": `whatsapp_aviso_alta_manual` (E.164, never seeded: no sandbox number as a default destination), `aviso_alta_manual_por_whatsapp`, `kapso_plantilla_aviso_alta_manual`, `rol_aviso_alta_manual`, `horas_reaviso_alta_manual`, `mensaje_alta_manual_usuario` (seeded with the agreed sentence). Patch `v1_2.alta_manual` seeds role, hours and text.

### 12.14 WhatsApp channels (BUILT 2026-12-22, instructions-26122214 / 26122215 / 26122216)

- **DocType `Canal WhatsApp`** (`enfa_marketplace/canales.py`): one row per number the platform exposes or sends from. Name = immutable identifier (`canal`, lowercase, e.g. `publico`, `envios`, `cotizador`, `sandbox`); `numero` E.164 **with "+"** (`digitos` derived for wa.me), `phone_number_id` and `waba_id` (Meta references; Kapso's trigger is bound to the phone_number_id on Kapso's side, never moved from here), `entorno` (sandbox | produccion), `activo`, `aprobado` + `fecha_aprobacion`. Validations: identifier format, E.164, approved needs a number, the same number elsewhere must carry the same phone_number_id; a productive row without phone_number_id only warns. System Manager full, Operaciones read.
- **Blocked channel** (`canales.bloqueo`): inactive → `inactivo`; no number → `sin_numero`; `produccion` and not approved → `no_aprobado`; no row / empty pointer → `canal_no_configurado`. A blocked channel emits no link or QR and sends nothing; sandbox needs no approval.
- **Pointers in ENFA Settings** (section "Canales de WhatsApp"): `canal_publico` (Invitacion WhatsApp link / QR / share, and what Kapso reads), `canal_envios` (the bot's outbound sender: `kapso.ajustes()` takes the phone_number_id from this row, so alerts never leave on the public number; blocked → `configurado()` false), `canal_cotizador` (widget / public quote CTA `whatsapp_destino` and the public page fallback), `canal_sandbox` (tests; selectable on an invitation). Legacy flat fields `whatsapp_plataforma`, `kapso_phone_number_id`, `whatsapp_invitaciones` are read-only "(legado)" and no longer read once the rows exist; a later commit removes them after every flow is verified.
- **Migration** (patch `v1_2.canales_whatsapp`, idempotent): creates `publico`, `envios`, `cotizador`, `sandbox` from the legacy values (`whatsapp_invitaciones` → publico / envios / sandbox numbers, `kapso_phone_number_id` → envios id, `whatsapp_plataforma` → cotizador), all `sandbox`, active, not approved; points the four pointers when empty; existing invitations get `canal = publico`. No number is written by code.
- **`canal_whatsapp`** (bot auth, read-only, no caller phone needed; `canal` optional = pointer or identifier, default canal_publico): `{canal, descripcion, numero, digitos, phone_number_id, waba_id, entorno, activo, aprobado, fecha_aprobacion, bloqueado, motivo_bloqueo, enlace_base}`; `enlace_base` null while blocked. Errors `canal_no_configurado` (empty pointer), `canal_no_encontrado`.
- **Invitacion WhatsApp** now carries `canal` (prefilled from `canal_publico`, changeable before saving), `publicado`, `estado_enlace` (Vigente | Desactualizado | Bloqueado), `motivo_bloqueo`, `canal_entorno`; saving on a blocked channel fails with the reason; the form shows a SANDBOX pill for sandbox channels. **Hybrid rule** (`aplicar_hibrido`, on a channel change of number / activity / approval / environment and on a text change in ENFA Settings): blocked channel → every invitation Bloqueado, QR removed; otherwise active drafts regenerate at once, published and inactive invitations become Desactualizado and lose their QR file, and the published ones are reported to the operations role (desk notification) for a confirmed regeneration with the form button (`regenerar`, write permission). Share buttons only while Vigente.

### 12.15 Blocking unwanted numbers with an attempt threshold (BUILT 2026-12-22, instructions-26122217 / 26122218)

- **Rule:** the router registers the inbound that opens every new run with `registrar_intento_whatsapp`, once per run and before any branch (instructions-26122302, policy A: the router cannot classify an inbound as unwanted, so VM3 decides; a resumed wait only asks `esta_bloqueado`). ENFA Settings holds the policy: with `intentos_solo_numeros_desconocidos` on (seeded 1) a number the system already knows (Customer, Supplier, Lead or any Contact Phone: `whatsapp.conocido_como`, the predicate the referral promotion also uses) is **omitted** (accion `omitir`, no row, nothing counted or blocked); a message inside `minutos_agrupacion_intentos` (seeded 10; 0 = off) of the last counted attempt is stored as `agrupado` and does not count (a burst is one attempt); the rest count until the number reaches `intentos_bloqueo_whatsapp` (seeded 3) inside `ventana_intentos_bloqueo_horas` (seeded 24 h); then the number is blocked locally and, when `bloqueo_meta_habilitado` is on (off until Meta approves the number), Meta is asked too (the attempt itself is within 24 h). A blocked number is ignored at once, known or not (a staff block of a customer stands). Empty policy rows read as their seeds (fail-safe). Numbers are grouped by their normalised E.164 form (+, Mexican 52 / 521 variants as one number).
- **DocTypes (`enfa_marketplace/bloqueados.py`):** **Numero Bloqueado** (name = E.164 number): `numero`, `digitos`, `activo`, `origen` (Desk | WhatsApp bot | API), `fecha_bloqueo`, `bloqueado_por`, `intentos_previos`, `fecha_desbloqueo`, `motivo`, `notas`, `bloqueado_meta`, `fecha_bloqueo_meta`, `respuesta_meta`; one row per number, the platform's channel numbers refused; System Manager full, Operaciones create / read / write. **Intento Numero WhatsApp** (`INT-YYYY-#####`): `numero`, `digitos`, `fecha_intento`, `origen`, `run_id`, `message_id`, `resultado` (contado | bloqueado | ignorado | agrupado), `motivo`, `bloqueado_meta`, `fecha_bloqueo_meta`; Operaciones read.
- **Endpoints (bot auth; `numero` optional on all four, default the caller):**
  - `registrar_intento_whatsapp(run_id?, message_id?, origen?)`: blocked → `{bloqueado: true, accion: "ignorar", numero, motivo, bloqueado_meta, umbral}` (the attempt is stored as ignorado); known number with the policy on → `{bloqueado: false, accion: "omitir", numero, motivo: "numero_conocido", conocido_como (cliente | transportista | lead | contacto), intentos, umbral, ventana_horas, repetido: false, agrupado: false}` (no row); below the threshold → `{bloqueado: false, accion: "contar", numero, intentos, umbral, ventana_horas, repetido, agrupado}` (`agrupado: true` = stored as agrupado, `intentos` unchanged); on the threshold → `{bloqueado: true, accion: "bloquear", numero, bloqueado_meta, motivo ("N intentos en H h"), motivo_meta, intentos, umbral, registro}`. The same `message_id` is never counted twice (`repetido: true`, no row). Attempts before the last unblock do not count. Router mapping: omitir / contar → continue; ignorar / bloquear → silent end; error / timeout → log and continue (fail-open). `message_id` must be the id of the event that triggered the run, bound in the first node (never the conversation's latest message); only `direction = inbound`.
  - `esta_bloqueado()` (read-only): `{bloqueado, numero, motivo, fecha_bloqueo, bloqueado_meta}`.
  - `bloquear_numero_whatsapp(motivo?, notas?, escribio_24h?, via_meta?)`: local block (reasons and notes appended on an existing row, a deactivated row is reactivated) and Meta when the switch is on and the number wrote within 24 h (true by default when the target is the caller). `{ok, numero, bloqueado: true, bloqueado_meta, motivo, motivo_meta (null | meta_deshabilitado | fuera_de_24h | kapso_no_configurado | error_meta | ya_bloqueado_meta), creado, registro}`.
  - `desbloquear_numero_whatsapp(motivo?)`: `activo = 0`, `fecha_desbloqueo`, the reason in `notas`; `{ok, numero, bloqueado: false, desbloqueado, registro}`. Meta's unblock is not automated.
  - Errors: `falta_campo numero`, `numero_protegido`.
- **Server-side safety net:** the `@endpoint` wrapper answers `{"error": "numero_bloqueado"}` (HTTP 200, nothing executed) to a blocked caller on every endpoint except the four above.
- **Meta Block Users** (`kapso.bloquear_usuario`): `POST {kapso_api_url}/{phone_number_id of canal_envios}/block_users`, body `{"messaging_product": "whatsapp", "block_users": [{"user": "+<digits>"}]}`; HTTP errors or `failed_users` are recorded in `respuesta_meta` and the Error Log and never undo the local block. Desk button "Bloquear en Meta" retries.

## 13. Accountant and legal sign-off (gate for PROD)

- [ ] The model per Company: who is Marketplace and who is Reseller. Existing non-platform Companies are moved to Reseller by patch `v1_2.empresas_existentes_reseller` (owner, 2026-12-14); check its migration report.
- [ ] Marketplace: commission CFDI template, SAT code, invoicing moment; the tracking SO is acceptable (v5 Question 3).
- [ ] Reseller: each Company's Factura de Venta / Factura de Compra rows, templates and accounts, signed by its accountant; Reseller Carta Porte and SICT duties (0.3, 11).
- [ ] 18-J return covers Marketplace trips only (10.1).
- [ ] `cobro_por_plataforma` stays 0 (10.2).
- [ ] Agent (Model B) invoice classification for the 4 % retention (v5 Question 5).
- [ ] Data loaded: regimes, person types, operating models, permits, CURP/CLABE, WhatsApp numbers.

## 14. Patches and tests

### 14.1 Patches (post_model_sync, idempotent)

Carried from v5: `v1_1.rol_operaciones`, `v1_1.default_umbral_aviso_precio` and the v5 patches. New in v6:

`v1_2.modelo_negocio_por_empresa`:
1. syncs the fixtures first (fixtures normally sync after patches), so `Company.custom_modelo_negocio` exists;
2. sets every Company with no valid model to Marketplace;
3. trips without an accepted bid take their Company's model;
4. accepted trips with `tier = Tenant` become Reseller (they already have the Company's own SO); when their Company is Marketplace they are listed in one Error Log entry for review.

`v1_2.empresas_existentes_reseller` **[v6 final]**: every Company except `company_plataforma` → Reseller; their trips without an accepted bid → Reseller (accepted trips keep their model); prints the report and comments each Company changed. Runs once per site; fresh installs skip it (no existing Companies).

`v1_2.default_horas_limite_cotizacion` (stores the Single default 24 on existing sites) and `v1_2.rol_whatsapp_bot` (the API role); both also run in `after_install`.

### 14.2 Tests (F8)

Run on a clean Frappe/ERPNext **v16** bench (Python 3.14), `bench --site test.local run-tests --app enfa_marketplace`, 2026-12-14: **36 tests, all pass** (4 in `test_cotizacion_flete.py`, 32 in `tests/`).

| Module | Cases |
|---|---|
| `test_cotizacion_flete.py` | 4.3 reference vector; risk bounds; day override. Now declares `IGNORE_TEST_RECORD_DEPENDENCIES` so it does not need ERPNext auto test records (they fail without the payments app). |
| `tests/test_plataforma_v5.py` | fee tiers; tier per Company; Marketplace acceptance (tracking SO + commission invoice, totals); Party Link once; third-party SO cannot be invoiced; price note; tracking, delivery, invoice submit and close; cancellation; consolidated trips; 18-J report; customer portal without `tarifa`; portal acceptance (no PO on Marketplace; PO + SO on Reseller); PO re-creation staff-only and Reseller-only; CF → Viaje copies price and cost. Now creates a Tipo de Unidad when the site has none. |
| `tests/test_whatsapp_api.py` **[v6 final]** | bid deadline set on opening, 0 hours = none, no bids or price changes after it, acceptance still allowed; fan-out excludes opt-out, template parameters and {{7}}, nobody invited after the deadline; auth (bot role only, HMAC, phone only from the body root); identify roles and number variants; quote → CF → Viaje, quote errors leave nothing behind; bid list without `tarifa` / commission / contact data; acceptance calls `aceptar()` and is idempotent; status visibility; net tarifa with IVA, bid update, bid errors, no fee on Reseller; pickup data for the winner only; vehicles; opt-out and back; the existing-Companies patch (25 tests) |
| `tests/test_modelo_negocio_v6.py` | field and default; tier follows the Company and is fixed at acceptance; Reseller PO + SO net with the right rates; Reseller price without estimate uses the unit margin; margin alert only on the timeline; portal never shows `tarifa` in either model; carrier sees no fee on Reseller; matrix validations; resolver specificity, priority and model filter; Reseller SI and PI take the matrix; no rule → `custom_revision_fiscal = 1`; Marketplace commission uses its rule and `comision_enfa`; fallback to the Configuracion Plataforma template; only System Manager changes `comision_enfa` |

Still PROPOSED from v5 14: Carta Porte tests (11 is not built), patch idempotence tests, CI workflow on PRs to `main`.

## 15. Questions for the team (v6 review) — answered 2026-12-14, see 0.7

1. Tenancy: one site per Reseller Company, or a shared site (9.5)?
2. Existing non-platform Companies: confirm they move to Reseller after the patch (13).
3. Marketplace tracking SO in the trip's Company, or Viaje-only tracking (v5 Question 3)?
4. How does a Reseller pay the platform: subscription, monthly commission, or both (`modalidad_cobro_tenant`)? The monthly billing job is not built.
5. Reseller documents on acceptance are drafts. Should the SO / PO be submitted on acceptance, or by staff?
6. Rename `custom_tipo_factura` value `Flete Tenant` → `Flete Reseller`?
7. A Reseller running a trip with its own trucks: in scope of this app, or outside the bid flow?
8. enfa-kapso: approve K1–K6 and the new `fecha_limite_cotizacion` field (12.2).
9. Still open from v3.1: P1-4, D6.

---

## Appendix: sources consulted (2026-12-13/14)

- [SAT, declaración informativa por plataformas tecnológicas](https://www.sat.gob.mx/declaracion/41038/presenta-tu-declaracion-informativa) and [LIVA 18-J provisions](http://omawww.sat.gob.mx/plataformastecnologicas/Paginas/PlataformasTecnologicas_Intermediacion/documentos/DisposicionesFiscales_intermediacion.pdf): reporting and IVA display duties of an intermediation platform.
- [LISR art. 113-A](https://wwwmat.sat.gob.mx/articulo/05058/articulo-113-a), [Siempre al Día, plataformas 2026](https://siemprealdia.co/mexico/fiscal/regimen-fiscal-de-plataformas-digitales/), [RSM, Paquete Económico 2026](https://rsmmx.mx/docs/RSM-Mexico-Paquete-Economico-2026.pdf): retentions if the platform collects payment.
- [LIVA art. 1o-A](https://www.sat.gob.mx/articulo/18243/articulo-1-a), [RLIVA art. 3](https://www.hacienda.gob.mx/LASHCP/MarcoJuridico/MarcoJuridicoGlobal/Reglamentos/26_reg_liva.pdf), [LISR art. 113-J](https://www.sat.gob.mx/articulo/59511/articulo-113-j), [CROL on RESICO PM](https://ayuda.crol.mx/portal/es/kb/articles/retenci%C3%B3n-del-1-25-de-isr-en-el-r%C3%A9gimen-simplificado-de-confianza-resico-6-12-2023): freight retentions in the Reseller matrix.
- [SAT Carta Porte FAQ](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/Preguntas_frecuentes_CartaPorte.pdf) and [SAT autotransporte instructions 3.0](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/Instructivo_ComplementoCartaPorte_Autotransporte_3.0.pdf): Carta Porte by operating model; code 78141501.
- [OCL Cargo on intermediaries](https://oclcargo.com/blog/intermediario-3pl-cfdi-carta-porte-retencion): industry view (not official).
- [Cámara de Diputados initiative, November 2026](http://sil.gobernacion.gob.mx/Archivos/Documentos/2026/11/asun_5190871_20261109_1794418474.pdf): proposed freight-agent registry (a bill).
- [enfa-kapso repository](https://github.com/rogerboy38/enfa-kapso) @ `ee4f038`.

These are references for the review, not tax or legal advice. The accountant's sign-off (13) decides.
