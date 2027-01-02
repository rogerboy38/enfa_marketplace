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
| Lead, Supplier, User | landing fields (`custom_origen_widget` option `Landing`, `custom_perfil_landing`, …, `custom_destacado`, the verification fields, `custom_transportista` at permlevel 1) | | section 16 and field_contract_v3 section 9 | BUILT (2026-12-24 → 26) |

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
- With any contact data it creates or updates a Lead (`custom_folio_cotizacion`, `custom_origen_widget`, `custom_transportista_slug`). A returning WhatsApp or email number keeps one Lead, which takes the newest folio (origin and carrier slug are first-touch, see 16.5).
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
  - The Lead (one per email; it takes the newest folio; origin and carrier slug are first-touch, see 16.5) is saved with a new folio before the estimate.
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

Landing pages (2026-12-24 → 2026-12-26, section 16): `v1_3.pagina_transportista_inicial` (P1: creates the missing Supplier custom fields before the fixtures sync, backfills `custom_verificacion_estado`, seeds a Pagina Transportista for every published carrier and the Landing Plataforma structure; also run by `after_install`), `v1_4.usuario_transportista_permlevel` (PR #5), `v1_4.contacto_permiso_rol_all` (PR #7), `v1_4.logo_pagina_transportista_legado` (P4), `v1_5.plataforma_inicio` (P5: services seed, `home_page = inicio` when empty or `login`, `app_name = ENFA` when empty or `Frappe`, the two contact menu rows retargeted to the profile anchors, the step-2 copy; also run by `after_install`). All idempotent; a deploy that touches the bundles also needs `bench build --production --app enfa_marketplace`.

P7 drivers (2026-12-27, section 17): `v1_6.conductores` creates the two Driver Custom Fields `custom_rfc` and `custom_apto_medico_vence` with `create_custom_fields(update=False)` (patch + `install.after_install`, like `User.custom_transportista`; not fixtures) and the Custom DocPerm rows that give System Manager (all) and Operaciones (read / write / create) Desk access to Driver, which ERPNext ships with Fleet / Delivery roles only. Idempotent. `Viaje.conductor`, `Carta Porte.conductor` and the ENFA Settings fields are DocType JSON (model sync).

### 14.2 Tests (F8)

Run on a clean Frappe/ERPNext **v16** bench (Python 3.14), `bench --site test.local run-tests --app enfa_marketplace`, 2026-12-14: **36 tests, all pass** (4 in `test_cotizacion_flete.py`, 32 in `tests/`).

| Module | Cases |
|---|---|
| `test_cotizacion_flete.py` | 4.3 reference vector; risk bounds; day override. Now declares `IGNORE_TEST_RECORD_DEPENDENCIES` so it does not need ERPNext auto test records (they fail without the payments app). |
| `tests/test_plataforma_v5.py` | fee tiers; tier per Company; Marketplace acceptance (tracking SO + commission invoice, totals); Party Link once; third-party SO cannot be invoiced; price note; tracking, delivery, invoice submit and close; cancellation; consolidated trips; 18-J report; customer portal without `tarifa`; portal acceptance (no PO on Marketplace; PO + SO on Reseller); PO re-creation staff-only and Reseller-only; CF → Viaje copies price and cost. Now creates a Tipo de Unidad when the site has none. |
| `tests/test_whatsapp_api.py` **[v6 final]** | bid deadline set on opening, 0 hours = none, no bids or price changes after it, acceptance still allowed; fan-out excludes opt-out, template parameters and {{7}}, nobody invited after the deadline; auth (bot role only, HMAC, phone only from the body root); identify roles and number variants; quote → CF → Viaje, quote errors leave nothing behind; bid list without `tarifa` / commission / contact data; acceptance calls `aceptar()` and is idempotent; status visibility; net tarifa with IVA, bid update, bid errors, no fee on Reseller; pickup data for the winner only; vehicles; opt-out and back; the existing-Companies patch (25 tests) |
| `tests/test_modelo_negocio_v6.py` | field and default; tier follows the Company and is fixed at acceptance; Reseller PO + SO net with the right rates; Reseller price without estimate uses the unit margin; margin alert only on the timeline; portal never shows `tarifa` in either model; carrier sees no fee on Reseller; matrix validations; resolver specificity, priority and model filter; Reseller SI and PI take the matrix; no rule → `custom_revision_fiscal = 1`; Marketplace commission uses its rule and `comision_enfa`; fallback to the Configuracion Plataforma template; only System Manager changes `comision_enfa` |

Landing pages (section 16.8), run on enfa-fresh (Frappe 16.17.5, Python 3.14) at every phase and at the merged head `562e63b` on 2026-12-26: **353 tests, all pass** for the whole app; `test_landing` 25, `test_landing_form` 18, `test_landing_editor` 23, `test_public_api` 14, `test_verificacion` 21, `test_inicio` 18, `test_operacion` 14, `test_install_seed` 1, plus `test_colores` (8) in plain Python (the 2026-12-26 run; superseded by the per-module counts in 16.8 at `d2fe0fe`).

P7 drivers (section 17.7): `tests/test_conductores.py` (15 cases) on enfa-fresh, migrated with the branch; the whole app suite is run at every P7 head (counts in PR #17): 376 tests, OK (skipped=1) at `1a4bc46`, whose tree is identical to the merged squash `d2fe0fe`.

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

## 16. Landing pages **[BUILT 2026-12-24 → 2026-12-28 on `feat/v5-marketplace`; PRs #3, #4, #8, #9, #10, #11, #13, #14, #15, #16, #18; drivers (P7) in section 17, PR #17]**

Public carrier pages, the lead form, the carrier's own editor with staff approval, the carrier verification and the platform home. Built from the landing spec (the section numbers quoted below, 3.x, 5.x, 7.2, 8, 9, 11, 12.x, are that spec's) in seven phases, each reviewed by Comet and approved by the owner before its merge. P1 (two migrates, PR #3), P2 (PR #4), P4 (PR #10), PR #11, P4b (PR #13) and P5 (PR #14) were also deployed and verified on TEST (enfa-test) before their merges, as the "deployed on TEST" comments of those PRs record; P2-fix (PR #8) was merged on review and served on TEST minutes later (merged 17:55 UTC Dec 25, served 17:58); P3 (PR #9) was deployed and guest-checked on TEST at `10a0df6` before its merge (merged 20:15 UTC Dec 25, served 19:28); PR #12 changed tests only and P6 (PR #15) docs and QA evidence only; P6-fixes (PR #16), the lead first-touch rule (PR #18, decision 1(b)) and P7 drivers (PR #17, section 17; its patch `v1_6.conductores` ran with `bench migrate`, as the `v1_3` to `v1_5` patches of the earlier phases had, per the Patch Log on TEST) were deployed and verified on TEST before their merges, as their PR comments record. This section records what shipped, the decisions, and what is still open for production. The QA evidence of P6 is in `docs/qa/p6_qa_report.md`; the field-level deltas are in `field_contract_v3.md` section 9.

### 16.1 What shipped (squash commits on `feat/v5-marketplace`)

| Phase | PR | Squash | Shipped |
|---|---|---|---|
| P1 data model | #3 | `60385d0` | DocTypes `Pagina Transportista` (child tables `Foto / Cliente / Testimonio / Pregunta Pagina Transportista`) and the Single `Landing Plataforma` (child tables `Menu Landing`, `Paso Landing`, `Servicio Landing`, `Mencion Medio`, `Red Social Landing`); the colour resolver `landing/colores.py` (pure Python: `#RRGGBB` only, 3-digit forms normalised, empty = ENFA default, WCAG 2.x contrast ≥ 4.5:1, button text chosen by contrast); Supplier custom fields `custom_destacado` and the seven verification fields; Lead landing fields and the `Landing` option of `custom_origen_widget`; patch `v1_3.pagina_transportista_inicial` (creates the missing custom fields before the fixtures sync, backfills `custom_verificacion_estado`, seeds a page for every published carrier and the single's structure: menu, steps, CTAs, `dominio_produccion`, minimums); `install.after_install` runs the same seed on fresh installs. Decisions recorded in PR #3: own hex regex; non-submittable page with a controller-managed `estado` and `track_changes`, no Workflow; a Single for the platform (`Configuracion Plataforma` untouched); OD-1 (a); Path A for `/landscape`; Q1 / Q10 accepted as written. |
| P2 carrier landing | #4 | `9e067d6` | `/transportista/<slug>/landing` (and `/transportista/<slug>`) rendered from the published snapshot (`contenido_publicado`), never from the draft; `?vista_previa=1` renders the draft for the owner and staff only (anyone else is sent to the public page); `/transportista/<slug>/landscape` answers 301 to `/landing` and keeps the query string (`website_redirects` with `forward_query_parameters`); sections and caps per plan (N1: Gratis has no routes section whatever `mostrar_rutas` says); colours as CSS variables; SEO: canonical on `dominio_produccion`, `noindex` on any other host, LocalBusiness JSON-LD; the read-only query seam `landing/consultas.py` (N9); the `templates/includes/landing_*.html` partials shared later with the platform home. |
| P2-fix | #8 | `7705b6e` | Sticky header fixed at every width; `landing.bundle.css` / `landing.bundle.js` built by esbuild and referenced through `bundled_asset()` (hashed names, so every deploy that touches them runs `bench build --production --app enfa_marketplace`; TEST was built without `--production` until the P6-fixes deploy, which rebuilt the ENFA bundles minified); site language `es` (System Settings, set by hand on TEST: production gate, 16.7). |
| P3 lead form | #9 | `7dc0cb9` | `templates/includes/landing_form.html` on both pages and `api.landing.registrar_contacto` (guest, POST only, 10 requests per minute per IP, 16.5); Lead creation with `custom_origen_widget = Landing`; "Soy transportista" also creates a `Solicitud Alta Manual` and alerts the staff after the commit (WhatsApp through Kapso when `ENFA Settings.aviso_alta_manual_por_whatsapp` is on; off on TEST); snapshot cache `enfa_landing` (one field per carrier) in front of `consultas.py`, cleared by the `Supplier.on_update` hook. |
| P4 editor | #10 | `cf59b8e` | "Mi página", section 9 of `/transportista/<slug>/operacion`: the draft editor over the keys of spec 3.1 (`guardar_borrador`), images (`subir_imagen` / `eliminar_imagen`: public images only, collected in `archivos_subidos`, files of the live snapshot are never deleted), `enviar_revision`; Desk buttons on Pagina Transportista for Operaciones / System Manager, only while `En revisión`: `aprobar` (builds the snapshot with the colours resolved and only the client and testimonial rows that carry `consentimiento`, N2; bumps `version_publicada`) and `rechazar` (reason). N3: `estado` and the publication fields change only through the five endpoints (`flags.transicion_permitida`); N7: `anos_experiencia` through `cint`, 0–99; OD-2 downgrade rule (16.6); patch `v1_4.logo_pagina_transportista_legado` (legacy logo values that blocked saving). |
| PR #11 | #11 | `ce85350` | WhatsApp bot: Lead → Customer conversion without Contact rights for the bot (fix after the Contact hardening of PR #7). Not a landing change; listed because the landing's leads reach the same conversion. |
| P4b verification | #13 | `071ff4b` | `verificacion.py` and the endpoints `subir_documento_verificacion` (a private File attached to `custom_constancia_fiscal` or `custom_permiso_sict_documento`; PDF, JPG or PNG recognised by signature; a PDF must open: encrypted PDFs are refused, owner-password-only PDFs are accepted), `enviar_verificacion` (owner; the four items of spec 3.8: a valid RFC in `tax_id`, the constancia, the SICT permit number and document), `verificar` / `rechazar_verificacion` (staff, only `En revisión`, with the `modified` the reviewer saw on screen), `revocar_verificacion` (staff, only `Verificado`, reason required → `Rechazado`). Supplier `validate` hook: only staff change the state; any change of the reviewed data resets it to `Sin verificar`. The public badge is derived from `custom_verificacion_estado == Verificado` (the snapshot key `insignia_verificada` was removed). File hooks: `has_permission` (a user without Desk access cannot write, delete or share a File row; only staff touch a file used by a verification, by name or by content hash), `validate` (only normal-form URLs `/files/<name>` or `/private/files/<name>`), `on_update` / `on_trash` (a privacy change, a move or a deletion of a shared file resets every carrier that uses it). Desk buttons on Supplier (`public/js/supplier.js`); portal section 10 "Verificación". |
| P5 platform home | #14 | `562e63b` | `/inicio` (`www/inicio.py`, `landing/inicio.py`): hero from the single with defaults when empty; the P3 form without slug and the profile anchors `#contacto-cliente` / `#contacto-transportista` (menu rows preselect the profile); steps; services in two blocks (`Servicio Landing`); trust block, hidden until a public, published, non-demo carrier is `Verificado`; figures computed from the data (minimums `min_transportistas` / `min_viajes` / `min_estados`, one-hour cache `enfa_inicio_cifras`, never money, demo / test records excluded: Q10); featured carriers (`custom_destacado`, at most `max_destacados`); about; clients and the success story only with consent (N10); media mentions; platform footer (`razon_social`, `domicilio_publico`, `redes`); floating WhatsApp (`whatsapp_asesor`); SEO (canonical `https://<dominio_produccion>/`, `noindex` elsewhere, Organization JSON-LD). `Website Settings.home_page = inicio` for guests (OD-1 (a)) with the hook `get_website_user_home_page` returning `me` for signed-in users (desk for System Users, portal for portal users); brand from `Website Settings.app_name` / `app_logo`; patch `v1_5.plataforma_inicio`; hero CTA contrast fix on a band without image. |
| P6 QA and docs | #15 | `df4766a` | Docs and QA evidence only, no code: this section 16 and `field_contract_v3.md` section 9, `docs/qa/p6_qa_report.md` (automated suites, 42 live checks on TEST, security checklist sign-off, Lighthouse lab runs, screenshots at 360 / 1280 px, Q6 copy status); findings F-P6-1 (mobile menu rendered open before the script runs: layout shift) and F-P6-2 (footer version label contrast) reported for the owner's decision. |
| P6 fixes | #16 | `52cae6b` | F-P6-1: below 768 px the stylesheet keeps the menu closed from the first paint (`aria-expanded`, Escape and outside click close it, a `<noscript>` style shows the list open when scripts are disabled), so the header no longer shifts (CLS 0 at 360 px with the script delayed); F-P6-2: the footer version label without `opacity: .7` (contrast ≥ 4.5:1). Deployed with `bench build --production`, so TEST has served the ENFA landing bundles minified since then. Two tests in `test_landing`. |
| Lead first-touch (decision 1(b)) | #18 | `673c720` | `public.registrar_lead` writes `custom_origen_widget`, `custom_transportista_slug` and `custom_perfil_landing` only while empty (`PRIMER_TOQUE`), so a repeat submission from the platform home never erases the carrier slug; `email_id` takes a newly provided address unless another Lead holds it, and a timestamped Comment records the replaced one (16.5, field contract 9.1). Six tests in `test_landing_form` (`TestPrimerToqueReenvios`). |
| P7 drivers | #17 | `d2fe0fe` | Section 17: ERPNext `Driver` as the record, `Viaje.conductor` / `Carta Porte.conductor`, patch `v1_6.conductores`, the /operacion section 11 "Conductores" and the driver selector of section 8, warnings and blocks, `exigir_conductor` (0 on TEST). Deployed on TEST with `bench migrate` before the merge; the landing spec's 16.6 checks C1–C5 and the review extras ran on TEST with invented data in a rolled-back transaction (PR #17 comment). |

Related security PRs of the same days, not landing features: #5 `b34f7ea` (`User.custom_transportista` at permlevel 1 with an audit row), #6 `e369dd6` (`portal.get_party` resolves the party from Portal Users only), #7 `19027e2` (role All loses create / write on Contact); #12 `a8f6ef5` (test hygiene).

### 16.2 Routes and endpoints

| Route | Who | Behaviour |
|---|---|---|
| `/` | guest | the platform home (`home_page = inicio`); a signed-in user goes to `/desk` (System User) or `/portal` (portal user), never to `/inicio` |
| `/inicio` | all | the platform home, reachable signed in too |
| `/transportista/<slug>/landing`, `/transportista/<slug>` | all | the carrier page from the published snapshot; unknown, unpublished or disabled slug → 302 `/transportista-no-encontrado` |
| `/transportista/<slug>/landing?vista_previa=1` | owner, staff | the draft with a "Vista previa: no publicada" banner; anyone else → 302 to the public page |
| `/transportista/<slug>/landscape[?query]` | all | 301 to `/landing` keeping the query |
| `/transportista/<slug>/operacion` | owner | sections 1–11 (load templates, file upload, routes and units, weekly schedule, coverage, WhatsApp for quotes, the quote widget, awarded trips, "Mi página", "Verificación", "Conductores": section 17); guest → 302 `/login?redirect-to=…`; another carrier → 403 |
| `/transportista/<slug>/admin` | owner, System Manager | carrier admin workspace, Phase 2A shell (section 18): own sidebar and header, placeholder sections, no stock portal sidebar; guest → 302 to login; another carrier → 403; System Manager → any slug; a slug no Supplier has → 404; `no_cache = 1` |
| `/cotizar-flete[?transportista=<slug>]`, `/privacidad` | all | the public quote form (12.5) and the privacy notice (12.x) the landings link to |

| Endpoint (`enfa_marketplace.api.landing`) | Method / who | Purpose |
|---|---|---|
| `registrar_contacto` | POST, guest, 10 / minute / IP | the lead form (16.5) |
| `guardar_borrador`, `subir_imagen`, `eliminar_imagen`, `enviar_revision` | POST, the page's owner (portal user of that Supplier) | the editor |
| `aprobar`, `rechazar` | POST, Operaciones / System Manager | review of a page `En revisión` |
| `subir_documento_verificacion`, `enviar_verificacion` | POST, owner | verification request |
| `verificar`, `rechazar_verificacion`, `revocar_verificacion` | POST, Operaciones / System Manager | verification review and revocation |
| `enfa_marketplace.api.public.get_transportista_publico` | GET, guest | the public data of a carrier (12.3): no private fields, no `insignia_verificada` |

### 16.3 Data model

- **`Pagina Transportista`** (one per Supplier; permissions: System Manager all, Operaciones read / write / create; the carrier never holds a DocType permission and edits only through the endpoints): `supplier`, `estado` (`Borrador` → `En revisión` → `Publicada` | `Rechazada`; a later draft save returns the row to `Borrador` while the published snapshot stays live), `motivo_rechazo`; draft fields `titulo_hero` (80), `subtitulo_hero` (200), `imagen_hero`, `logo`, `quienes_somos` (1500), `anos_experiencia`, `color_primario / secundario / fondo / texto`, `mostrar_unidades / cobertura / rutas / horario`, `galeria`, `clientes`, `testimonios`, `preguntas`; publication fields `contenido_publicado` (JSON snapshot built by `aprobar`), `version_publicada`, `publicado_en`, `publicado_por`, `enviado_en`; `archivos_subidos` (the editor's uploads, for cleanup).
- **`Landing Plataforma`** (Single; System Manager, Operaciones, Website Manager): colours, `titulo_hero`, `subtitulo_hero`, `imagen_hero`, `cta_primario_texto`, `cta_secundario_texto`, `quienes_somos`, `menu`, `pasos`, `servicios`, `clientes`, the success story (`caso_exito_*` with `caso_exito_consentimiento`), `menciones`, `whatsapp_asesor`, `invitacion_transportista`, `dominio_produccion`, `max_destacados`, `confianza_titulo`, `confianza_texto`, `mostrar_cifras`, `min_transportistas`, `min_viajes`, `min_estados`, `razon_social`, `domicilio_publico`, `redes`. Empty text fields fall back to defaults in code (hero, trust) or hide their section (about, success story, clients, media, legal footer, floating WhatsApp): see the Q6 status in the QA report.
- **Supplier**: the public-page fields of 12.3 / 12.4 (`custom_slug`, `custom_plan`, `custom_public_enabled`, `custom_descripcion_publica`, `custom_logo`, `custom_color`, `custom_whatsapp_publico`, `custom_horario`, `custom_cobertura`, …) plus the landing additions `custom_destacado` and the verification fields (`custom_constancia_fiscal`, `custom_permiso_sict_numero`, `custom_permiso_sict_documento`, `custom_verificacion_estado`, `custom_verificacion_motivo`, `custom_verificado_por`, `custom_verificado_en`). Private and never rendered: `custom_whatsapp`, `custom_clabe`, `custom_curp`, `tax_id`, the verification documents, `Ruta Transportista.tarifa_base` and `notas`, vehicle plates.
- **Lead**: `custom_origen_widget` gains the option `Landing`; `custom_perfil_landing`, `custom_cargas_4_semanas`, `custom_aviso_aceptado`, `custom_aviso_aceptado_en`, `custom_utm_original`. Field-level details, and which of these are fixtures and which a patch creates, in `field_contract_v3.md` section 9.

Plan caps (`PLAN_LIMITS` in the Pagina Transportista controller, spec 3.5):

| Plan | Photos | Client logos | Testimonials | FAQ | Routes section |
|---|---|---|---|---|---|
| Gratis | 3 | 0 | 0 | no | no (N1) |
| Pro | 12 | 8 | 6 | no | yes |
| Premium | 24 | 16 | 12 | yes | yes |

### 16.4 Security rules (landing spec 11)

1. **Private data never reaches public HTML, the public API or the snapshot**: the renderers read only the snapshot and the public Supplier fields; the private fields listed in 16.3 are not in any context (`test_sin_fuga_de_datos_privados`, `test_f6_sin_fugas_en_inicio`, `test_invitado_sin_datos_personales`, `test_whatsapp_publico_oculta_el_privado`, `test_documentos_privados_nunca_publicos`).
2. **Only the published snapshot is public**: the draft is rendered only with `?vista_previa=1` for the owner or staff; another carrier or a guest never sees it (`test_publico_muestra_snapshot_no_el_borrador`, `test_vista_previa_solo_dueno_o_staff`, `test_f2_otro_transportista_no_ve_el_borrador`, `test_f2_borrador_no_quita_al_transportista`).
3. **Everything the carrier or the owner types is escaped**: Jinja is used with explicit `| e` (Frappe's environment has no autoescape); JSON-LD is pre-escaped (`test_xss_escapado`, `test_escapa_datos_del_transportista`, `test_quienes_somos_formulario_y_autoescape`, `test_formulario_con_campos_ocultos_escapados`).
4. **Colours are hex only, images are public files only**: `colores.resolver` refuses anything that is not `#RRGGBB` / `#RGB` or fails the contrast; `imagen_publica` accepts only `/files/…` URLs (external URLs, private files, path tricks and control characters are dropped) and is applied at save (`_validar_imagenes`), at render (`_imagen_landing`) and in the public API (`_imagen_publica`) (`test_colores`, `test_colores_como_variables_css`, `test_f5_snapshot_con_colores_resueltos`, `test_f3_solo_imagenes_publicas`, `test_n2_n3_guardas_de_estado_e_imagenes`).
5. **Owner checks on every portal endpoint**: the Supplier comes from the session's Portal User row (PR #6), the slug must match it, staff endpoints check the roles; File rows used by a verification are protected by the `has_permission` hook (`test_permisos_de_los_endpoints`, `test_invitado_y_otro_transportista`, `test_verificar_y_rechazar_solo_staff`, `test_portal_y_desk`, `test_f3_archivos_de_verificacion_protegidos`, `test_f3_segundo_transportista`).
6. **The guest POST is rate limited and bots get nothing**: 10 requests per minute per IP (`test_limite_por_ip_429` in `test_landing_form.py`); honeypot, sub-3-second submits and blocked numbers receive the normal success answer and store nothing (`test_trampas_y_bloqueados_misma_respuesta_sin_registro`); validation errors are 400 with the same shape (`test_validaciones_400`, `test_sin_aviso_publicado_503`); the method is open to guests and accepts POST only (`test_metodo_publico_solo_post`).
7. **Consent rows only**: client logos and testimonials enter the snapshot only with `consentimiento = 1`; the platform home shows client logos and the success story only with consent (`test_consentimiento_en_el_snapshot`, `test_clientes_consentimiento_y_caso_exito`).
8. **CSRF**: Frappe skips the token for a guest session and requires it (form field `csrf_token` or header `X-Frappe-CSRF-Token`) for a signed-in visitor; the form carries both paths (`test_csrf_ambos_casos`).

### 16.5 Lead form contract (`registrar_contacto`)

Fields: `perfil` (`Necesito transporte` / `Soy transportista`), `pais` + `whatsapp` (E.164 through `normalizar_whatsapp`), `nombre`, `correo` (format, disposable domains, MX), `cargas` (`1` / `2-10` / `11-30` / `Más de 30`), `acepto_aviso`, `slug` (the carrier page it was sent from: the answer returns there and the Lead's `custom_transportista_slug` records it), the four `utm_*`, `ref`, the honeypot `sitio_web` and the render time `t0`. Validation order: honeypot or a submit faster than 3 s → success with nothing stored; `t0` missing → 400 asking to reload; profile; phone (400); e-mail (400); a published `Aviso Privacidad` (none → 503) and the consent (400); blocked number → success with nothing stored. Then the Lead: a returning visitor is matched by WhatsApp (`mobile_no`), else by e-mail, and keeps one Lead. **Repeat submission on an existing Lead (owner decision 1 = (b), decided in instructions-26122618; `public.registrar_lead`)**: attribution is first-touch — `custom_origen_widget`, `custom_transportista_slug` and `custom_perfil_landing` are written only while empty, like the four `utm_*` fields, and `custom_utm_original` merges key by key with the stored keys winning; a submission from the platform home (no slug) never erases the carrier slug. The consent evidence (`custom_aviso_aceptado`, `custom_aviso_aceptado_en` with the new timestamp) and the current need (`custom_cargas_4_semanas`, when the submission carries one) update to the latest; `email_id` takes a newly provided address unless another Lead already holds it; a timestamped Comment records the replaced address; the name is not changed; `custom_folio_cotizacion` is never blanked; a known e-mail arriving with another WhatsApp keeps its stored numbers and gets the new one as a timestamped Comment, and a Lead without any number takes the one received. The same first touch applies to the quote forms and the widget, which share `registrar_lead` (their folio still moves to the newest). UTM rules: `utm_source` / `utm_medium` / `utm_campaign` are Links written only when the master record exists (no matching source → UTM Source `Landing ENFA`); `utm_content` is plain Data kept to 140 characters; the raw values (80 characters each for `utm_source` / `utm_medium` / `utm_campaign` / `ref`, 140 for `utm_content`) go to `custom_utm_original`. For carriers the `Solicitud Alta Manual` and the staff alert after the commit. The answer is `{ok, mensaje, whatsapp_url}` for `fetch()` (Accept JSON or `X-Requested-With`) and a rendered page for a plain form POST.

### 16.6 Decisions

- **OD-1 (a)** — `Website Settings.home_page` is not touched by P1 or P2; P5's patch sets it to `inicio` only when it is empty or `login`, and the hook `get_website_user_home_page` keeps signed-in users on `me`, so the login redirect did not change (desk / portal).
- **OD-2 (spec 3.5, downgrade)** — plan caps apply to new rows: rows that already exist on the saved page stay (matched by their row `name`), only rows beyond the cap are refused with a message; approval keeps the existing rows in the snapshot and the public page renders at most the current plan's cap.
- **Q1 / Q10** — accepted as written in P1 (PR #3, decision 6). Q10 is the demo exclusion: carriers whose slug is `transportes-demo` or whose name, docname or slug contains the whole word `demo` or `test` are excluded from the figures and the trust block (real names such as "Demoliciones …" are not). Q1 of P2-fix (owner: option a) fixed the header and the cache busting inside the app (PR #8).
- **Q6 (copy)** — open: the owner supplies the platform texts (about, trust, success story, legal footer, hero) and confirms step 2; the code hides what is empty and never invents copy. Status list in the QA report.
- **N1** Gratis has no routes section · **N2** consent rows only · **N3** state fields only through the endpoints · **N7** `cint` on years · **N9** `consultas.py` as the read-only seam · **N10** platform clients and success story with consent · **N12** `System Settings.only_allow_system_managers_to_upload_public_files` stays 0 (the editor's image uploads are public files by a portal user).

### 16.7 Open items before launch (follow-ups and production gates)

The one list of what is open after P7, consolidated on 2026-12-28 from Comet's post-P7 audit, the review notes of PRs #3–#18 and sections 16 / 17. `[x]` marks items done and kept for the record; "owner" marks decisions. Nothing here changes code. Updated on 2026-12-30 with Comet's review of PR #19: two corrections (the migrate phrase of the section intro, the 360 px entry), the Operaciones attachment note, the legal-review wording, the release path to main and the notes carried from that review. Updated on 2027-01-01 with Comet's review of PR #24: the PETROIntelligence authorisation item (Launch configuration); the review fixes themselves are in 22.7. Updated on 2027-01-02 (2E, instructions-27010108) with the ticket on a trip closed without a delivery date; the 2E build itself is section 23. Comet's review of PR #25 (2027-01-02, instructions-27010201) added no item: its two notes were folded into the review-fix commit (23.10).

**Legal and privacy**

- [x] **Privacy notice** (the P7 Aviso gate of 17.5, closed on TEST on 2026-12-28): the published Aviso Privacidad is now the "Aviso de Privacidad Integral — Kordinia / ENFA Marketplace" (the text the owner supplied in instructions-26122802; no legal review of it is on record; the staff account replaced the content of the single published record in the Desk, `version` field 1.1). Section 1 names the responsible party (Medizone SA de CV) and its address; section 2 lists the data, the drivers' included (name, phone, licence number, expiry and category, RFC, medical-fitness expiry date) and says that neither the medical document nor the licence document is stored; section 5 gives the ARCO means (an e-mail address and the postal address); section 12 the contact. The lead form's required checkbox links to /privacidad and `registrar_contacto` stores that record in `custom_aviso_aceptado` (the resolver `_aviso_publicado` and the page template pick the same record: published, latest `vigente_desde`). LFPDPPP article 15 asks for the identity and address of the responsible party and the ARCO means: present.
- [ ] **Privacy notice follow-ups** (owner): (a) the record's `version` field reads 1.1 while its text says "Versión: 1.0 · última actualización 28 de diciembre de 2026", and `vigente_desde` is still 2026-12-17, so the page foot prints "Versión 1.1 · vigente desde 2026-12-17": align both with the approved version and date; (b) the first two sentences of the previous notice remain as the intro above the new title: remove them; (c) `patches/v1_2/pagina_privacidad.py`, also run by `install.after_install`, still publishes the previous text (`aviso_privacidad_v1.html`, version 1.0) on any site without a published notice, that is on every fresh install, production included (the lab sites enfa-fresh and enfa-f1 carry it); it never overwrites an existing published notice or the Web Page. Recommendation: ship the approved text in the patch and the installer, or a placeholder with `publicado = 0`, which makes the lead form answer 503 until the staff publish; no change to the patch without the owner's approval; (d) the public quote form page `/cotizar-flete` carries no privacy link or consent checkbox (the landing form and the widget do); (e) owner and lawyer items from Comet's review of PR #19 (2026-12-30), not docs edits to the notice: the postal code printed in sections 1 and 12 reads 72158, twice (Querétaro codes start with 76, so 76158 is the likely value: verify); the drivers' data want the drivers' express consent (Comet cites LFPDPPP article 8; the notice itself calls the medical-fitness expiry sensitive data); section 6 (transfers) names hosting, the WhatsApp messaging providers and the authorities but not the carriers who receive a lead's contact data; and a future version should be a new Aviso Privacidad record rather than an edit of the single published one, so that `custom_aviso_aceptado` keeps pointing at the text each lead accepted.

**Launch configuration (production host)**

- [ ] **Real SAT certificate and SICT permit** (owner supplies a real RFC, constancia and permit): the verification flow is covered only with synthetic PDFs (P4b tests and the QA report); run one real case on TEST before launch.
- [ ] **Q6 copy** (16.6) and the brand assets: `Website Settings.app_logo`, `Landing Plataforma.imagen_hero`, `razon_social`, `domicilio_publico`, `redes`, `whatsapp_asesor` (the home promises an advisor on WhatsApp, so the advisor number must exist at launch); approval of the design screenshots in `docs/qa/p6/`.
- [ ] `Landing Plataforma.dominio_produccion` must equal the production host: only that host is indexable and canonical; every other host (TEST, previews) is `noindex`.
- [ ] `System Settings.language = es` on production (set by hand on TEST in P2-fix; no patch sets it).
- [ ] **Operaciones role**: production needs at least one enabled user with the role before launch: the manual sign-up alerts (`Solicitud Alta Manual`), the page approvals (`aprobar` / `rechazar`) and the verifications (`verificar` / `rechazar_verificacion` / `revocar_verificacion`) are for Operaciones or System Manager only (TEST had no such user until 2026-12-23). The Desk buttons only hide themselves by role; the server checks the role on every call.
- [ ] **Operaciones cannot attach files to a Supplier from the Desk** (Comet's P4b note, relayed by the owner in instructions-26123004 and verified against the code on 2026-12-30): the Operaciones role holds `read` only on Supplier (`patches/v1_1/rol_operaciones.py:14`; the Custom DocPerm on TEST agrees), and the Desk attach button and the upload endpoint go through `frappe.handler.upload_file`, which checks `write` on the target document before any ENFA hook runs (`frappe/handler.py:164–165`, `check_write_permission` :210–224), so an Operaciones-only user can review the verification documents but cannot attach, replace or remove a file on a Supplier from the Desk; the carrier uploads through the landing endpoints and System Manager through the Desk. A direct File insert through the Document or REST API is not blocked, because a new File's owner is the inserting user (`frappe/core/doctype/file/file.py:950–951`), which is what the P4b re-review 4 test shows (`test_nombres_con_espacios_siguen_funcionando`: Operaciones inserts `Contrato firmado.pdf` attached to the Supplier and it saves); the ENFA File hook lets staff through either way (`verificacion.permiso_archivo`). Decide: grant Operaciones `write` on Supplier (that unlocks every Supplier field for the role) or keep uploads with the carrier and System Manager and say so in the staff guide.
- [ ] Kapso: `ENFA Settings.aviso_alta_manual_por_whatsapp` is off on TEST; decide for production. `bloqueo_meta_habilitado` stays 0. `exigir_conductor` stays 0 until the Kapso workflow reply for `conductor_requerido` exists (17.5).
- [ ] **PETROIntelligence embed authorisation** (origin: PR #24 review, 2027-01-01; owner): write to contacto@petrointelligence.com to authorise `enfa-test.ngrok.io` and the production domain as embedding origins of the national-average widget, confirm that the price service authorises by referrer and whether a bot check blocks framed loads. Measured from VM3 on 2027-01-01 (headless Chromium): the widget's page answers 200 wherever it loads, but its price request (`consulta_precios.php`) answers 403 whenever the page is framed, with no referrer and with an unauthorised one alike, while a top-level load answers 200 with the prices; plain Apache, no bot challenge seen. Until the answer `inicio.PETRO_IFRAME_HABILITADO` stays `False` and the Inicio block shows the "Abrir en PETROIntelligence" link only (22.1, 22.7); after it, flip the flag (the iframe then sends our origin as referrer, `referrerpolicy="strict-origin-when-cross-origin"`) and check the prices in a browser on TEST before the production deploy.
- [ ] **Trip closed without a delivery date** (2E check, instructions-27010108, 2027-01-02; ticket): on TEST 0 Cerrado trips and 13 Entregado trips, all with `fecha_entrega` (read-only count); the model sets `fecha_entrega` on the Entregado transition (`Viaje.validate`) and `fecha_cierre` on Cerrado (`validate_cierre`), so only a trip taken to Cerrado in the Desk without passing through Entregado would lack it, and its fixed costs would then fall back to km or stay unprorated (the Inicio row says why, 22.7). Ticket: a guard in `Viaje.validate_cierre` that fills or requires `fecha_entrega` on the Cerrado transition (owner's call); not 2E code (23.5).
- [ ] **Supplier logo production read** (P4, patch `v1_4.logo_pagina_transportista_legado`): before the P4 migrate on production, run the read-only list of Suppliers whose logo is not a `/files/` path (TEST had one Supplier and no logo, so the patch was exercised only by tests).
- [ ] **Portal File API note** (P4b F3, to announce at deploy): portal users (no Desk access) can no longer change, delete or share File rows through the standard File API; they manage their images and documents only through the landing endpoints.

**Deploy and performance**

- [ ] Deploy order for any commit that touches the bundles: backup → checkout → `bench build --production --app enfa_marketplace` (minified bundles; since the P6-fixes deploy TEST serves the ENFA landing bundles minified, while Frappe's own web bundle there is still the unminified development build: the full production build belongs to the production host) → `bench migrate` (patches `v1_3` … `v1_6`, idempotent) → `clear-cache` → restart → confirm that nginx serves the assets compressed (gzip / brotli) → verify.
- [ ] Performance and visual stability on the production host: the P6 lab run on VM3 (TEST dev server: unminified bundles, no compression, ~3.8 MB per page by VM3's own measurement) scores accessibility 96–100, best practices 100, SEO 100, and mobile performance 23 / 40 with the menu as shipped. Comet's lab, mobile medians (home / landing): 67 / 63 minified without compression, menu as shipped; 83 / 81 minified and compressed, menu as shipped; 98 / 96 minified and compressed, menu closed by default. Comet's builds weigh ~2.4 MB minified and ~0.58 MB compressed; Comet never scored an unminified build. Compression alone does not reach 85 (83 / 81): the menu fix (F-P6-1 in the QA report) is what passes it. The menu fix is merged and served on TEST (PR #16, `52cae6b`: CLS 0 at 360 px with the script delayed); production still needs `bench build --production` and compression on; the Frappe bundle weight itself is a separate follow-up.
- [ ] **`after_migrate` clear-cache** (PR #7 note): run `bench clear-cache` after every migrate until an `after_migrate` hook clears the caches (a patch phase that loads a DocType meta caches it without the Custom DocPerm rows written later in the same migrate).
- [x] P7 drivers merged (PR #17, `d2fe0fe`, section 17) after a deploy on TEST with `bench migrate` (patch `v1_6.conductores`, Patch Log row written); `exigir_conductor` is 0 on TEST.
- [ ] **Release path to main**: production ships from the draft PR #2 (`feat/v5-marketplace` → `main`; 254 files, +33,525 / −255 at `d2fe0fe`; `main` is still `27d29a8`). Every feature or docs PR, this one included, merges into `feat/v5-marketplace` first (squash pinned to the reviewed head; never into `main` directly); PR #2 merges only with Comet's PASS and the owner's word, once the launch configuration above is done and the production host has run the deploy order (`bench build --production`, `bench migrate`, clear-cache, restart).

**Landing and portal (code tickets)**

- [ ] **Landing script fails to load → the mobile menu cannot be opened**: below 768 px the stylesheet keeps the menu closed from the first paint (P6-fixes) and `landing.bundle.js` opens it; the `<noscript>` fallback shows the list only when scripts are disabled, so a script that is blocked or fails to load leaves the toggle dead. Options: a CSS-only toggle (`:checked` on a hidden input) or showing the list when the script has not run after a short delay.
- [ ] **No test checks image `alt` text** (QA report, section 2): neither page carries an `<img>` on TEST data, so the two `*_images_have_alt` live checks proved nothing; add a render with a gallery image, a client logo and a hero image that asserts their `alt`.
- [ ] **A malformed `enviado_en` gives a 500**: `api.landing.aprobar(name, enviado_en)` (Operaciones / System Manager) hands the value to `get_datetime`, which raises `ParserError` for a string such as `garbage`, an unhandled exception (500) instead of a 400 `DatosInvalidos`; the Desk button always sends a valid stamp, so only a hand-made call reaches it.
- [ ] **Crafted-URL 500**: the dev server on TEST, and the nginx path in front of it, answer 500 for any missing `/files/<name>` path, random names included (PR #10 note; checked again on 2026-12-28), pre-existing Frappe behaviour rather than a landing change. Confirm the production answer (404 expected) and the Error Log noise such requests create while `developer_mode` is on.
- [ ] **/operacion overflows at 360 px** (Comet's audit, located by Comet's review of PR #19 on 2026-12-30; not yet measured on VM3): the overflow comes from section 7, the two embed-code blocks (`.op-code` inside `.op-share-grid`, operacion.html:41–45 and :166–181). Each `<pre>` scrolls on its own (`overflow-x: auto`, :43), but its grid item keeps the default `min-width: auto`, so the longest line of the code (the iframe `src` URL) sets the column width and the grid, not the `<pre>`, overflows a 360 px screen. Fix: `min-width: 0` on the grid items (or `grid-template-columns: minmax(0, 1fr)`), then measure at 360 px. The tables of sections 8 and 11 already sit in `.op-scroll` containers (`overflow-x: auto`, :23; :202 and :280) and need nothing.
- [ ] **Legend font-size**: `.lp-form__legend` ("Selecciona tu perfil") sets weight and margin but no size, so it takes Frappe's Bootstrap rule `legend { font-size: 1.5rem }` and renders larger than the labels; set the label's size explicitly.
- [ ] **Derived-colour check** (P2 review F5): surfaces, borders and muted text are derived from `--bg` / `--ink` with `color-mix`; the test proves ≥ 4.5:1 only for `#FFFFFF` on `#111111` and for the light default, and the server-side resolver (`landing/colores.py`) checks the three declared colours, not the derived shades. Decide whether the resolver should bound the derived shades for arbitrary palettes.
- [ ] **`sitemap.xml`** lists only `/about`, `/contact` and `/privacidad`, on the request host (with `:8002` on TEST; checked 2026-12-28): no landing pages, no `/inicio`, and `/about` and `/contact` are Frappe's stock pages. Fix: a sitemap that lists `/inicio`, `/cotizar-flete`, `/privacidad` and the published carrier landings on `dominio_produccion`, and either content or `noindex` for the two stock pages.
- [ ] **Website users can insert File rows through the Document / REST API** (older than PR #21; recorded on 2026-12-31 while fixing PR #21, instructions-26123010): `frappe.client.insert` of a File by any signed-in user passes Frappe's check because the inserting user is the File's owner (`frappe/core/doctype/file/file.py`, `has_permission`), and the ENFA hook `verificacion.permiso_archivo` lets `create` through on purpose (web-form uploads need it); `frappe.handler.upload_file` is refused for documents the user cannot write (16.7 Operaciones item and 19.4). A carrier can thus attach a stray File, public or private (`is_private` is the inserting user's choice, and a public one is world-readable under `/files/`), to any document by name (storage and clutter; nothing of the document is read: reads of a private File still follow the attached document's permission) and the closing flow ignores such a File (no `Documento Viaje` row). Options: deny `create` in the hook for users without Desk access when the File is attached to a document they cannot write (audit every web-form upload path first), or a cleanup job. Tripwire: `test_file_api_sigue_cerrada_al_transportista` asserts today's behaviour and fails the day the gap is closed; update 19.4 and this item then.

**Leads and contacts (data rules)**

- [ ] **Anyone who knows a Lead's phone can replace its e-mail through the form**: the form matches the Lead by WhatsApp number and a different e-mail replaces the stored one (recorded by a timestamped Comment since PR #18, not prevented; 16.5). Owner: decide whether a replacement needs a confirmation (e-mail or WhatsApp) or a staff review.
- [ ] **WhatsApp bid reply echoes the carrier's own tarifa while the fee is hidden** (`api/whatsapp.py` `registrar_cotizacion`; note, no change; owner, 2C instructions-27010101): the reply repeats the tarifa the carrier just submitted (and its fee only when `mostrar_comision_transportista` is on), which is no disclosure; no carrier-facing page shows the tarifa while it is hidden (Option A, 20.5 / 21). The Option A comment of `portal.comision_para_tarifa` says so. Keep the echo.
- [ ] **WhatsApp exception to decision 1(b)**: `api/whatsapp.py` `registrar_lead_folio` (lines 1324–1336 at `d2fe0fe`) still writes `custom_origen_widget` and `custom_transportista_slug` from the folio's quote onto an existing Lead, so a WhatsApp follow-up on a quote can undo the landing's first touch. Ticket: apply the first-touch rule to the WhatsApp path, or document the exception in 16.5 and field contract 9.1. Risk noted by Comet (review of PR #19): `public.registrar_lead` finds the existing Lead only by the exact `mobile_no`, else by `email_id` (`api/public.py:425–428`), while the bot matches every stored variant of the number on `mobile_no` or `whatsapp_no` (`variantes_telefono`, `api/whatsapp.py:1330–1332`); a blind swap to `registrar_lead` could miss the bot's match and create a second Lead (ERPNext refuses only a duplicate e-mail). Keep the bot's lookup and write `custom_origen_widget` and `custom_transportista_slug` only when empty inside `registrar_lead_folio`, or extend `registrar_lead`'s lookup to the variants and `whatsapp_no` before any swap.
- [ ] **E-mail case**: the landing form lower-cases `correo`, but `public.registrar_lead` compares the received address with the stored one case-sensitively (`email != anterior`) while the database match is case-insensitive, so an address that differs only in case is written as a replacement and gets the Comment; the quote forms and the bot do not lower-case at all. Normalise to lower case on every path.
- [ ] **Non-Latin digits**: `E164` (`^\+[1-9]\d{7,14}$`, Unicode `\d`) accepts Arabic-Indic and other Unicode digits and `normalizar_whatsapp` keeps them, so such a number is stored as typed and never matches the bot's Latin-digit lookups (checked 2026-12-28 on TEST, read-only). Fix: `re.ASCII` on the phone regexes or a digit translation before validation.
- [ ] **Desk-made Leads default to origin Widget**: the Custom Field `Lead.custom_origen_widget` (Select Widget / WhatsApp / Portal / Landing) carries `default = Widget` in `fixtures/custom_field.json`, so a Lead created in the Desk, or by any path that does not set the field, is attributed to the widget. Fix: no default, plus a reporting rule for the empty value.
- [ ] **"Landing ENFA" as first source**: a Lead created from a landing without UTMs gets UTM Source `Landing ENFA` and, the source being first-touch (P3 2b), a later visit with real UTMs cannot replace it; `custom_utm_original` keeps the raw values. Owner: confirm that this is the wanted attribution.
- [ ] **Contact phone-edit verification** (PR #7 note): the bot resolves a party from the phone on its Contact, and a phone edited on a Contact is trusted without re-verification (role All lost create / write on Contact in PR #7, so today only staff and the bot write Contacts). Decide the rule before carriers or customers can edit their own Contact again.
- [ ] **`api/whatsapp.py` `_usuario_transportista` (lines 908–925) has no role check** (PR #5 / PR #7 note): it resolves the carrier of an enabled User whose mobile or phone matches and whose `custom_transportista` is set, without requiring the Transportista Admin role; since PR #5 the field is at permlevel 1 (staff only), which closes the self-service path. Add the role check anyway.
- [ ] **first_name / last_name note** (PR #11 / #12, Comet): the Lead → Customer conversion copies `mobile_no` and `email_id` to the Contact and does not copy `first_name` / `last_name` when the Contact's name differs from the Lead's; quoting is unaffected. Documented, not changed.
- [x] **TEST Contacts of the PR #6 / PR #7 audits** (counts only): 3 Contacts created by ordinary users carry 4 links to a Customer or Supplier whose owner is not a Portal User of that party, plus the PR #6 pair. Reviewed by the owner on 2026-12-25 (instructions-26122505 / 26122507): one Portal User row added (E1) and the bot-created Contacts kept with their links (E2–E6). **E4**, a bot Contact linked to the demo carrier's Supplier, was kept: unlink it if the demo carrier is retired.

**Drivers (P7)**

- [ ] **Unticked-category dates** (17.3): unticking a licence category in the portal form removes its row with its dates on save, and the form says so. Documented, not changed; a keep-the-dates variant is possible if carriers ask for it.
- [ ] **Permit type is self-declared** (P4b note): `tipo_permiso` is what the carrier declares (SICT by default; Estatal / Local refused); there is no SICT registry to check numbers against. The staff review is the control.
- [ ] **PDF restrictions** (P4b): encrypted PDFs are refused, PDFs with only an owner password (print / copy restrictions) are accepted, and a PDF must open. Owner: confirm the rule before the real SAT certificate run.
- [ ] **Grace window** (`Supplier.custom_widget_grace_until`, 12.7): the Free window only gates the widget and the portal banner; it is not wired to billing or plans. Owner: decide the rule for carriers whose window has expired at launch.

**Housekeeping**

- [ ] **Branch cleanup** (owner's call; the repo keeps branches on merge): the source branches of the merged PRs #3–#18 still exist on origin (`feat/landing-transportista`, `feat/landing-carrier`, `feat/user-transportista-permlevel`, `feat/portal-get-party-hardening`, `feat/contact-all-permission`, `feat/landing-p2-fix`, `feat/landing-p3`, `feat/landing-p4`, `feat/whatsapp-contact-write`, `feat/test-hygiene`, `feat/landing-p4b`, `feat/landing-p5`, `feat/landing-p6`, `feat/landing-p6-fixes`, `feat/conductores`, `feat/lead-first-touch`), with the VM3 worktrees that point at them.
- [ ] **Supplier rename** (P4b observation): renaming a Supplier leaves its `Pagina Transportista` under the old name (P1 names the page after the Supplier; `rename_doc` updates the page's `supplier` link but not the page's name), so the public page answers 302 afterwards. Ticket: rename the page with the Supplier, or key it by slug.
- [ ] **TEST orphan purge**: the orphan rows of the 26122510 audit wait for the owner's run on VM3 (`p4b7_run_purge.sh`), with the exclusions of instructions-26122606.
- [ ] **`enfa-f1`**: the disposable fresh-install site on VM3 (local MariaDB) stays until the owner says to drop it.
- [x] **Bid form and the carrier slug** (2B-2, 20.6; closed in code by 2C, instructions-27010101, section 21.4: the folder script `web_form/cotizar_viaje/cotizar_viaje.js`, which Frappe appends to the form's page at render time, passes `?slug=` to the option endpoints and the fee preview and returns to `/viajes-abiertos?slug=…` after the bid, with no Web Form JSON change, so the statement below that the fix needed a re-import was wrong; TEST confirmation at the 2C deploy). Before 2C: the Cotizar Viaje web form's client script (a synced Web Form document) does not pass `?slug=` to its option endpoints; the server places a multi-carrier bid by the chosen vehicle instead and the endpoints already accept `slug`. Passing the slug from the form needs the Web Form JSON changed and re-imported by `bench migrate`; owner's call. The owner accepted the vehicle-based bid (instructions-26123103). Open for 2C: after a bid the form's `success_url` (`/viajes-abiertos`, part of the same Web Form document) returns a user with several carriers without the slug, so the page answers 403 until the carrier adds `?slug=` by hand; the fix is the Web Form change above or a remembered carrier (a carrier selector UI is the ticket of section 19), neither small nor ruled.

### 16.8 Tests

Landing modules (`enfa_marketplace/tests/`) at the merged head `d2fe0fe`: `test_landing` 27 (25 + the two P6-fixes tests), `test_landing_form` 24 (18 + the six first-touch tests of PR #18), `test_landing_editor` 23, `test_public_api` 14, `test_verificacion` 21, `test_inicio` 18, `test_operacion` 14, `test_install_seed` 1 (142 Frappe tests) plus `test_colores` (8, plain Python: `python3 enfa_marketplace/tests/test_colores.py`): 150 in all, not counting the 15 driver tests of `test_conductores` (17.7). The whole app suite on enfa-fresh: 376 tests, OK (skipped=1) at `1a4bc46`, whose tree is identical to the squash `d2fe0fe`; 353 at `562e63b` (P5). The suite header and exit of each run are in the PR comments.

## 17. Drivers (P7) **[BUILT 2026-12-27 on `feat/conductores`, PR #17; MERGED 2026-12-28 as `d2fe0fe` on `feat/v5-marketplace` after a deploy with `bench migrate` on TEST; landing spec 16; decision D8]**

ERPNext's standard `Driver` is the record: a carrier owns its drivers through `Driver.transporter` (Supplier), and an owner-operator (hombre-camión) registers himself as a driver of his own Supplier. No driver login in this version: the carrier manages its drivers from `/transportista/<slug>/operacion` ("11. Conductores") and assigns one per awarded trip ("8. Viajes adjudicados"). Review round (instructions-26122623, F1–F5 and notes) folded in below.

### 17.1 Data model

- **Driver** (ERPNext): `full_name`, `status` Active / Suspended / Left (shown in Spanish as Activo / Suspendido / Baja), `transporter`, `cell_number`, `license_number`, `issuing_date`, `expiry_date`, child `Driving License Category` (`class`, `description`, `issuing_date`, `expiry_date`). Two Custom Fields by patch `v1_6.conductores` (also `install.after_install`; not fixtures): `custom_rfc` (Data 13, after `cell_number`) and `custom_apto_medico_vence` (Date, after `expiry_date`): the EXPIRY DATE of the medical fitness only; the medical document is health data and is never stored. Custom DocPerm: System Manager all, Operaciones read / write / create; a carrier never holds a DocType permission (the portal endpoints check the owner and write with `ignore_permissions`).
- **`Viaje.conductor`** and **`Carta Porte.conductor`**: Link Driver, optional (DocType JSON, after `vehiculo`).
- **ENFA Settings**: `exigir_conductor` (Check, default 0) and `exigir_conductor_desde` (Datetime, read-only; stamped by the controller when the check is switched on, cleared when it is switched off, so a later switch-on opens a new window).

### 17.2 Rules (landing spec 16.4)

- **Assignment** (`conductores.validar_asignacion`; run when `Viaje.conductor` changes, from the portal endpoint and from a Desk save): the driver must belong to the trip's awarded carrier and be Active; the licence and the medical fitness must be dated and current; an expired licence category blocks too, even when the licence's own date is valid (review note); a date within 30 days only warns (`avisos` in the endpoint's answer). On the portal endpoint, "not yours" and "does not exist" share one generic text without the driver's name, because Driver ids are sequential (review F3); on a Desk save a foreign existing driver gets the same generic text, while a non-existent id gets Frappe's own link message, which only repeats the id the staff typed. A cancelled trip takes no driver through the endpoint (review note). Older trips keep saving without a driver, and a driver whose dates expired after the assignment does not stop the trip from saving: only a change of driver is checked.
- **Carta Porte**: takes the trip's driver; when both name one they must match; a trip without a driver accepts the carta's own driver only after the same assignment rules against the trip's awarded carrier (review F2), checked only when the carta's driver or its trip changes: a saved carta keeps saving when its driver's dates expire or he leaves later, like a trip (review N1); when the trip's driver is assigned or changed later, the trip's cartas follow (`Viaje.on_update`); clearing the trip's driver leaves them as they are.
- **`exigir_conductor = 1`**: a trip awarded at or after `exigir_conductor_desde` (the bitácora row that set Adjudicado) cannot move past Adjudicado without a driver. `api.transportista.avanzar_estado_operativo`, the one implementation behind the portal method and the WhatsApp wrapper, answers `{"error": "conductor_requerido"}` for every later state (moves may skip steps), and the older `/viajes-abiertos` buttons (`portal.actualizar_estado_viaje`, En Transito / Entregado) refuse with the same rule (review F1). **`= 0`**: the move goes on, with a visible "Sin conductor asignado" in the trip's /operacion row and an `avisos` entry `sin_conductor` in the portal answer (review F4); portal only: the WhatsApp answer is unchanged, and the `/viajes-abiertos` buttons move with no warning (only /operacion shows one).
- **Privacy**: nothing about a driver (name, phone, RFC, licence, id) on the public landing, the home, the public API or the customer's trip page; the driver's status never touches the carrier's Verificado badge (D6).

### 17.3 Licence categories (landing spec 16.3)

`conductores.CATEGORIAS`: **B** federal cargo except double-articulated and hazardous materials, 4 years; **C** two- and three-axle trucks (rabón, tortón), no hazardous materials, 4 years; **E** double-articulated or hazardous materials, 2 years. ERPNext keeps `Driving License Category.class` as free text; the app accepts only B / C / E, writes the description and fills a missing expiry from the issuing date plus the validity. The portal form carries issuing and expiry dates per category, and an edit that sends a class without its dates keeps the stored ones (review F5). Unticking a category in the form removes its row with its dates on save; the form says so (review note).

### 17.4 Endpoints and portal

`api.conductores.listar_conductores(slug)`, `guardar_conductor(slug, datos)` (JSON: name, status, phone in E.164, RFC, licence number and dates, medical expiry date, `categorias` [{clase, emision, vence}]), `asignar_conductor(slug, viaje, conductor)` (empty `conductor` clears it; returns `{ok, viaje, conductor, nombre, avisos}`). Owner = `api.portal.supplier_del_usuario` (guest or another carrier → 403). Section 11 of /operacion: the carrier's drivers with Spanish statuses, categories and alerts, the create / edit form with the dates per category, the owner-operator note and the privacy note. Section 8: a driver selector per awarded trip (blocked drivers disabled) with the "Sin conductor asignado" warning; the `conductor_requerido` message points at that selector.

### 17.5 Gates

- The published Aviso Privacidad must cover driver data before any real driver is entered. **Closed on TEST on 2026-12-28**: the published notice lists the drivers' data (name, phone, licence number, expiry and category, RFC, medical-fitness expiry date) and states that neither the medical document nor the licence document is stored (16.7, legal and privacy). Production: the same text must be the published notice there before any real driver; the patch still ships the previous text to fresh installs (16.7, privacy follow-ups). TEST still has no driver.
- The Kapso workflow reply for `conductor_requerido` must exist before `exigir_conductor` is switched on; the reply text lives outside this repo.
- Deploy: `bench migrate` (DocType JSON sync + patch `v1_6.conductores`), no build, `clear-cache`, restart. Done on TEST on 2026-12-27 (Patch Log row for the patch) before the merge; pending on production.

### 17.6 Out of scope

Driver job board, driver app, GPS tracking, a customer-facing driver name, the public count of drivers with a current federal licence (it needs a staff-review mark on the licence), a Desk link filter on `Viaje.conductor` (the rule is enforced server-side).

### 17.7 Tests

`tests/test_conductores.py` (15): own drivers only (list / create / edit; other carrier and guest → 403; category, RFC, phone and date validation) · another carrier's or a non-Active driver cannot be assigned (portal and Desk) · expired or missing dates block, 30 days ahead warns, 31 days is silent · older trips save without a driver · `exigir_conductor` off and on across the portal and the WhatsApp channel · Carta Porte follows the trip's driver · the /operacion page · nothing about a driver in public or for the customer · review F1 (the /viajes-abiertos buttons) · F2 (carta's own driver validated; cartas follow the trip's driver) · F3 (one generic text; cancelled trip) · F4 (warning and aviso with the setting off; message pointer; Spanish statuses) · F5 (category dates kept and recomputed; an expired category blocks; dates in the form) · N1 (a saved carta keeps saving when its driver expires or leaves; a change of driver or trip re-checks).

## 18. Carrier admin workspace (Option B) **[Phase 2A shell BUILT 2026-12-31 on `feat/carrier-admin-shell` from `630d225`; draft PR into `feat/v5-marketplace`; decisions Phase 1 v2, instructions-26123002 / 26123005]**

The carrier's own workspace, built in phases on the locked Phase 1 v2 decisions (Option B: own route, sidebar and template; no stock ERPNext portal item in it). Phase 2A ships the shell only: route, access, header, menu and placeholder sections. No data logic yet: the Fletes buckets, Cotizaciones Abiertas, the dashboard blocks, Gastos, the Kanban, the closing flow and the flete detail are later phases, as is any new DocType or field.

### 18.1 Route and access

| Route | Who | Behaviour |
|---|---|---|
| `/transportista/<slug>/admin` | the carrier's own Portal User, or System Manager | `www/transportista/admin.py` through `api.portal.supplier_del_usuario`: guest → 302 to `/login?redirect-to=…`; the carrier's own slug → 200; another carrier's slug → 403; System Manager → any slug; a slug no Supplier has → 404 (`DoesNotExistError` mapped to `PageDoesNotExistError`). `no_cache = 1`. |

The route rule lives in `hooks.py` (`website_route_rules`); the slug is one segment, so the rule collides neither with `/transportista/<slug>` nor with `/transportista/<slug>/operacion` or `/landing`, and the `/landscape` redirect regex is unaffected. The fallback name `/mi-operacion` is not registered (owner's call).

### 18.2 Who a carrier is

A *Transportista* is a signed-in user with a Portal User row on a Supplier (`portal.get_party("Supplier")`; `panel_transportista.es_transportista`). No new role: the workspace neither requires nor grants "Transportista Admin"; that Desk role stays for the carrier users who file and approve state corrections (`solicitud_correccion_estado_viaje.py`, a carrier role, not staff), and the Supplier role that ERPNext grants carriers keeps gating the stock portal rows as before. Staff: System Manager opens any carrier's workspace by slug (`supplier_del_usuario`, `ROL_ADMIN = "System Manager"`); Operaciones has no such override (16.7). The identity helpers are reused; no permission semantics change.

### 18.3 The shell

`www/transportista/admin.html` extends `templates/web.html` with its own sidebar and header and an inline style block (no new bundle, so no `bench build`); at 360 px the sidebar stacks above the content, on desktop it is a 240 px column; images carry fixed sizes (no layout shift) and the page loads no script.

- Sidebar brand: the logo, `Supplier.custom_logo` (the approved copy written on page approval, 16) → `Pagina Transportista.logo` → no image and the Supplier name (`supplier_name`, not the ERPNext Company). Every URL passes `api.public._imagen_publica`, so a private file never renders.
- Header: the Supplier name, the user's avatar (`User.user_image`; initials when empty or private) and `User.full_name`; a "Vista de staff" pill for a System Manager who is not a carrier.
- Menu (labels fixed by the owner; the icons are placeholders until the owner approves them): Inicio · Cotizaciones Abiertas · Fletes (collapsible: En espera, En curso, Terminado, Viajes Abiertos → `/viajes-abiertos`, Cotizar Viaje → `/cotizar-viaje`) · Gastos · Mi cuenta → `/me` · Mi operación → `/transportista/<slug>/operacion` (vehicles, routes, schedule, coverage, verification and the page editor stay there; a bid needs a vehicle). Monitoreo and Vehículos are hidden; Solicitar Viaje and Mis Viajes are customer features (Customer party) and never appear.
- Sections: placeholders only (Inicio, Cotizaciones Abiertas, Fletes En espera / En curso / Terminado, Gastos), each with what it will show and a "Próximamente" tag; no query runs.
- The page never sets `show_sidebar`: no stock portal sidebar and no stock ERPNext item anywhere in the workspace.

### 18.4 Stock portal menu for carriers

`hooks.py` registers `update_website_context = ["enfa_marketplace.panel_transportista.podar_menu_portal"]`. Frappe fills `sidebar_items` in `TemplatePage.post_process_context` (`frappe/website/page_renderers/template_page.py:106-113`) and only then runs the hook (`base_template_page.py:27-36`, `:69-75`). On the pages whose sidebar is built per request, that is pages with `no_cache`, rendered for the user asking, a carrier loses the stock Supplier rows of Portal Settings (on a stock site: Request for Quotations, Supplier Quotation, Purchase Orders, Purchase Invoices) and keeps ENFA's own Supplier rows, the routes this app registers in `standard_portal_menu_items` (Viajes Abiertos, Cotizar Viaje). Customers keep every Customer row; staff and anyone without a Supplier Portal User row see the menu unchanged. The hook promises nothing on a cacheable page: a Web Page with the sidebar on and without `no_cache` is served from the HTML cache of whoever rendered it first, so a carrier can see the stock rows that a staff visit produced (Comet's review of PR #20 saw the four stock links that way; existing Frappe behaviour, see the cache note below). The per-request surfaces where that sidebar renders: Frappe's `/portal`, the stock lists `/rfq`, `/supplier-quotations`, `/purchase-orders`, `/purchase-invoices`, ENFA's `/viajes-abiertos` and `/mis-viajes`, and the navbar dropdown on those pages (`navbar_items.html`, only with `show_sidebar`). `/me` shows no portal menu rows at all (`frappe/www/me.py` sets `show_sidebar = False`), so it is not a surface to test.

Cache: the website HTML cache is keyed by path and language, never by user (`frappe/website/utils.py`, `cache_html`), so a per-user menu is safe only on `no_cache` pages. The stock lists, `/portal`, `/me` and every ENFA page set it, and the workspace sets `no_cache = 1`. TEST never caches (`developer_mode` on), production would; nothing here relies on TEST's cache behaviour.

### 18.5 Not in Phase 2A

The Fletes buckets and Kanban, Cotizaciones Abiertas, the dashboard data blocks (the PetroIntelligence iframe included), Gastos, the closing flow (evidencias, incidencias), the flete detail, file upload endpoints, any new DocType or field, the `/mi-operacion` fallback and the final icons. The 16.7 items that touch this project (registrar_lead_folio, Operaciones role and attachments, /operacion at 360 px, Supplier rename, release path) stay open.

### 18.6 Tests

`tests/test_panel_transportista.py` (15): hooks registered (route rule, context hook) · `no_cache` · guest 302 · other carrier 403 · owner 200 · System Manager any slug 200 and unknown slug 404 · carrier identity by Portal User row, not role · the shell menu (labels, links; Solicitar Viaje, Mis Viajes, Monitoreo and Vehículos absent) · no stock sidebar and no stock Supplier href on the workspace, for the carrier and for staff · logo chain (Supplier → page → name; private URLs skipped) · avatar and name (image, initials, private skipped) · the pruning function (a carrier loses the stock Supplier rows and keeps ENFA's; staff and customers unchanged; the hook mutates and returns) · the surfaces of 18.4 render without stock Supplier hrefs for a carrier and with them for staff · a customer keeps its rows. Whole app suite on enfa-fresh: 391 tests, OK (skipped=1), run on 2026-12-31 with this branch on `PYTHONPATH` (376 at `d2fe0fe` plus the 15 of this module).

### 18.7 Deploy

Code only: no DocType, field, fixture or patch, so `bench migrate` changes nothing (it re-runs the Portal Settings menu sync, which finds no new standard item). The TEST deploy, once Comet passes and the owner says so: backup → checkout → `bench clear-cache` (the hooks, the `website_route_rules` and the www page index are cached) → restart the serve; no `bench build` (inline styles, no bundle). Production follows the deploy order of 16.7.

**Deployed on TEST on 2026-12-31** from the merge of PR #20, the named SHA `e595bc00781d2a62dcb7c3f85c04597182a3905d` (Comet: PASS for deploy; owner's word, instructions-26123008): backup `20261230_225355`, checkout of that SHA, `bench clear-cache`, restart of the 8005 serve; no migrate, no build. Checked after the restart: guest → 302 to login; the carrier's Portal User → 200 with the stock Supplier rows pruned on the workspace, `/viajes-abiertos` and `/portal` and ENFA's two rows kept; staff rows unchanged. Phase 2B-1 (19) carries this section's review carry-overs and the multi-carrier rule that refines 18.2.

## 19. Carrier admin workspace, Phase 2B-1: schema, model and carry-overs **[BUILT 2026-12-31 on `feat/carrier-admin-data` from `e595bc0`; PR #21 into `feat/v5-marketplace`, MERGED 2026-12-31 as `cda8c85` and deployed on TEST (19.7); Phase 1 v2 and Phase 2B rulings, instructions-26123009; review fixes of PR #21 and the owner's Rulings 1–5, instructions-26123010]**

The data layer of the workspace, built before its screens (the owner's combined 2B-1 / 2B-2 split: no placeholder data, the Gastos model lands here so the 2B-2 flete detail shows a real Costo). 2B-1 ships schema, model, whitelisted endpoints and the carry-overs of Comet's PR #20 review; the Fletes lists and Kanban, Cotizaciones Abiertas, the dashboard blocks, the Rentabilidad block, the closing UI and the flete detail UI are later phases.

**Review fixes of 2026-12-31 (Comet's PR #21 FAIL and the owner's Rulings 1–5, instructions-26123010)**: D1, the platform fee reached the carrier payloads while `mostrar_comision_transportista` was off → the carrier figures carry only the net "Ingreso por viaje" unless the flag is on (19.3); D2, a save without `filas` erased the rows → omitted rows are untouched, only an explicit empty list clears (19.3); D3, blank or non-numeric amounts produced a false profit → amounts are validated with a 400 and blank rows never count as captured (19.3); D4, the file name could break downloads → names are sanitised and each document row links its exact File (19.4); Ruling 2, km/day fields with inheritance and the fallback note (19.3); Ruling 3, `incidencia_comentario` always available and the detail required only for Otro (19.4); Ruling 4, read-only after Cerrado / Cancelado for the carrier, staff corrections with a trail, a staff close distinguished from a carrier close (19.4); Ruling 5, Salario / IMSS base in a DocType of their own that Operaciones cannot read (19.3). Two docs lines corrected (the fee wording and the File API sentence) and the migrate list completed (19.7). **N1–N3 (Comet's re-review: PASS for TEST with three small defects, instructions-26123011)**: `cerrado_por` is written on the transition to Cerrado only (N1); a negative km/day is refused (N2); crafted input answers 400 instead of 500 and file names are cut by bytes (N3); `asignar_conductor` refuses a Cerrado trip as it refused Cancelado (Ruling 4 extension). No schema change.

### 19.1 Viaje fields

| Field | Type | Rule |
|---|---|---|
| `caja` | Data (60) | trailer id, optional; the carrier captures it (`guardar_gastos_viaje`) |
| `fecha_carga_hora`, `fecha_descarga_hora` | Datetime | optional; when empty, `gastos.fechas_operativas` reads the trip's latest Carta Porte (`carga_fecha` + `carga_hora`, `descarga_fecha` + `descarga_hora`). Carta Porte is a Pro feature with no row on TEST; the fallback is tested with a synthetic Carta Porte on enfa-fresh |
| `gastos` | Table `Gasto Viaje` | the trip's variable and operator costs (19.3) |
| `hubo_incidencias`, `incidencia_tipo`, `incidencia_rechazo_tipo`, `incidencia_detalle` | Select / Small Text | the closing tree (19.4); the detail is required only for Otro, top level or under Rechazo (Ruling 3) |
| `incidencia_comentario` | Small Text | optional and always available, with or without incidencias (Ruling 3) |
| `cerrado_por` | Link User, read-only | who closed the trip: the carrier from its panel, or staff from the panel or the Desk; cleared when the trip leaves Cerrado (Ruling 4) |
| `cerrado_por_transportista_en` | Datetime, read-only | stamped by `cerrar_viaje` only when a carrier closes; a staff close (panel by slug, or Desk) leaves it empty (Ruling 4) |
| `documentos` | Table `Documento Viaje` | evidencias, facturas and other files of the trip (19.4) |

The 49 trips on TEST keep every new field empty: no backfill, no default. `costo_cotizado` and `precio_cotizado` stay the platform's baseline and are never shown as the carrier's cost (19.3).

### 19.2 Users with several carriers (Q2, L3 hybrid inheritance)

- Fields: `Supplier.custom_permitir_multi_transportista` (Check, default 0) is the carrier's policy; `Portal User.custom_permitir_multi_transportista` (Select: empty / No / Sí; the ruling's 0 / 1 read as No / Sí, empty inherits) is the per-user, per-carrier override on the Supplier's Portal Users row. Both are fixtures of this app.
- Effective rule (`portal.multi_permitido(supplier, user)`): the row's Sí / No decides; an empty row inherits the Supplier's check. Sites not yet migrated to the fields answer False.
- Resolution: `portal.partes_del_usuario(party_type, user)` lists the user's parties; `portal.get_party` keeps returning the single party, or None, and raises `ParteAmbigua` (a `PermissionError`, 403) when the user has several rows and no slug says which one acts; `api.portal.supplier_del_usuario(slug)` is the carrier-scoped check: the slug's Supplier must be one of the user's own (else "Esta página pertenece a otro transportista.", 403) and, with several rows, the L3 rule must allow it. Guest → 302 to login on the pages; System Manager → any slug, unknown slug 404; unchanged.
- Default (both settings off / empty): the single-carrier behaviour is unchanged; a user with rows on two Suppliers gets 403 with "Su usuario está vinculado a más de un transportista. Contacte a ENFA." on the workspace, `/operacion`, `/viajes-abiertos`, the trip API (`actualizar_estado_operativo` answers `{"error": "multi_transportista", "mensaje": …}` with HTTP 403) and the bid web form (Cotizacion Transportista refuses). Customers with rows on two Customers get the same on `/mis-viajes` and the customer endpoints ("… a más de un cliente …").
- No carrier selector UI (ticket): the URL `/transportista/<slug>/admin` disambiguates, and the per-trip cost and document endpoints accept `slug` for the same reason. `api/whatsapp.py` `_usuario_transportista` (phone resolve, 16.7) is untouched: ticket.
- On every website page a carrier now sees its workspace link(s) first in the stock sidebar ("Mi panel", or "Panel · <carrier>" per allowed carrier), `panel_transportista.enlaces_panel` (19.5).

### 19.3 Costs, two levels (`gastos.py`, `api/gastos.py`)

- Carrier-level fixed costs, two stores (Ruling 5, option C): the general concepts on `Supplier.custom_gastos_fijos`, child `Gasto Fijo Transportista` (`concepto` Seguro / Pagos / Permisos / Depreciación / Otro, `descripcion`, `importe_mensual`, `notas`), under the Supplier section "Gastos fijos (panel del transportista)"; and the payroll concepts, Salario / IMSS base, in `Gasto Nomina Transportista`, a DocType of its own (`transportista` Link Supplier, `concepto`, `descripcion`, `importe_mensual`, `notas`) whose only DocType permission is System Manager. Operaciones keeps `read` on Supplier (`patches/v1_1/rol_operaciones.py`) and so reads the general table in the Desk, through `frappe.client.get` and through `frappe.get_list` with the parent, but has no permission at all on the payroll DocType (`frappe.get_list` → PermissionError, `has_permission` False, no Desk list); System Manager reads everything; the carrier reads and writes its own rows through `api.gastos` (ignore_permissions after the ownership check), which presents the seven concepts as one list and routes Salario / IMSS base to the payroll DocType (documents updated in place, deleted only when rows are removed). The ruling's first option, permlevel 1, was not used: the restriction is per concept (rows), not per field, so a separate table is needed anyway, and ERPNext grants System Manager no permlevel-0 row on Supplier, so a permlevel-1 grant would first need a patch widening System Manager's Supplier rights (Frappe refuses a higher level for a role without level 0) and a snapshot of Supplier's permissions as Custom DocPerm; the own-DocType option changes no Supplier permission. A read-only HTML note on the Supplier form (`custom_gastos_nomina_nota`) tells the staff where the payroll lives.
- Per-trip variable and operator costs: `Viaje.gastos`, child `Gasto Viaje` (`concepto` Llantas / Mantenimiento / Refacciones / Combustible / Casetas / Viáticos / Comidas / Otro, `modo` Subestimado / Realista (recomendado) / Conservador / Exacto ("Tengo el número exacto"), `importe`, `notas`, `capturado_por`, `capturado_en`).
- Amounts start empty and are never prefilled: no field default, and the GET endpoints return no row until the carrier captures one. The platform's pricing inputs (Tipo de Unidad costs, ENFA Settings defaults, Cotizacion Flete `costo_*`, `Viaje.costo_cotizado` / `precio_cotizado`) are never read by this module.
- Endpoints (whitelisted, rate-limited, ownership first, writes with `ignore_permissions` because carriers hold no Supplier or Viaje write, the pattern of `api.transportista._actualizar`): `gastos_fijos(slug)` (both stores as one list, `total_mensual`, the effective `km_por_dia` and its `km_por_dia_fuente`), `guardar_gastos_fijos(slug, filas, km_por_dia)` (own Supplier only; another carrier's slug → 403; invalid rows save nothing), `gastos_viaje(viaje, slug)` (rows, dates, `status`, `editable`, the profitability figures), `guardar_gastos_viaje(viaje, filas, slug, caja, fecha_carga_hora, fecha_descarga_hora)` (own awarded trip only: `viaje_del_transportista`; another carrier → 403; unknown trip → 404). No direct DocType write by carriers. D2: `filas` omitted, or sent as empty text, leaves the rows untouched (so `caja`, the dates or `km_por_dia` can be saved alone); only an explicit empty list `[]` clears them; both save endpoints. D3: an amount must be a well-formed, finite, non-negative decimal up to 100,000,000 (`gastos.importe_valido`); text, separators, NaN, infinity, exponents, booleans, negatives and oversized values → 400 (`DatosInvalidos`, the app's HTTP 400; `frappe.ValidationError` alone answers 417) before anything is saved, as do malformed JSON, a non-list, an invalid date-time and an unload date before the load date. N3 (instructions-26123011): a number, boolean, list or object in a text field (`concepto`, `modo`, `descripcion`, `notas`, `caja`), an integer too large for a float, numeric or date text longer than 40 characters and a date-time that carries a timezone are 400s too; a non-text `slug` or trip id is a wrong id and answers 403 (another carrier's) or 404 (unknown), not 400; none of these crafted inputs ends in a 500 (R1 and R2 of 2B-2 closed the two cases found later, 20.6); the API takes naive local date-times (`AAAA-MM-DD HH:MM:SS`, `T` accepted), so the 2B-2 screens send local date-times and never `toISOString()`'s `Z` (20.6). A blank amount is stored as 0 (the Currency columns are NOT NULL) and counts as not captured, the same as an explicit 0. `km_por_dia` on `guardar_gastos_fijos`: omitted → untouched, empty or 0 → inherit again, an integer 1–5000 → the Supplier's own value; a negative value (N2), a value above 5000, a decimal, a boolean or text → 400 (Ruling 2).
- Profitability (`gastos.rentabilidad`, documented here; the dashboard block comes in a later phase): `rentabilidad = ingreso − variable − fijo_prorrateado`, computed on the net. Ruling 1: `ingreso`, labelled "Ingreso por viaje" (`ingreso_etiqueta`), is `tarifa − comision_monto` on a Marketplace trip and `tarifa` on a Reseller trip; while `Configuracion Plataforma.mostrar_comision_transportista` is off (the default) the carrier payloads of `gastos_viaje` and `guardar_gastos_viaje` carry only `ingreso` (`ingreso_detalle` = `{etiqueta, mostrar_comision: false, base: "ingreso"}`): neither `tarifa` nor `comision_monto` leaves the model; when the flag is on the detail adds `tarifa` and `comision_monto` next to `ingreso`, as the carrier's trip list (`portal.viajes_asignados`) shows them. `precio_cliente` is never the carrier's revenue, flag or no flag. `variable` = sum of the trip's `gastos`. `fijo_prorrateado` = fixed monthly total × days / 30 when `fecha` and `fecha_entrega` exist (inclusive days, set on Entregado); only when the days are missing, with `distancia_km`, fixed / 30 × km / `km_por_dia`, flagged `nota_prorrateo` = "estimado por km; faltan fechas"; else none. Ruling 2: `km_por_dia` is inherited, the user's Portal User row on the Supplier (`custom_km_por_dia`) when set, else the Supplier's `custom_km_por_dia`, else `ENFA Settings.km_por_dia_default` (Int, default 500; 500 in code while the record was never saved), reported as `km_por_dia` and `km_por_dia_fuente` (fila / transportista / plataforma); it is a proration parameter, not a platform cost. Captured (D3): a per-trip row counts only with an amount above 0; fixed costs alone are not a capture (review F2 of PR #22, instructions-26123103; until then they counted when their total was above 0, so a trip with fixed costs, no gastos and nothing to prorate showed a Costo of $0.00): the result is None until a per-trip row above 0 exists, the fixed costs then prorated into it.

### 19.4 Closing flow: model and endpoints skeleton (`api/cierre.py`)

- Documents: `Viaje.documentos`, child `Documento Viaje` (`tipo` Evidencia / Factura / Otro, `archivo` the private File's URL for the Desk preview, `archivo_file` the exact File record (Link, D4), `nombre_archivo`, `nota`, `subido_por`, `subido_en`). `subir_documento_viaje(viaje, tipo, nombre_archivo, contenido_base64, nota, slug)` (own awarded trip; extensions per type, 5 MB, content checked; another carrier → 403) sanitises the name first (`cierre.nombre_seguro`: backslashes become slashes and only the last path segment stays, HTML tags and HTML or control characters are removed, URL-breaking characters become `_`, spaces collapse, the extension is lower-cased, 140 characters and 200 bytes at most, the disk allowing 255 bytes and Frappe appending a 6-character hash on a collision, so long accented or emoji names are cut by bytes (N3); an empty stem becomes `documento`; a name without a usable extension → 400; a non-text `tipo`, `nota`, `nombre_archivo` or `contenido_base64` → 400) and stores the File's name on the row; `descargar_documento_viaje(viaje, fila, slug)` reads the File through that link and checks that it is attached to this trip (a search by URL only for a row written before the link existed; none exists), so two rows with identical bytes, on the same trip or on another, and two rows with the same name and different bytes each reach their own File (Frappe shares one disk file for identical private content and suffixes a colliding name; tested); `documentos_viaje(viaje, slug)` lists without URLs and says whether the trip is still `editable`. Downloads stay open after the trip is closed (Ruling 4). Frappe's `upload_file` (the Desk attach button and the standard upload endpoint) refuses carriers because it checks write on the trip (test); a File inserted through `frappe.client.insert` or the Document API by a signed-in website user is not blocked, neither by Frappe (the inserting user is the File's owner, `file.py` `has_permission`) nor by the ENFA hook (`verificacion.permiso_archivo` lets `create` through on purpose): a gap older than this PR, recorded as a ticket in 16.7 with a tripwire test, not blocked here because a `create` denial in the hook needs an audit of every web-form upload path first. Such a File creates no `Documento Viaje` row, so the closing flow never sees it. A Factura is a file only: `estado_financiero_transportista` follows the Purchase Invoice (finanzas) and an upload changes no financial state. Since 2B-2 a trip holds at most 30 document rows (`cierre.MAX_DOCUMENTOS`; the next upload → 400, 20.4).
- Closing: `cerrar_viaje(viaje, hubo_incidencias, incidencia_tipo, incidencia_rechazo_tipo, incidencia_detalle, incidencia_comentario, slug)` moves the carrier's own trip from Entregado to Cerrado once it has at least one Evidencia and the incidencias answer: No, or Sí with the tree Faltante de origen / Devolución / Rechazo (Daño / Código cambiado / Sobrante / Otro) / Otro. Ruling 3 (option C): `incidencia_detalle` is required only for Otro, at the top level or under Rechazo (Otro without a detail → 400 "Describa la incidencia (el detalle es obligatorio para «Otro»)"); a standard type closes with or without text; `incidencia_comentario` is optional, always available (with No as well) and stored and returned as given. Cerrado keeps its Desk semantics (`validate_cierre`, `fecha_cierre`, the tracking Sales Orders closed by `comisiones.al_cambiar_estado`). Ruling 4 (option A): `cerrado_por` records who closed (also for a Desk close, set by `validate_cierre`), on the closing transition only: a later save of a closed trip, by staff or by anyone, never fills an empty `cerrado_por`, so trips closed before the field existed keep it empty (N1, instructions-26123011); `cerrado_por_transportista_en` is stamped only when a carrier closes from the panel, a System Manager closing by slug leaves it empty and gets a timeline note "no cuenta como cierre del transportista"; leaving Cerrado clears `fecha_cierre`, `cerrado_por` and the stamp. After Cerrado or Cancelado the carrier only reads: `guardar_gastos_viaje` → 400 "Viaje cerrado — no se pueden modificar gastos." ("Viaje cancelado — …" for Cancelado), `subir_documento_viaje` → 400 "… no se pueden agregar documentos.", a second `cerrar_viaje` → 400, while `gastos_viaje`, `documentos_viaje` (`editable: false`) and `descargar_documento_viaje` keep working; the incidencia fields have no other write path; `api.conductores.asignar_conductor` refuses a Cerrado trip as it already refused Cancelado (400, Ruling 4 extension): the carrier's read-only state includes the driver, and staff changes a driver on a closed trip only in the Desk. Non-text values in the closing tree (`hubo_incidencias`, the types, the detail, the comment) → 400 (N3). Staff (System Manager) may still correct a final trip in the Desk or through the same endpoints by slug: the correction leaves a timeline note ("… después del cierre por staff …") and Viaje `track_changes` keeps the Version diff. "No" clears the tree but keeps the comment. The closing UI is 2B-2.

### 19.5 Carry-overs of Comet's PR #20 review

- `admin.html`: the nested `<main>` is a `<div>` (Frappe's `templates/web.html` already renders the page `<main>`); the site's top bar and the "Powered by" footer are not rendered on the workspace (owner Q1 = A; the `navbar` and `footer` blocks are emptied) and the header carries "Cerrar sesión" (`/logout`); stock pages for customers and staff keep bar and footer.
- A link to the workspace: "Mi panel" first in the pruned stock sidebar for carriers (`panel_transportista.enlaces_panel`, one row per carrier the user may act for) and "Ir a mi panel" on `/operacion`. Carriers still land on `/me` after login (`get_website_user_home_page`, owner's Option A): the link gets them to the workspace from every stock page.
- Three test cases added: staff rows on all seven stock surfaces; a Supplier-role user without a Portal User row → 403; System Manager as a real user, not only Administrator.
- Deploy orders name the exact SHA (18.7, 19.7). The privacy notice text is untouched and no legal review is claimed.

### 19.6 Tests

`tests/test_panel_datos.py` (33, after the review fixes of instructions-26123010 and the N1–N3 fixes of instructions-26123011): A schema (new Viaje fields and tables, `incidencia_comentario` and `cerrado_por` included, defaults empty, Carta Porte fallback with a synthetic Carta Porte, the Supplier and Portal User fields including `custom_km_por_dia`, the child DocTypes, `Gasto Nomina Transportista` with System Manager as its only role, `ENFA Settings.km_por_dia_default`) · B multi-carrier (single carrier unchanged; two rows both off → 403 with the message on the workspace, `/operacion`, `/viajes-abiertos`, the trip API and the bid form; a customer with two rows → 403 on `/mis-viajes`; Supplier policy inherited by an empty row; the row overrides the policy both ways; the per-trip endpoints disambiguate by slug; System Manager any slug and 404; guest 302; other carrier 403; Supplier role without row 403) · C costs (fixed costs own Supplier only, never prefilled, invalid rows save nothing, staff may read by slug, Salario routed to the payroll DocType; per-trip costs own awarded trip only, modes, caja and dates; the profitability formula by km and by days, Reseller revenue; D1 fee hidden while the flag is off and shown when on, Rentabilidad on the net, `precio_cliente` never; D2 omitted `filas` untouched and `[]` clears on both endpoints; D3 blank and zero rows not captured, text / NaN / infinity / exponent / oversized / negative / boolean amounts, malformed JSON, non-lists, invalid dates and an unload before the load → 400 and nothing saved; Ruling 2 km/day inheritance row > Supplier > Settings, the fallback note, the formula with each value, 0 inherits again, invalid values 400; Ruling 5 Operaciones reads the Supplier and the general table but not the payroll DocType, System Manager all, the carrier its own, the other carrier nothing, documents updated in place; N2 negative km/day 400; N3 numbers and objects in text fields, huge integers, timezone-bearing date-times, over-long numeric or date text, non-text ids → 400 and nothing saved, naive date-times with `T` or a space accepted) · D closing (upload and download with ownership, the exact File link, no URL in the listing, extensions and empty files refused; a Factura changes no financial state; `upload_file` refuses the carrier and the Document-API insert tripwire of the 16.7 ticket; closing needs Entregado, an Evidencia and the incidencias tree; `cerrado_por` recorded; a closed trip is final for the carrier; "No" clears the tree; D4 five hostile names sanitised, identical bytes on the same and on another trip, the same name with other bytes, a row never serves another trip; Ruling 3 Otro without detail 400, standard types with or without text, the comment kept with Sí and with No; Ruling 4 carrier writes on Cerrado and Cancelado → 400 with the message, reads and downloads open, `editable` false, staff correction with the timeline note, staff close not stamped, Desk close records the closer, reopening clears the three; N1 `cerrado_por` only on the closing transition, never filled by a later staff or Desk save, kept for the original closer; N3 non-text `tipo` / `nota` / name / content / tree values → 400, 140-character `ñ`, 100-emoji and 300-character accented names cut by bytes and downloaded; Ruling 4 extension: driver assignment allowed on an open trip, blocked on Cerrado and Cancelado) · E carry-overs (no nested `<main>`, no bar or footer, "Cerrar sesión", the workspace links on `/operacion` and in the pruned sidebar, stock pages unchanged, a customer sees no link; staff rows on the seven surfaces; System Manager as a real user; Supplier role without row). Regression: `test_panel_transportista` 15 pass; `test_conductores` 15 pass (its `asignar_conductor` block now covers Cerrado); whole app suite on enfa-fresh, migrated with the branch: 424 tests, OK (skipped=1), 532 s, run on 2026-12-31 with this branch on `PYTHONPATH` (391 at `e595bc0` plus the 33 of this module).

### 19.7 Migrate and deploy

What `bench migrate` does on TEST with this PR: the `tabViaje` table gains ten columns (`caja`, `fecha_carga_hora`, `fecha_descarga_hora`, `hubo_incidencias`, `incidencia_tipo`, `incidencia_rechazo_tipo`, `incidencia_detalle`, `incidencia_comentario`, `cerrado_por`, `cerrado_por_transportista_en`; the two Table fields add none); four tables are created (the child tables `tabGasto Fijo Transportista`, `tabGasto Viaje`, `tabDocumento Viaje`, the last one with `archivo_file`, and `tabGasto Nomina Transportista`); the fixtures add seven Custom Fields: on `tabSupplier` two columns, `custom_permitir_multi_transportista` (tinyint) and `custom_km_por_dia` (int), plus `custom_section_gastos_fijos`, `custom_gastos_fijos` and `custom_gastos_nomina_nota` without a column; on `tabPortal User` two columns, `custom_permitir_multi_transportista` (varchar) and `custom_km_por_dia` (int); `ENFA Settings.km_por_dia_default` is a Single field (no column; a `tabSingles` row once the record is saved, 500 in code until then); the `concepto` options of `Gasto Fijo Transportista` lose Salario / IMSS base (no column change; no row exists anywhere yet); no patch (patches.txt unchanged) and no data backfill; the N1–N3 fixes and the Ruling 4 extension add no schema. TEST also carries two system-generated Property Setters on `Viaje.naming_series` (`default` and `options`, both `VIA-.YYYY.-.#####`, created by the first install on 2026-12-13, the same value as the DocType JSON; enfa-fresh has none): the Viaje re-sync keeps them, harmless. The same migrate ran on enfa-fresh on 2026-12-31, for the first commit and again for the review fixes, exit 0 both times, and changed only that. Deploy on TEST, after Comet's PASS and the owner's word: backup → checkout of the merge SHA named at deploy time → `bench migrate` → `bench clear-cache` → restart the serve; no build (no bundle).

**Deployed on TEST on 2026-12-31** from the merge of PR #21, the named SHA `cda8c85d1ceaf30db15661bcfcaaf0c0e95f02d2` (owner's word, instructions-26123101): backup `20261231_084334`, fast-forward of the served tree to that SHA, `bench migrate` (exit 0, 52 s: the ten `tabViaje` columns, the four tables, the seven Custom Fields, the Single field, no patch; the two `Viaje.naming_series` Property Setters kept), `bench clear-cache`, restart of the 8005 serve; no build. Checked after the restart: identical counts (49 trips, 10 leads, 12 contacts, 37 quotes, 0 drivers, `exigir_conductor` 0), guest → 302 on the workspace, carrier → 200 with the pruned menu, staff → 200, the twelve new Viaje fields and the four tables present, `km_por_dia_default` with its meta default 500 and no stored row (the model answers 500). The migrate's standard flush of deferred inserts wrote the Redis queue of older request errors into Error Log (44 rows of the 54 queued; 10 failed on an over-long title, logged by Frappe only); the deploy itself produced no error.

## 20. Carrier admin workspace, Phase 2B-2: Fletes UI **[BUILT 2026-12-31 on `feat/carrier-admin-fletes` from `cda8c85`; draft PR into `feat/v5-marketplace`; the owner's locked decisions, instructions-26123102; review fixes F1–F3, Option A and the small notes of instructions-26123103 after Comet's PR #22 review]**

The screens of the Fletes block on the data of 2B-1 (19): the three bucket lists, the Kanban, the flete detail, the closing UI and the document uploads and downloads, plus the carries of Comet's reviews and the owner's small items. UI, tests and docs only: no DocType, field, fixture, patch, Web Form or Single value is added or changed, so `bench migrate` has nothing to do (20.8). Cotizaciones Abiertas, the Inicio blocks, the Gastos block (fixed costs) and the Rentabilidad dashboard stay placeholders (later phases).

### 20.1 Fletes buckets (Option C, locked)

`fletes.py` classifies the carrier's own awarded trips (`Viaje.transportista`, fetched from the accepted bid; Borrador and Cancelado excluded; `MAX_FLETES` 300 rows, newest first):

| Bucket | Rule | Row |
|---|---|---|
| En espera | awarded (`cotizacion_aceptada` set), `estado_operativo` Adjudicado, status not Cancelado / Cerrado / Borrador | without a driver the badge "Esperando conductor" (`esperando_conductor`); `conductor_requerido` true only when `conductores.conductor_requerido` blocks (ENFA Settings.exigir_conductor on and the trip awarded after the switch-on); with the switch off the move goes on with the warning `sin_conductor` (review F4) |
| En curso | `estado_operativo` in En camino a recolección / En espera de carga / Cargado / En camino a destino / En destino / Descargando, status not Cancelado / Cerrado | the forward states left (`siguientes`) |
| Terminado | `estado_operativo` Entregado, or status Cerrado; never Cancelado | `sub_estado` `cerrar_pendiente` ("Cierre pendiente": evidencias and the incidencias answer through `cerrar_viaje`) or `cerrado` |

An unawarded trip (Abierto, no operational state) is nobody's and stays in Viajes Abiertos. A trip saved before the operational state existed (empty `estado_operativo`; none on TEST or enfa-fresh) is placed by its tracking status (Asignado → En espera, En Transito → En curso, Entregado / Cerrado → Terminado). The rows carry no money: neither `tarifa`, `comision_monto` nor `precio_cliente` is read for the lists. `api.fletes.fletes(slug)` returns the rows by bucket, the counts, the states in order, the Kanban columns and whether the driver rule is on; `api.portal.supplier_del_usuario` resolves the carrier (another carrier's slug → 403, an unknown slug → 404 for staff).

### 20.2 Kanban

One column per `estado_operativo` in lifecycle order plus a Cerrado column (cards only, never a drop target), each labelled with its bucket; the lists stay the default view (mobile first) and the chosen view is remembered per browser. A drop calls `api.fletes.mover_flete(viaje, destino, nota, slug)`: `destino` is a state (the column) or a bucket (En curso → the first moving state, En camino a recolección; Terminado → Entregado; En espera → Adjudicado). The server moves through `api.transportista.avanzar_estado_operativo`, forward only (steps may be skipped), with the trip row locked; the answer is the row as the lists show it plus `avisos` (the F4 warning `sin_conductor` when the move went on without a driver). Refusals keep the trip API's contract, `{"error": code, "mensaje": …}` with HTTP 200: `transicion_invalida` for an earlier state, with `correccion` (the one way back is an approved Solicitud Correccion Estado Viaje in the Desk, filed by a Transportista Admin of the carrier or by staff, instructions-26122001; the portal never files one; the answer carries the Desk URL and whether the user holds the role), `conductor_requerido` when the driver rule blocks (a driver assigned in the detail unblocks), `cierre_requerido` for Cerrado (the closing flow of the detail is the only way), `viaje_final` for a Cerrado or Cancelado trip, `estado_invalido` for an unknown state; ownership 403 / 404 (`viaje_propio`); a non-text `destino` or `nota` → 400. A drop on Entregado for a trip without evidencias is allowed and leaves it in "Cierre pendiente", never Cerrado. The client refuses the obvious cases before calling (a backward drop, a drop on Cerrado, a card whose `conductor_requerido` is true) and shows the server's `mensaje` otherwise; after a move the lists reload. The bitácora row of a Kanban move carries `origen` "Panel del transportista" and the optional nota (140 characters).

### 20.3 Flete detail (`/transportista/<slug>/flete/<viaje>`)

`www/transportista/flete.py` (route rule in `hooks.py`; `no_cache = 1`; `show_sidebar` never set; no top bar or footer; inline style and script, no bundle): Guest → 302 to login; the trip must be the carrier's own awarded trip (`api.gastos.viaje_propio`: another carrier's trip or an unawarded one → 403, an unknown trip → 404; an unknown slug → 404 for staff, 403 for a carrier); System Manager by slug with the "Vista de staff" pill. The payload is `api.fletes.flete(viaje, slug)` (`fletes.detalle` plus the documents, the cost rows and catalogue, the closing tree, the limits and the carrier's drivers), the owner's sketch:

- Origen, Destino, Fecha (for a cancelled trip too: its row is built without a bucket, review F1 of PR #22); **Operador**: `conductor` with the driver's name and, while the trip is open, a selector of the carrier's own drivers (`api.conductores.lista`; blocked or inactive drivers disabled) wired to `api.conductores.asignar_conductor`; hidden once the trip is Cerrado or Cancelado (Ruling 4 extension in the UI). **Tracto**: `vehiculo`. **Caja**: the 2B-1 field. **Fecha y hora de carga / descarga**: `fecha_carga_hora` / `fecha_descarga_hora` as `datetime-local` inputs limited to 2000–2099, saved through `guardar_gastos_viaje` without `filas` (the cost rows stay untouched, D2); when the trip's own value is empty the Carta Porte's date-time shows as the fallback, marked with its source (`gastos.fechas_operativas`).
- **Costo** = the trip's gastos: the variable rows plus the prorated fixed costs (`gastos.rentabilidad`: by days once delivered, else by km with its note), the "Sin gastos capturados" state while the trip has no per-trip row above zero (D3; fixed costs alone are not a capture, review F2 of PR #22: with nothing to prorate they showed $0.00, a fake number; Rentabilidad follows the same rule), never `costo_cotizado` / `precio_cotizado`, never a fake number. The gastos table (concepto, modo, importe, notas) is editable while the trip is open and saved through `guardar_gastos_viaje(filas)`; an empty amount never counts. Rows typed but not saved survive «Guardar datos» (the refresh keeps them, marked "Gastos sin guardar") and Asignar, Avanzar and Cerrar, which reload the page, ask before dropping them (review F3 of PR #22).
- **Ingreso por viaje** = the net (`tarifa − comision_monto` on a Marketplace trip, `tarifa` on Reseller; Ruling 1): while `Configuracion Plataforma.mostrar_comision_transportista` is off neither `tarifa` nor `comision_monto` is in the payload or on the page; on, both render next to the net; the same rule governs every carrier-facing price surface, `/viajes-abiertos` and the bid form's fee preview included (Option A, 20.5). **Rentabilidad** when the model has one (a per-trip capture, F2). Precio Cliente is not shown (v1).
- **Evidencias y documentos**: the rows without URL (type, name, date, note) and a "Descargar" link per row to `api.cierre.descargar_documento_viaje`; the upload (type Evidencia / Factura / Otro, file, note) through `subir_documento_viaje`, with the counter against the cap (20.4). A Factura is a file only (the Purchase Invoice drives the financial state; the page says so).
- **Estado operativo**: the current state, a "Siguiente estado" selector of the forward states with a nota and "Avanzar" (`mover_flete`), the correction note for going back; Entregado points at the closing block; a final trip shows "Solo lectura".
- **Incidencias y cierre** (20.4).

### 20.4 Closing UI and documents

The closing block renders only for an Entregado trip: the evidencias line (the count, or "Sube al menos una evidencia…" with the button disabled until one exists), ¿Hubo incidencias? Sí / No, the tree Faltante de origen / Devolución / Rechazo (Daño / Código cambiado / Sobrante / Otro) / Otro, the detail marked required only for Otro at either level (the server enforces it, Ruling 3), the optional comment always available, and "Cerrar viaje" → `api.cierre.cerrar_viaje`, which requires Entregado, at least one Evidencia and the incidencias answer (19.4). Entregado without a close stays "Cierre pendiente"; after Cerrado the block shows the stored answer (type, rejection type, detail, comment, closing date, closed by the carrier or by staff) and the whole page is read-only: no driver selector, no caja or date inputs, no cost editing, no upload, no "Avanzar"; downloads stay available. The 2B-1 rules behind it are unchanged: carrier writes on a Cerrado / Cancelado trip → 400 ("Viaje cerrado — no se pueden modificar gastos", "… no se pueden agregar documentos"), `asignar_conductor` → 400, System Manager corrects in the Desk or by slug with the timeline note, a staff close is distinguished. Documents: at most 30 rows per trip (`api.cierre.MAX_DOCUMENTOS`; the next upload → 400 "Este viaje ya tiene el máximo de 30 documentos."; chosen as a dozen delivery photos, the facturas and a few others at 5 MB each); `documentos_viaje` reports `maximo`, `max_mb` and the extensions per type.

### 20.5 Menu, shell and the open-trips page

The shell's Fletes entries (En espera, En curso, Terminado) lead to the three live list sections of `/admin` (`panel_transportista.secciones_fletes`; the count in each heading, an empty-state line per bucket, a link to the detail per row); Inicio, Cotizaciones Abiertas and Gastos keep their "Próximamente" placeholders (2C makes Cotizaciones Abiertas live and gives the Cotizar Viaje entry the slug too, section 21; 2D makes Inicio a live dashboard, section 22); the Kanban is a view toggle inside the Fletes block, not a menu entry (the owner's labels are untouched); Monitoreo and Vehículos stay hidden, Solicitar Viaje and Mis Viajes absent, no stock ERPNext item and no stock sidebar on either workspace page; both pages set `no_cache = 1`. For a user with several carriers, or for staff viewing a carrier, the Viajes Abiertos entry carries `?slug=` and `www/viajes_abiertos.py` honours it (`supplier_del_usuario`: the allowed carrier → 200, another → 403); the bid links and the tracking buttons of that page carry the slug too. A single carrier's links are unchanged. Prices on `/viajes-abiertos` follow Option A (owner, instructions-26123103): while `mostrar_comision_transportista` is off the «Cotizado» pill, «Mis viajes asignados» and «Mis cotizaciones» show only «Ingreso por viaje», the net (`tarifa − comision_monto` on a Marketplace trip, `tarifa` on Reseller, `gastos.ingreso_transportista`; a pending bid: `tarifa − comision_estimada`), never the tarifa or the fee (the page used to print the gross tarifa next to the detail's net, so a carrier could subtract the fee); on, Tarifa, Comisión plataforma and Ingreso por viaje; `precio_cliente` never. The bid form's fee preview, `portal.comision_para_tarifa`, answers `{"mostrar": false}` to everyone while the flag is off (a user with several carriers used to get a 403 there) and, on, resolves the carrier by `slug`, by the chosen `vehiculo` or, for a user with several carriers and neither, computes the fee of each carrier the L3 rule allows and puts the largest at the top level (`por_transportista`, `aproximado`); the answer carries `tarifa`, `comision` and `ingreso` (`neto` kept for the form's script). In the Kanban view the menu's En espera / En curso / Terminado anchors scroll the board to the bucket's first column and mark it for a moment (the list sections are hidden there, so the browser alone did nothing).

### 20.6 Carries (Comet's reviews, the owner's small items)

- Dates: the detail sends local date-times as `AAAA-MM-DD HH:MM:SS` (no `toISOString()`, no `Z` or offset) and an empty date as the empty string (never `0000-00-00`); the form limits the range to 2000–2099 (the API accepts up to 9999).
- R1: a date that Frappe parses to nothing (`0000-00-00`, `0001-01-01` and the like; `get_datetime` answers None) is a 400 in `gastos.fecha_valida` instead of the 500 of reading `tzinfo` on None.
- R2: a string with a lone surrogate (a broken JSON escape such as `\ud800`) in any text, amount, date, km/day, file name, note, closing field, move destination or nota is a 400 (`gastos.codificable`, called by `texto`, `importe_valido`, `fecha_valida` and `km_por_dia_valido`) before MariaDB or the JSON encoder could raise; the message never echoes the broken text. Extended by instructions-26123103 to the ids: a trip id (`api.gastos.viaje_propio`, the trip API, the drivers API, `portal.actualizar_estado_viaje`), a state, a slug (`api.portal.supplier_del_usuario`, hence every endpoint that takes one), a vehicle (`portal.transportista_por_vehiculo`), a driver id and every text of the driver form (`guardar_conductor`); before, those reached MariaDB or an error message and ended in a 500.
- Docs wording (19.3): a non-text `slug` or trip id is a wrong id (403 / 404), not a 400; "never 500s" softened to "none of these crafted inputs ends in a 500"; a lone surrogate in a slug or an id is a 400 since the R2 extension above.
- Document cap: 30 per trip (20.4).
- Multi-carrier slug: `api.transportista.actualizar_estado_operativo(viaje, estado, nota, slug)` and `portal.actualizar_estado_viaje(viaje, status, slug)` resolve the carrier through `api.portal.supplier_del_usuario` (`transportista_actuante`): the single carrier as before, the slug's carrier for a user with several (the L3 rule), System Manager by slug; the Kanban move takes the slug too; `/viajes-abiertos?slug=` (20.5). The bid: the Cotizar Viaje web form carries no slug (its client script is a synced Web Form document, left untouched so that `bench migrate` has nothing to re-import), so `portal.viajes_abiertos_options` needs no carrier (the open trips are the same for all), `portal.mis_vehiculos_options` lists the vehicles of every carrier the user may act for, labelled with the carrier when there are several (or the slug's carrier when one is given), `portal.comision_para_tarifa` takes `slug` or `vehiculo`, and `Cotizacion Transportista.before_validate` places a multi-carrier bid by the chosen vehicle (`portal.transportista_por_vehiculo`: a vehicle belongs to exactly one carrier and it must be one the user may act for, else 403). The owner accepted this deviation (instructions-26123103). What stays open, recorded in 16.7 («Bid form and the carrier slug») for 2C: the form's own `?slug=`, and the landing after a bid, since the form's `success_url` (`/viajes-abiertos`, part of the same Web Form document) sends a user with several carriers back without a slug, where the page answers 403 until the carrier adds `?slug=` by hand; carrying the slug needs the Web Form changed or a remembered carrier, neither small nor ruled (a carrier selector UI is a ticket of section 19). Closed in 2C (21.4): the web form's folder script `cotizar_viaje.js`, which Frappe serves with the form, carries the slug and sets the success URL, with no Web Form change.
- Deploy note of 2B-1: 19.7 records the TEST deploy from `cda8c85`.
- `km_por_dia_default`: the field exists with its meta default 500 and no stored `tabSingles` row on TEST; the model answers 500 (`plataforma`) while empty and a Desk save of ENFA Settings would persist it; not forced here (owner's note).
- Operaciones and salaries: already solved by `Gasto Nomina Transportista` (2B-1, Ruling 5); no change.

### 20.7 Tests

`tests/test_panel_fletes.py` (27): A buckets (the Option C mapping as a function and with real trips in every state, Borrador / Cancelado excluded, the unawarded trip in Viajes Abiertos, the sub-states, the forward states, no money in the rows, the Kanban columns; ownership: own rows only, another carrier's detail or move 403, unawarded 403, unknown 404, staff by slug, guest and a Supplier-role user without a row refused; the "Esperando conductor" badge and the `conductor_requerido` guard with the switch, a driver clearing both, the list-side rule against the model's; rows without an operational state placed by status) · B Kanban (forward moves, the first En curso state for a bucket drop, skipped steps, the same state a no-op without a log row, the bitácora origin and nota; Terminado sets Entregado with "Cierre pendiente" and never Cerrado, an evidencia makes it `cerrable`; Cerrado refused with `cierre_requerido`, final trips `viaje_final`; backward drops `transicion_invalida` with the correction hint, unknown states, crafted input 400, the Desk link for a Transportista Admin; the driver guard with the switch on and off and the F4 warning; the slug on the move, the trip API and the older buttons for a user with several carriers) · C detail (Costo as the trip's gastos with the empty state, fixed costs alone keeping it even when prorateable and on a trip without dates or km (F2), the net Ingreso, the fee hidden or shown with the flag, precio_cliente and the platform baselines never; Operador, Tracto, Caja, the Carta Porte fallback and the own dates, clearing with the empty string, the drivers selector with own drivers only; documents without URL, the Factura without financial effect, the download with ownership, the limits in the payload; read-only on Cerrado and Cancelado with the stored closing answer, writes 400, downloads open, a staff close distinguished; the cancelled trip's row without a bucket, F1) · D pages (the admin lists by bucket with the detail links, the badge and the sub-state, another carrier's trip absent, the Kanban markers and the bucket anchors of the Kanban view, the placeholders kept, no stock rows or sidebar, no money, the empty state; the detail page's access matrix, markers and the fee hidden or shown; the Entregado page's closing form, the button enabled by an evidencia, the closed and cancelled pages read-only, the cancelled page with Origen, Destino and Fecha as text and never a template placeholder (F1; every page render is checked for one); the menu slug for several carriers and staff) · E carries (R1, R2 across every input and, extended, across the ids, the slug, the vehicle and the driver form; the document cap with a patched limit, `/viajes-abiertos?slug=` and the option endpoints for a user with several carriers, the bid placed by the vehicle; Option A: the prices of `/viajes-abiertos` with the flag off and on, the fee preview for a user with several carriers with the flag off, by slug, by vehicle and with the fee of each allowed carrier) · F the page scripts under node (`tests/flete_arnes.js`: a syntax check of both inline scripts; the F3 scenario replayed with a minimal DOM and a `frappe.call` stub: a typed 500 row survives «Guardar datos», whose call carries caja and the local dates and never the rows, Asignar and Avanzar ask and stop on «cancel», run and reload on «ok», «Guardar gastos» sends the row and clears the mark, a clean table advances without asking; skipped without node on PATH). Regression: `test_panel_datos` 33, `test_panel_transportista` 15, `test_conductores` 15, `test_modelo_negocio_v6` 14 pass; whole app suite on enfa-fresh: 451 tests, OK (skipped=1), 603 s, run on 2026-12-31 with this branch on `PYTHONPATH` after the review fixes (424 at `cda8c85` plus the 27 of this module).

### 20.8 Migrate and deploy

No DocType, field, fixture, patch, Web Form or Single value changes: `bench migrate` on TEST would change nothing (it re-runs the standard syncs, which find nothing new). Not run on TEST. Deploy, after Comet's PASS and the owner's word: backup → checkout of the merge SHA named at deploy time → `bench clear-cache` (the hooks' `website_route_rules` and the www page index are cached: the new `/transportista/<slug>/flete/<viaje>` route needs it) → restart the serve; no build (inline style and script, no bundle). Production follows the deploy order of 16.7.

## 21. Carrier admin workspace, Phase 2C: Cotizaciones Abiertas and carries **[BUILT 2027-01-01 on `feat/carrier-admin-cotizaciones` from `4cc9652`; PR #23 draft into `feat/v5-marketplace`; not deployed]**

Brief instructions-27010101 (owner), on top of the 2B-2 deploy (TEST serves `4cc9652`). UI, endpoints, tests and docs only: no DocType, field, fixture, patch, Web Form or Single value changes, so `bench migrate` has nothing to do (21.6). The section replaces the "Cotizaciones Abiertas" placeholder of the shell (18.3 / 20.5) with the live block; Inicio and Gastos keep theirs until 2D / 2E.

### 21.1 Two channels, one structure (`cotizaciones.py`)

- **Source A (live)**: the carrier's own quote requests, the submitted `Cotizacion Flete` rows whose `custom_transportista_slug` is the carrier's `Supplier.custom_slug` and whose `estado` is Enviada (received, or published to carriers and waiting for the first bid) or Cotizada (published and already bid). Newest first, 200 at most (`MAX_COTIZACIONES`, reported as `maximo` / `truncado`). Aceptada, Rechazada, Expirada and Borrador rows are out, as are rows of other carriers or without a slug.
- **Source B (structural, hidden)**: the WhatsApp channel, the same rows when their channel is WhatsApp. Gated twice: by the plan key **`whatsapp_cotizaciones`** of `api.public.features_por_plan` (the owner's name, confirmed: `false` in `FEATURES_GRATIS`, `true` in `FEATURES_PRO`, so Pro and Premium) and by the code flag `cotizaciones.WHATSAPP_VISIBLE`, shipped off for every plan until the Kapso side and `registrar_lead_folio` (16.7) are resolved. A Free carrier never sees a WhatsApp row; nobody does while the flag is off; the channel tag list of the block names WhatsApp only when the plan and the flag allow it. The key is not listed among the plan features of `/operacion` (`ETIQUETAS_FUNCIONES`) because the channel is not live. Note for the switch-on: a WhatsApp quote carries no carrier slug today (the bot's quotes are platform-level), so Source B stays empty until the bot stamps the carrier on them; that is the `registrar_lead_folio` dependency.
- **Channel derivation rule (owner)**: `canal(origen_publico, transportista_slug)` = the quote's stamped `custom_origen_publico` (Widget, WhatsApp or Portal); without a stamp, a carrier slug on the row means Widget, else Portal. `canal_de_viaje(viaje)` applies it to a trip: its quote's origin (`Viaje.cotizacion_flete`), else `Viaje.transportista_slug` → Widget, else Portal. Labels: Widget → **Plugin**, Portal → **Portal**, WhatsApp → **WhatsApp**. Note: the field's default is Portal (DocType JSON and column default), so every row inserted through the Document API carries a stamp (`crear_cotizacion_folio` sets Widget or Portal explicitly, the bot WhatsApp since 2C) and the slug fallback reaches only rows written without one (legacy or SQL; none on TEST: 37 of 37 stamped on 2027-01-01).
- **The bot stamps WhatsApp**: `api.whatsapp.cotizar_y_crear_viaje` now writes `custom_origen_publico = "WhatsApp"` on the quote it creates (one key in the insert dict; the field is a Select with that option; `registrar_lead_folio` already read the field with that fallback, so nothing else changes behaviour). Safe, done.

### 21.2 Rows and the "Cotizar" action

- A row: folio (`custom_folio_publico`, else the name), Origen → Destino, carga (120 chars), fecha_viaje, tipo_de_unidad, distancia_km, vigencia, creation, the channel tag, the state (Enviada → "Recibida", Cotizada → "Con ofertas"), the trip when published (`viaje`, its status, whether it is open for bids: Abierto and before `fecha_limite_cotizacion`, the deadline text) and the carrier's own bid on that trip (`mi_cotizacion`). Never `precio_sugerido`, `costo_*`, `precio_cliente` or the customer's identity: the carrier sees the request, not the customer's price. The block shows the count, the newest row ("Última") and the channel tags.
- **Action per row**: "Cotizar" when the quote's trip is open for bids and the carrier has no open bid on it; "Cotizado" with the carrier's open bid (Option A: only "Ingreso por viaje" = `tarifa − comision_estimada` while `mostrar_comision_transportista` is off; `tarifa` and `comision` too when on); nothing for a quote without a published trip ("Sin viaje publicado"), past the deadline or on a trip that is no longer open. **Never "accept"**: the customer accepts (`portal.aceptar_cotizacion`), the trip becomes Asignado / Adjudicado and appears in Fletes · En espera (2B), and the quote becomes Aceptada and leaves this list; the block says so ("Cuando el cliente acepta tu cotización, el viaje pasa a Fletes · En espera").
- `api.cotizaciones.cotizar(viaje, tarifa, vehiculo, observaciones, slug)` (POST, 30 / min): `supplier_del_usuario(slug)` first (own carrier, the slug for a user with several, System Manager by slug; a lone surrogate in the slug → 400); `viaje`, `vehiculo` and `observaciones` through `gastos.texto` (non-text or broken Unicode → 400), the amount through `gastos.importe_valido` (blank, zero, negative, text, NaN, exponent, boolean, oversized → 400); an unknown trip → 404; a trip not Abierto, a closed deadline or a vehicle that is not the carrier's → 400. Then the bid: the carrier's own open (Enviada) bid on that trip is updated (price, vehicle, note), else a new `Cotizacion Transportista` is inserted, with `ignore_permissions` after the checks, as `api.whatsapp.registrar_cotizacion` does; the controller re-checks the vehicle, the open trip and the deadline, computes `comision_estimada` and moves the quote to Cotizada (`avanzar_por_viaje`). Nothing touches `Viaje.status` or `cotizacion_aceptada`. An open trip is open to every carrier, so a bid on a trip that is not one of the carrier's quotes is allowed (the answer's `fila` is then null). The answer: `ok`, `cotizacion`, `actualizada`, `viaje`, `status`, `mi_cotizacion` (Option A figures) and `fila` (the refreshed row).
- `api.cotizaciones.cotizaciones_abiertas(slug)` (GET, 120 / min): the block's payload (`cotizaciones.resumen`: rows, total, newest, channel tags, `whatsapp_visible`, `mostrar_comision`, the carrier's vehicles for the inline form, `maximo`, `truncado`).
- The block's inline form (one per page, opened by the row's "Cotizar"): the carrier's vehicles (`cotizaciones.vehiculos`, the same data as `portal.mis_vehiculos_options`), the tarifa (MXN, no IVA) and an optional note; while typing, the fee preview `portal.comision_para_tarifa(tarifa, viaje, vehiculo, slug)` shows "Comisión de la plataforma … · Ingreso por viaje …" (or "Sin comisión … " on a Reseller trip) only when the flag is on; on success the row repaints "Cotizado · Ingreso por viaje …" and the state "Con ofertas". The script sends the page's slug on every call.

### 21.3 Menu and shell

Cotizaciones Abiertas is a live item: the menu anchor `#cotizaciones` reaches the block (`panel_transportista.seccion_cotizaciones`: title, lead text, empty state "No tienes cotizaciones abiertas.", the acceptance note); `panel_transportista.secciones` keeps only the Inicio (2D) and Gastos (2D / 2E) placeholders; Fletes is unchanged. For a user with several carriers, or staff viewing a carrier, the Cotizar Viaje entry carries the slug too (`/cotizar-viaje/new?slug=…`, like Viajes Abiertos; a single carrier's `/cotizar-viaje` is unchanged). No stock sidebar or stock rows on the workspace; `no_cache = 1`; no bundle: the block's script is inline and the bid form's script is a file Frappe serves inline with the form (21.4).

### 21.4 Carries (2B-2 / Comet)

- **The slug through the bid form and the landing after a bid (16.7, closed)**: Frappe appends a standard web form's folder script `<name>.js` to its page at render time (`web_form.py add_custom_context_and_script`, read from disk and passed through Jinja), after the synced `client_script` of the Web Form document has been wrapped as `frappe.init_client_script`. `web_form/cotizar_viaje/cotizar_viaje.js` (new) replaces that initialiser with the updated logic: `?slug=` goes to `viajes_abiertos_options`, `mis_vehiculos_options` and `comision_para_tarifa`, and `frappe.web_form.success_url` becomes `/viajes-abiertos?slug=…`, so a user with several carriers lands back on the page it came from instead of a 403. The `?viaje=` preset and the "no options" messages are kept. The Web Form JSON is untouched (its `client_script` stays in the document, superseded at runtime; `bench migrate` has nothing to re-import) — the 16.7 statement that the fix needed a Web Form change was wrong and is corrected there. `cotizar_viaje.py` documents the mechanism.
- **Per-carrier fee list when the flag is on (small, done in the same script)**: the preview sends the chosen `vehiculo` (it names the carrier of a multi-carrier bid) and, when the server answers `por_transportista` (several allowed carriers, neither slug nor vehicle yet), lists the fee of each carrier by slug under the estimate and says the estimate takes the largest ("elija el vehículo para ver la de uno solo"); the label is "Ingreso por viaje" (Option A wording) instead of "Neto para usted".
- **Fee preview 500 on a broken trip id → 400**: `portal.comision_para_tarifa` checks `viaje`, `slug` and `vehiculo` with `gastos.codificable` before anything else (flag on or off); a lone surrogate used to reach MariaDB while the fee was shown.
- **F3 leftovers a–c (folded)** in `flete.html`: (a) the table's dirty mark is the difference between the typed rows and the rows the server holds (`firma`), so an amount edited while "Guardar gastos" is still running is not lost: the save records what it sent, the refresh keeps the typed rows and the mark stays ("Gastos guardados; hay cambios posteriores sin guardar") until the next save; (b) Caja and the two dates typed but not saved set "Datos sin guardar" (`#fd-datos-sucios`) and the reloading actions (Asignar, Avanzar, Cerrar) ask before losing them, the message naming what is unsaved, and "Guardar datos" clears the mark; (c) removing the new rows again (or undoing an edit) clears the mark, as the hint promised; the hint now says "Pulsa «Guardar gastos» o «Guardar datos» según corresponda (o deshaz los cambios)". The node harness replays the three (21.5).
- **WhatsApp reply echoes the carrier's own tarifa while the fee is hidden** (`api.whatsapp.registrar_cotizacion`): left as is (the reply repeats what the carrier typed, no disclosure). The Option A comment of `portal.comision_para_tarifa` now says "no carrier-facing page shows the tarifa or the fee while it is hidden; the WhatsApp reply echoes the carrier's own submitted tarifa"; recorded as a note in 16.7.
- **(d) accepted as is**: for a user with several carriers, the flag on and neither slug nor vehicle, the preview answers the largest fee at the top level with `por_transportista` beneath; the bid form now lists them (above) and the bid itself is placed by the vehicle (2B-2).

### 21.5 Tests

`tests/test_panel_cotizaciones.py` (10): A the channel rule (the derivation as a function and on trips, the labels; the bot stamps WhatsApp and such a quote is nobody's Source A row); B rows (own only, Enviada and Cotizada, newest first, Aceptada / Rechazada / Expirada / Borrador / other carrier / no slug excluded, the request without the customer's price, cost or identity, the API by slug and its refusals — another carrier's slug 403, guest 403, a broken slug 400; the channel tag per row, WhatsApp hidden for Free and for everyone while the flag is off, the Pro key gating with the flag patched on, the Free carrier's page without the WhatsApp row or tag); C the action (creates, updates the own open bid, Option A figures off / on, never accepts — the trip stays Abierto, the quote Cotizada, no "accept" symbol in the module — the customer's acceptance → Asignado / Adjudicado → Fletes · En espera and the quote leaves the list; the refusals: another carrier's vehicle, unknown vehicle, no vehicle, nine bad amounts, broken Unicode in the ids, the note and the slug, non-text ids, unknown trip 404, a trip not open, a closed deadline, another carrier's slug, guest; an open trip is open to every carrier); D the page (the live block and its markers, the placeholders left for Inicio and Gastos, the menu anchor, no stock sidebar or rows, no cache header, `no_cache`, the empty state, the staff pill, the Cotizar Viaje slug for staff and for a user with several carriers; the inline script under node with `tests/cotizaciones_arnes.js`: "Cotizar" opens the form, the preview is asked with the slug and the vehicle, an empty price is refused before any call, the bid call carries trip, price, vehicle, note and slug and the row repaints "Cotizado · Ingreso por viaje", Cancelar hides the form); E carries (the folder script exists without Jinja delimiters, Frappe serves it with the form after its wrapper, the Web Form document is untouched; under node with `tests/cotizar_arnes.js`: the slug on every option call and on the success URL, the `?viaje=` preset, the three handlers, the synced script not run, the per-carrier list with the "largest" note, no slug → no slug and no list, a Reseller trip, the hidden fee; the preview 400 on a broken trip id, slug or vehicle, flag on and off; the WhatsApp note in the docstring).

`tests/test_panel_fletes.py` (27): the F3 scenario extended with the carries a–c (a new row removed again clears the mark; an amount typed while the save runs survives with the mark and the next save sends it; Caja typed but not saved makes Asignar ask, "Guardar datos" clears it and Asignar then runs).

Regression on enfa-fresh with the branch on `PYTHONPATH` (`bench clear-cache` first): `test_panel_fletes` 27, `test_panel_datos` 33, `test_panel_transportista` 15, `test_conductores` 15, `test_modelo_negocio_v6` 14, all OK; whole app suite **461 tests, OK (skipped=1)**, 643 s.

### 21.6 Migrate and deploy

`bench migrate` has nothing to do: no DocType JSON, Custom Field, fixture, patch, Web Form or Single value changed (the Pro key is a Python dict; the bid form's script is a file Frappe reads at render). Not run on TEST. Deploy, after Comet's review and the owner's word: backup → checkout of the merge SHA named at deploy time → `bench clear-cache` → restart the serve (`--noreload`: the new modules and the web form folder script load on restart); no build (inline scripts, no bundle). Production follows the deploy order of 16.7.

### 21.7 Open after 2C

- The WhatsApp channel: flip `cotizaciones.WHATSAPP_VISIBLE` when Kapso and `registrar_lead_folio` are resolved and the bot stamps the carrier's slug on the quotes that belong to a carrier; then add the key to `/operacion`'s plan feature labels if the owner wants it shown.
- A carrier selector UI stays a ticket (19.5); the slug in the URL disambiguates, now on the bid form too.
- Fixed in 2D (22.3): the quotes of a cancelled trip are out of the list and the count, the hidden WhatsApp rows are filtered before the 200-row limit and the count is a query, and the "Cotizado" badge renders green (its rule was declared before the base rule).

## 22. Carrier admin workspace, Phase 2D: Inicio dashboard and the 2C carries **[BUILT 2027-01-01 on `feat/carrier-admin-inicio` from `73c28fb`; draft PR #24 into `feat/v5-marketplace`; review fixes of 2027-01-01 in 22.7; not deployed]**

Brief instructions-27010104 (owner), on top of the 2C deploy (TEST serves `73c28fb`). UI and docs only: no DocType, field, fixture, patch, Web Form or Single value changes, so `bench migrate` has nothing to do (22.5). The owner's split: 2D is the dashboard only; the Gastos UI, the per-trip cost forms and the Rentabilidad display wiring of the flete detail are 2E; 2F closes the workspace. The section replaces the Inicio placeholder of the shell (18.3 / 20.5) with the live block; Gastos keeps its placeholder until 2E.

### 22.1 Blocks (`inicio.py`, `panel_transportista.seccion_inicio`)

Every figure is a query over the carrier's own data; no list's length stands for a count (the lists are capped at 20 rows, `MAX_FILAS`, and the payload says `truncado`). Dates leave as text without timezone (`formatdate`, `dd/mm/yyyy hh:mm` for a date-time), an empty date as "".

- **Cotizaciones abiertas** (KPI tile linking to the 2C block): the count by query (`cotizaciones.contar`) and the newest open quote with its channel tag (`cotizaciones.listar(limite=1)`), plus the channel tags the plan may meet; with the 2D carries of 22.3.
- **Fletes de hoy**: the En espera trips (20.1) whose `fecha_carga_hora` (the carrier's own capture, 19) falls today or, without one, whose `fecha` is today; a trip whose loading is captured for another day is not "today" even if its `fecha` is. Rows: trip, route, the loading date-time (or the trip date, marked), driver or the "Esperando conductor" badge, unit and Caja. The Carta Porte fallback of `gastos.fechas_operativas` is not used here (the block reads the trip's own fields).
- **En curso ahora**: the En curso trips with their operational state, the count per state in the tile; rows newest-modified first.
- **Terminados recientes**: the Terminado trips (Entregado, or Cerrado) of the last 30 days (`DIAS_RECIENTES`) by `fecha_cierre`, else `fecha_entrega`, else `fecha`; the count, how many had incidencias (`hubo_incidencias` = Sí) and, per row, the end date, the Cierre pendiente / Cerrado sub-state and the "Incidencia: <tipo>" badge (`incidencia_tipo`).
- **Rentabilidad**: gated on captured per-trip costs. A trip counts when one of its `Gasto Viaje` rows has `importe` above zero (D3; review F2 of PR #22: fixed costs alone are not a capture); the count of such trips is a query (`inicio.viajes_con_gastos`) and, on the 50 most recent of them (`MAX_RENTABILIDAD`), `gastos.rentabilidad` runs per trip (Ruling 1: ingreso − variable − fijo_prorrateado, the fixed costs by days, else by km with the note "estimado por km; faltan fechas", Ruling 2 km/day inheritance for the signed-in user) and the block sums "Ingreso por viaje", Costo (`fletes.costo`: the trip's variable costs plus the prorated fixed costs) and Rentabilidad, with the margin and a row per trip. Without a capture the empty state ("Sin gastos capturados: la rentabilidad aparece cuando capturas los gastos de un viaje en el detalle del flete. Nunca se estima con datos de la plataforma."), never a fake number. Never `precio_cliente`, `costo_cotizado` or `precio_cotizado` (gastos.py reads none of them; the tests assert the payload and the page carry neither the keys nor planted values); `tarifa` and the fee appear only while `mostrar_comision_transportista` is on (Option A, `fletes.ingreso`). A cancelled trip leaves every bucket and the block. The Gastos UI that feeds the block is 2E: the dashboard reads what 2B-1 persists (the flete detail's cost table).
- **Combustible · promedio nacional**: the PETROIntelligence national average (regular, premium, diésel; the owner accepted the Free national source, per-state later) as a link that opens `https://petrointelligence.com/api/api_precios.html?consulta=nac` in a new tab (`rel="noopener noreferrer"`), under the line "Precio promedio nacional · Fuente: PETROIntelligence". The embedded widget of the first build (`<iframe title="Precios de combustible, promedio nacional (PETROIntelligence)" sandbox="allow-scripts allow-same-origin" loading="lazy">`) stays in the template behind the module flag `inicio.PETRO_IFRAME_HABILITADO`, off (review of PR #24, 22.7): Comet's browser check found the framed widget without prices, and the VM3 probe of 2027-01-01 showed why. The widget's page loads wherever it is (200, no `X-Frame-Options`, no CSP; its script reads `parent.location` without assigning it, so no frame-busting), but its price request (`consulta_precios.php`) answers 403 whenever the page is framed, with no referrer (what the first build sent, `referrerpolicy="no-referrer"`) and with an unauthorised referrer alike, while a top-level load answers 200 with the prices. The referrer therefore goes to the price service (the widget's script reads `document.referrer` when framed) and the provider refuses embedded prices until it authorises the embedding domains: the owner writes to the provider (16.7, Launch configuration). With the flag on, the iframe sends our origin as referrer (`referrerpolicy="strict-origin-when-cross-origin"`: scheme and host only, never the page path with the carrier's slug) and the block text says the widget is shown as-is; nothing else of ours leaves to it. The sandbox keeps the widget from navigating the workspace, opening popups or submitting forms (`allow-same-origin` lets its script call its own API); our pages send no CSP (nginx adds `X-Frame-Options SAMEORIGIN`, which governs who may frame us, not what we embed). The embed is not claimed to work until the authorisation is confirmed in a browser on TEST; the link is the live fallback.
- Not on the dashboard (owner): the public page's status / verification badge and the cotizador copy-link block (they stay on `/operacion`).

### 22.2 Menu and shell

Inicio is live: `#inicio` is the dashboard section (the active menu entry), its KPI tiles link to `#cotizaciones`, `#inicio-hoy`, `#inicio-curso` and `#inicio-terminados`; `panel_transportista.secciones` keeps only the Gastos placeholder (2E); Cotizaciones Abiertas and Fletes are unchanged; no stock sidebar or stock rows; `no_cache = 1`; inline style only (the dashboard is server-rendered, no script, no bundle).

### 22.3 2C carries fixed here

- **Cancelled-trip quotes out of the list and the count**: `cotizaciones.consulta` LEFT JOINs the trip and keeps a quote only without a trip or with a trip that is not Cancelado. A cancelled trip never moves its quote's `estado` (it stays Enviada or Cotizada), so such quotes stayed in the list and the count with no action.
- **WhatsApp filtered before the limit**: the hidden channel leaves in SQL (`COALESCE(custom_origen_publico, '') != 'WhatsApp'`; the derivation rule yields WhatsApp only from the stamp, so the column test is exact) before `ORDER BY creation DESC LIMIT 200`; once the bot stamps carrier slugs, hidden rows can no longer push real rows out of the page. `cotizaciones.contar` gives the exact count and `resumen.total` / `truncado` use it (`truncado` = count > rows shown).
- **Green "Cotizado"**: `.ws-badge--ok`, and the quote-state pills `.ws-estado--cot-enviada` / `--cot-cotizada`, were declared before their base rules `.ws-badge` / `.ws-estado` with equal specificity, so the base colours won (an amber "Cotizado", blue state pills). They are now compound selectors (`.ws-badge.ws-badge--ok`, …) declared after the base rules; the incidencia badge of the dashboard (`.ws-badge--inc`, red) follows the same rule.
- Carried to 2E (owner): notes 4a (a button to change a sent bid), 4b (the 1.2 s close of the Cotizar form loses the typed price), 6 / 7 (the Caja mark in flight / undo), the Gastos UI with the per-trip forms and the Rentabilidad display wiring.

### 22.4 Tests

`tests/test_panel_inicio.py` (6): A the 2C carries (a cancelled trip's quote out of the list, the count, the dashboard tile and the page while its `estado` stays Enviada; three newer WhatsApp quotes cannot push the carrier's real rows out under a 2-row limit, the count stays exact and `truncado` follows it, with the flag patched on and a Pro plan the WhatsApp rows count and show, Gratis hides them again; the default limit is read at call time) and the stylesheet order (the four modifiers are compound selectors declared after their base rules, the old declarations are gone, the Cotizado cell keeps its markup, the rule is green); B the dashboard (with the carrier's own data: loading today by capture, by trip date, tomorrow and a today's trip loading tomorrow, one En curso with its state, a closed trip with an incidencia and a delivered one without, the other carrier's trips in none of the blocks; the payload without `precio_cliente`, `costo_cotizado`, `precio_cotizado`, `tarifa` or `comision_monto` and without planted platform prices; the page with the six sub-blocks, the right trips in each, one placeholder left, no stock leak, no cache header, `no_cache`, the empty states of a carrier without trips, the staff view, the one-column grid and the `min()` KPI track in the stylesheet (22.7, note d); the fuel block with the new-tab link and no iframe by default (one mention of the provider's domain on the page) and, with `PETRO_IFRAME_HABILITADO` patched on, the iframe once with the exact URL, title, sandbox, `strict-origin-when-cross-origin` referrer policy and lazy loading, no `no-referrer`, top-navigation, popup or form allowance, the link kept under it, the "as-is" text; no page-status or cotizador block; Rentabilidad: the empty state with fixed costs alone and with a zero-amount row, the figures on the net with one captured trip (ingreso, costo = variable + prorated fixed by days, rentabilidad, margin), never the customer's price while the fee is hidden and tarifa / comisión when shown, a captured trip without dates or km listed with its reason ("sin fechas ni km; no se puede prorratear"), the "(sin fijos)" mark and the block note, skipped by the sums and counted in `sin_prorrateo`, the note gone once the trip has km (22.7, note a), the km-fallback flag, the cap counting by query and saying it truncates, a cancelled trip out; C the En curso count per state over legacy rows with `estado_operativo` NULL and '' (one group that adds up to the total, the rows' own label, the tile text; 22.7, note c). `tests/test_panel_cotizaciones.py` (10): the shell assertions follow (one placeholder left, `secciones()` = Gastos).

Regression on enfa-fresh with the branch on `PYTHONPATH` (`bench clear-cache` first): `test_panel_cotizaciones` 10, `test_panel_fletes` 27, `test_panel_datos` 33, `test_panel_transportista` 15, `test_conductores` 15, `test_modelo_negocio_v6` 14; whole app suite **467 tests, OK (skipped=1), 679 s** (the run of 2027-01-01 after the review fixes of 22.7; the first build ran 466 tests, OK (skipped=1), 746 s).

### 22.5 Migrate and deploy

`bench migrate` has nothing to do: no DocType JSON, Custom Field, fixture, patch, Web Form or Single value changed (the dashboard is a Python module, a template block and texts). Not run on TEST. Deploy, after Comet's review and the owner's word: backup → checkout of the merge SHA named at deploy time → `bench clear-cache` → restart the serve (`--noreload`: the new module loads on restart); no build (inline style, no script, no bundle). Production follows the deploy order of 16.7.

### 22.6 Open after 2D

- The Rentabilidad totals cover the 50 most recent captured trips (the payload says `truncado`); a period filter is a 2E / 2F question.
- Fuel prices per state: the PETROIntelligence `?consulta=<estado>` variant when the owner picks the source and plan.
- The dashboard is server-rendered: a refresh endpoint (`api.inicio`) can come with 2E if the Gastos UI needs the figures to update in place.
- The PETROIntelligence embed stays off (`inicio.PETRO_IFRAME_HABILITADO`) until the provider authorises our domains (16.7, Launch configuration); the link is the live fallback (22.7).

### 22.7 Review fixes (Comet's review of PR #24, instructions-27010105, 2027-01-01)

Same branch, on top of `c11fca4`: item 3 of the review (FAIL) and its notes a, c and d, plus the docs correction of 22.1. No DocType, field, fixture, patch or Single value (the flag is a module constant on purpose: the brief said STOP instead of adding a field), so 22.5 stands.

- **Item 3, the fuel widget showed no prices**: replaced by the "Abrir en PETROIntelligence" link by default (a new tab, `rel="noopener noreferrer"`, with the source line); the iframe code stays in the template behind `inicio.PETRO_IFRAME_HABILITADO` (off) and, when on, carries `referrerpolicy="strict-origin-when-cross-origin"` instead of `no-referrer`, because the provider authorises by referrer. The VM3 probe (headless Chromium, 2027-01-01, `p36_petro_probe.py`): a top-level load answers 200 and shows the three prices; framed from a `file://` page with `no-referrer`, the page answers 200 and the price request `consulta_precios.php` 403 (labels, no prices); framed from `http://127.0.0.1` with the origin sent, the same 403. Plain Apache, no Cloudflare headers, no bot challenge. The authorisation is the owner's open item in 16.7; the embed is not claimed to work.
- **Note a, a captured trip without dates or km shows "—" with no explanation**: `gastos.prorrateo_fijos` returns None when there are fixed costs but neither days (`fecha`, `fecha_entrega`) nor km, so `gastos.rentabilidad` is None while `fletes.costo` still totals the trip's own costs. The row now says why in the Rentabilidad cell ("sin fechas ni km; no se puede prorratear"), marks the Costo as "(sin fijos)", and the block prints "{n} viaje(s) con gastos sin fechas ni km: los costos fijos no se pueden prorratear y no hay rentabilidad. Aparece con la fecha de entrega, que se registra al marcar el viaje como Entregado."; the payload carries `motivo` / `motivo_txt` / `costo_parcial` per row and `sin_calculo` / `sin_prorrateo` per block (`inicio.MOTIVOS_SIN_CALCULO`); the sums keep skipping such trips. The text names the Entregado step because the carrier cannot type `fecha_entrega` (read-only, set by that step) or `distancia_km`, and the load / unload date-times of the trip page do not feed the proration. A trip without a tarifa would read "sin tarifa registrada" (not reachable for an awarded trip today).
- **Note c, mixed empty / NULL `estado_operativo` shorted the count per state**: `bloque_en_curso` grouped by the raw column, so legacy rows with NULL and rows with '' formed two SQL groups that the Python `or` mapped to one label, the second overwriting the first. The query now groups by `COALESCE(estado_operativo, '')`, labels the empty group with `fletes.estado_mostrado` (the rows' own label, "En Transito") and adds the counts; the test plants one NULL and one '' row next to a Cargado one.
- **Note d, responsive layout**: measured in headless Chromium on TEST data with the branch code (the page saved from an in-process render with `<base>` pointing at the TEST serve for the static assets only, every other request aborted; `p36_render_html.py`, `p36_measure.py`, `#inicio` screenshots in the scratchpad). Before: at 360 px the `.ws-bloques` track `minmax(300px, 1fr)` forced 300 px blocks inside the 256 px content of the card, so the blocks crossed the card's right border (admin.html:94); at 1280 px the two 390 px columns left En curso (a 436 px table), Terminados (389 px, the incidencia badge) and Rentabilidad (737 px with the fee columns) scrolling sideways inside their wrappers. After: `.ws-bloques` is one column at every width (`grid-template-columns: minmax(0, 1fr)`), `.ws-kpis` uses `minmax(min(220px, 100%), 1fr)` so a tile can never exceed its container, and the incidencia badge may wrap. Measured: at 360 px the blocks are 254 px wide inside the card and the document is 360 px wide (the tables still scroll inside their own `.ws-scroll` wrappers, the mobile behaviour of every table of the workspace); at 1280 px the blocks are 794 px wide and no wrapper needs a sideways scroll, the Rentabilidad table with the fee columns and a reason text included.
- **Docs**: the Combustible bullet of 22.1 rewritten (the referrer goes to the price service; the provider refuses embedded prices until the authorisation; the iframe behind the flag; the link as the live fallback); the 16.7 item; field contract 15.

## 23. Carrier admin workspace, Phase 2E: Gastos UI and carries **[BUILT 2027-01-02 on `feat/carrier-admin-gastos` from `5c41304`; draft PR #25 into `feat/v5-marketplace`; review fixes of 2027-01-02 in 23.10; not deployed]**

Brief instructions-27010108 (owner), on top of the 2D deploy (TEST serves `5c41304`). UI, tests and docs only: no DocType, field, fixture, patch, Web Form or Single value, so `bench migrate` has nothing to do (23.8). The Gastos schema and endpoints are the 2B-1 model (19.3): the page and the block read and write through them. PETROIntelligence is untouched (link, flag, docs and tests as 22.7 left them).

### 23.1 The Gastos page (`/transportista/<slug>/gastos`; `www/transportista/gastos.py`, `panel_gastos.py`, `panel_transportista.seccion_gastos`)

- Route rule in `hooks.py`; `no_cache = 1`; `show_sidebar` never set; the shell of /admin (menu, brand, user block, "Cerrar sesión") with Gastos as the active entry and the block anchors pointing back at /admin (`panel_transportista.menu(slug, con_slug, pagina="gastos")`); inline style and script, no bundle. Access is the /admin rule (`api.portal.supplier_del_usuario`): Guest → 302 to login, own slug → 200, another carrier's slug → 403, System Manager → any slug with the "Vista de staff" pill, an unknown slug → 404 for staff and 403 for a carrier.
- **Costos fijos mensuales**: the seven concepts of the catalogue (Seguro, Pagos, Permisos, Depreciación, Salario, IMSS base, Otro) as rows (`panel_gastos.filas_formulario`: the saved rows of both stores in catalogue order, one empty row for every concept without one; a stored 0 shows empty). Amounts are never prefilled: no platform default, no suggestion, nothing from ENFA Settings or Tipo de Unidad. Optional: a row left entirely empty is not sent, so only captured concepts persist; rows can be added (a second Pagos, another Otro) and removed. The save is `api.gastos.guardar_gastos_fijos(slug, filas)` (own Supplier only, another carrier 403; Salario / IMSS base routed to `Gasto Nomina Transportista`, System Manager only, Ruling 5; the carrier sees one list), the repaint `api.gastos.gastos_fijos(slug)`; `km_por_dia` is never sent (omitted, the endpoint keeps it) and does not appear on the page (owner: it surfaces only in the Rentabilidad fallback note). Unsaved rows carry the mark "Costos sin guardar." by the F3 rule of the flete detail: the mark is the difference between the typed rows and the rows the server holds (an amount typed while the save runs keeps it; undoing by hand clears it). A save that succeeded while the repaint from the server failed reports the save and the failed repaint (with the advice to reload) instead of a failed save, and the sent rows count as saved (23.10).
- **Gastos por viaje**: the carrier's awarded trips of the three buckets (`fletes.filas`, newest first, `MAX_VIAJES` = 20 rows, the payload says `truncado`) with their capture state: the sum of the per-trip rows when one is above zero (`gastos.capturado_viaje`, D3; fixed costs alone are no capture, F2), else "Sin capturar"; each row links to the flete detail (`#fd-costo`), where the per-trip form lives (23.2); a Cerrado trip shows "Solo lectura". The counts are queries (`inicio.contar` over `inicio.base`, `inicio.viajes_con_gastos`): total, with captured costs, without. Never `precio_cliente`, `costo_cotizado`, `precio_cotizado`, `tarifa` or `comision_monto`.
- **Rentabilidad**: the card states the rule and links to the Inicio block; nothing is computed on this page (23.3).

### 23.2 Per-trip costs on the flete detail (verified, no change)

The 2B-2 table of `/transportista/<slug>/flete/<viaje>` (20.3) already is the per-trip form of the brief: the eight concepts (Llantas, Mantenimiento, Refacciones, Combustible, Casetas, Viáticos, Comidas, Otro), the mode per row (Subestimado / Realista, recomendado / Conservador / Exacto), amounts starting empty and never prefilled, the save through `api.gastos.guardar_gastos_viaje` (own awarded trip only, another carrier 403, unknown 404), Costo = the variable rows plus the prorated fixed costs and "Sin gastos capturados" while no per-trip row is above zero, "Ingreso por viaje" the net (Option A), never `costo_cotizado` / `precio_cotizado` / `precio_cliente`, the F3 marks and the warnings of the reloading actions. 2E adds the entry points (the Gastos page's list and the /admin block) and the carries 6 / 7 (23.5); the table itself is unchanged.

### 23.3 Rentabilidad wiring (verified, no change)

The Inicio block (22.1) and the flete detail (20.3) read `gastos.rentabilidad`: empty until a per-trip row above zero exists, real figures once captured; the fixed costs prorated by days (`fecha` to `fecha_entrega`) or, without the days, by km with the note "estimado por km; faltan fechas"; km/day inherited `Portal User.custom_km_por_dia` → `Supplier.custom_km_por_dia` → `ENFA Settings.km_por_dia_default` (500 while empty); "Ingreso por viaje" the net; never `precio_cliente`, `costo_cotizado`, `precio_cotizado`. No code change; the 2E tests exercise the chain from a capture on the detail to the Inicio count and the detail's Costo (23.7).

### 23.4 Read-only on Cerrado / Cancelado (verified, no change)

`api.gastos.verificar_editable` (19.3, Ruling 4): a carrier's per-trip write on a Cerrado or Cancelado trip answers 400 "Viaje cerrado — no se pueden modificar gastos." (the status lower-cased); downloads (`api.cierre.descargar_documento_viaje`) still work; the fixed-costs form is carrier-level and stays editable; System Manager may still correct through the endpoints (a timeline note) or the Desk (both proven by the 2E trips test since the PR #25 review, 23.10: the endpoint with the slug writes the Info comment, a Desk save of the Viaje with its cost rows keeps the status and the closing stamps, and the carrier's write still answers 400), and a staff close is distinguished (`cerrado_por_staff`). The Gastos page marks such trips "Solo lectura" and links them as "Ver gastos".

### 23.5 Carries

- **4a, "Modificar cotización enviada"** (`admin.html`): a row of Cotizaciones Abiertas whose trip is still open and carries the carrier's own open bid (`accion` = cotizado, `viaje_abierto`) offers the button next to the "Cotizado" badge; it opens the same inline form in its mode (the note "Modificas tu cotización enviada: la nueva tarifa reemplaza a la anterior.", the button "Actualizar cotización"), the price empty (never prefilled; Option A: the row shows only the net of the bid), and submits to `api.cotizaciones.cotizar`, which updates the carrier's own open bid instead of adding one (2C). Once the deadline passed the badge stays and the button does not appear; the row repainted after a bid offers it while the trip is open.
- **4b, the 1.2 s close of the form** (`admin.html`): the close is a tracked timer; opening the form again (the next quote) or cancelling clears it. Since the PR #25 review (23.10) the bid also records the form opening that sent it (`apertura`, a counter advanced by every opening and by Cancelar, captured with the trip when the bid is sent): when the answer arrives the bid's row is repainted whatever is open, but if the opening has changed the success message and the close timer are skipped (the timer, when armed, hides the form only while the opening is still the same), so a price typed for the next quote is never hidden or lost; an error answer is still shown and names its trip when another form is open.
- **6 / 7, Caja and the dates** (`flete.html`): their "Datos sin guardar" mark is now a signature against the saved values (the F3 rule of the table): a value typed while "Guardar datos" runs keeps the mark ("Datos guardados; hay cambios posteriores sin guardar."), and undoing an edit by hand clears it. The node harness replays both (23.7).
- **Trip closed without a delivery date** (checked on TEST, read-only, 2027-01-02): 0 Cerrado trips and 13 Entregado trips, all with `fecha_entrega`; no case to fix. The model sets `fecha_entrega` on the Entregado transition (`Viaje.validate`) and `fecha_cierre` on Cerrado (`validate_cierre`); a trip taken to Cerrado in the Desk without passing through Entregado would have no `fecha_entrega`, so its fixed costs would fall back to km or stay unprorated (the Inicio row then says why, 22.7). Recorded in 16.7 as a ticket (a guard in `validate_cierre`, owner's call); not 2E code.

### 23.6 Menu and shell

The Gastos entry of the menu opens the page (`/transportista/<slug>/gastos`) instead of an anchor; the Gastos block of /admin is live (`panel_gastos.bloque`: "Costos fijos: N de 7 conceptos capturados · $X al mes." or "Costos fijos: sin capturar.", "Viajes: A con gastos capturados · B sin capturar." or "Viajes: sin viajes adjudicados todavía.", the link "Abrir Gastos"); the placeholder macro is gone and `panel_transportista.secciones()` returns an empty list: no "Próximamente" is left. No stock sidebar or rows; `no_cache = 1` on both pages; inline style, no bundle.

### 23.7 Tests

`tests/test_panel_gastos.py` (5): A the page (the route rule, `no_cache`; guest 302, another carrier 403 both ways, an unknown slug 404 for staff and 403 for a carrier, staff by slug with the pill; the three cards, the script, the shell with Gastos active and the anchors back to /admin, no stock leak, no cache header, no km/day, no placeholder, no platform price; the payload: the seven concepts in order, every amount empty, none saved, the payroll ones flagged, the counts at zero; the live block of /admin and the menu entry; the other carrier's empty page) · saved fixed costs shown and the rest still empty (another carrier 403 and nothing written; Seguro, Salario routed to the payroll DocType, a saved row without an amount stays empty; the counts and the total on the page and on the block; staff reads by slug; two rows of one concept stay two; an empty list clears) · the trips with their capture state (one without costs, one captured, one captured then closed, a cancelled one and another carrier's out; the counts by query; the page rows with "Sin capturar" / "Capturar gastos" / "Ver gastos" / "Solo lectura"; never the planted platform prices; the other carrier sees its own; Ruling 4 from the page: the closed trip's write 400, its download works, the fixed form still saves, the staff corrections through the endpoint (the Info comment) and through a Desk save keep the status and the stamps while the carrier still reads only (PR #25 review); Rentabilidad wired as before: the Inicio count and the detail's Costo; the cap truncates) · B the 4a button (present for the open trip with the carrier's bid, absent when the deadline passed, the badge kept, the endpoint updates the bid without a second one) · C the page script under node (`tests/gastos_arnes.js`: seven rows, only the saved amount, no prefill; typing marks; the save sends only the rows with content and repaints from the server; undo by hand clears; an amount typed during the save survives with the mark; a removed row is dropped by the server and comes back empty; a row added and removed; a save whose repaint fails reports the save and the failed repaint, the sent rows saved, the next save as usual: PR #25 review). `tests/test_panel_cotizaciones.py` (11): the node scenario extended with the 4a mode and the 4b race (queued timers in `cotizaciones_arnes.js`); the shell assertions follow (no placeholder, `secciones()` empty); since the PR #25 review a test of its own for the late answer (23.10: the harness holds the bid's answer back, the next quote is opened and priced, then the answer arrives; the error variant; a late answer with no other opening). `tests/test_panel_fletes.py` (27): the F3 scenario extended with the carries 6 / 7 (`flete_arnes.js`). `tests/test_panel_inicio.py` (6): the shell assertions follow. `tests/test_panel_transportista.py` (15): the 2A shell test expects the live block's "Abrir Gastos" link instead of the placeholder label.

Regression on enfa-fresh with the branch on `PYTHONPATH` (`bench clear-cache` first), at the review-fix commit (23.10): `test_panel_gastos` 5, `test_panel_cotizaciones` 11, `test_panel_fletes` 27, `test_panel_inicio` 6, `test_panel_datos` 33, `test_panel_transportista` 15, `test_conductores` 15, `test_modelo_negocio_v6` 14; whole app suite **473 tests, OK (skipped=1), 758 s** (the 2E build itself: 472 tests, OK, 674 s).

### 23.8 Migrate and deploy

`bench migrate` has nothing to do: no DocType JSON, Custom Field, fixture, patch, Web Form or Single value changed (a Python module, a www page, a route rule in `hooks.py`, templates and texts). Not run on TEST. Deploy, after Comet's review and the owner's word: backup → checkout of the merge SHA named at deploy time → `bench clear-cache` (the hooks' `website_route_rules` and the www page index are cached: the new route needs it) → restart the serve (`--noreload`); no build (inline style and script, no bundle). Production follows the deploy order of 16.7.

### 23.9 Open after 2E

- A refresh endpoint for the Inicio figures and a period filter for the Rentabilidad totals (22.6) stay open; the Gastos page reloads from the server after each save, nothing else updates in place.
- The carrier cannot clear "sin fechas ni km" before Entregado (22.7, note a); a km capture on the flete detail would let the km fallback work earlier (owner's call).
- 2F closes the workspace.

### 23.10 Review fixes (Comet's review of PR #25, instructions-27010201, 2027-01-02)

Same branch, on top of `fe69003`: the one FAIL (carry 4b) and the two notes, folded because both were small. No DocType, field, fixture, patch, Web Form or Single value, so 23.8 stands; PETROIntelligence untouched; no 16.7 item closed.

- **4b, the late answer of a bid (FAIL)**: the close read the current trip when the answer arrived, not when the bid was sent (`const enviado = viajeActual` inside the answer), so a carrier who opened the next quote before the answer saw that form close 1.2 s later, its typed price hidden. The bid now remembers which form opening sent it (`apertura`, advanced by every opening and by Cancelar, captured as `envio` together with the trip when the bid is sent); on the answer the bid's row is repainted whatever is open, and if the opening has changed the success message and the close timer are skipped (the timer, when armed, hides the form only while the opening is still the same). An error answer is still shown, prefixed with its trip when another form is open, so no failure is lost. `cotizaciones_arnes.js` can hold a bid's answer back and answer or fail it on demand; the scenario replays the late answer after the next quote was opened and priced (form open, price kept, no message, no timer, the row repainted, the button enabled again), the error variant and a late answer with no other opening (message and close as before); `test_panel_cotizaciones.test_4b_respuesta_tardia_no_cierra_el_siguiente_formulario` guards it and asserts that the old rule is gone from the script.
- **Note, the message when the save worked and the repaint failed** (`gastos.html`): a failure of the repaint after a successful save reported "No se pudieron guardar los costos fijos."; the handler now knows which stage failed, reports the save and the failed repaint and advises a reload, and counts the sent rows as saved so the "Costos sin guardar." mark stays clear; `gastos_arnes.js` fails one read and the node test asserts the message, the server rows and the next save.
- **Note, the staff Desk correction path on a closed trip was unproven** (23.4): the 2E trips test now corrects the closed trip as System Manager through the endpoint with the slug (the Info comment is written) and through a Desk save of the Viaje with its cost rows (status Cerrado, `fecha_cierre` and `cerrado_por` unchanged, the page's row shows the corrected sum) while the carrier's write still answers 400. No code change.
- Docs: this section, the PR number in the header of 23, 23.1, 23.4, 23.5 and 23.7; the 16.7 intro says the review added no item; field contract 16 unchanged (no field touched).

## Appendix: sources consulted (2026-12-13/14)

- [SAT, declaración informativa por plataformas tecnológicas](https://www.sat.gob.mx/declaracion/41038/presenta-tu-declaracion-informativa) and [LIVA 18-J provisions](http://omawww.sat.gob.mx/plataformastecnologicas/Paginas/PlataformasTecnologicas_Intermediacion/documentos/DisposicionesFiscales_intermediacion.pdf): reporting and IVA display duties of an intermediation platform.
- [LISR art. 113-A](https://wwwmat.sat.gob.mx/articulo/05058/articulo-113-a), [Siempre al Día, plataformas 2026](https://siemprealdia.co/mexico/fiscal/regimen-fiscal-de-plataformas-digitales/), [RSM, Paquete Económico 2026](https://rsmmx.mx/docs/RSM-Mexico-Paquete-Economico-2026.pdf): retentions if the platform collects payment.
- [LIVA art. 1o-A](https://www.sat.gob.mx/articulo/18243/articulo-1-a), [RLIVA art. 3](https://www.hacienda.gob.mx/LASHCP/MarcoJuridico/MarcoJuridicoGlobal/Reglamentos/26_reg_liva.pdf), [LISR art. 113-J](https://www.sat.gob.mx/articulo/59511/articulo-113-j), [CROL on RESICO PM](https://ayuda.crol.mx/portal/es/kb/articles/retenci%C3%B3n-del-1-25-de-isr-en-el-r%C3%A9gimen-simplificado-de-confianza-resico-6-12-2023): freight retentions in the Reseller matrix.
- [SAT Carta Porte FAQ](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/Preguntas_frecuentes_CartaPorte.pdf) and [SAT autotransporte instructions 3.0](http://omawww.sat.gob.mx/tramitesyservicios/Paginas/documentos/Instructivo_ComplementoCartaPorte_Autotransporte_3.0.pdf): Carta Porte by operating model; code 78141501.
- [OCL Cargo on intermediaries](https://oclcargo.com/blog/intermediario-3pl-cfdi-carta-porte-retencion): industry view (not official).
- [Cámara de Diputados initiative, November 2026](http://sil.gobernacion.gob.mx/Archivos/Documentos/2026/11/asun_5190871_20261109_1794418474.pdf): proposed freight-agent registry (a bill).
- [enfa-kapso repository](https://github.com/rogerboy38/enfa-kapso) @ `ee4f038`.

These are references for the review, not tax or legal advice. The accountant's sign-off (13) decides.
