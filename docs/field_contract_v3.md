# Carga Precisa → enfa_marketplace: Technical Spec v3.1 (Field Contract)

| | |
|---|---|
| Audience | VM3 agent (claude-sandbox), Bunny, cowork-1 |
| Status | **Official field contract**, approved by the business owner on 2026-12-13 (decisions in Section 0.1) |
| Date | 2026-12-13 |
| Baseline | `rogerboy38/enfa_marketplace` `main` = `f5be324`, tag `v0.2.0-phase2-complete` |
| Replaces | Spec v2 (2026-12-13). **v2 is withdrawn.** It treated the Phase 1 names (`costo_por_km`, `precio`, `status`, …) as canonical. Commit `21f5b9b` renamed them to the v1 spec names, and those are now canonical. |
| Not covered | Branch `feat/portal-workflows` (`5341662`, Phase 3), not merged when this was written. Its Viaje changes are noted in 6.1; a full review follows the merge. |

## 0.1 Business decisions (2026-12-13)

| Item | Decision |
|---|---|
| P1-1, P1-2, P1-3 | **Approved.** Add `company`, `precio_cotizado`, `costo_cotizado`, status `Cerrado` and `fecha_cierre` to Viaje. |
| D1 Days | Keep the typed override 2 + 2 on the reference quote. Default stays `duracion_horas / horas_operacion_dia` with `horas_operacion_dia = 10` (already the code behaviour). |
| D2 Diesel | **26.98 MXN/L gross, VAT included** (paid at the pump with VAT). Update the Tortón profile (DATA). |
| D3 Fuel economy | 2.5 km/L for now; revise from real fuel logs. |
| D4 Operating days | 24 per month confirmed. |
| D5 Driver cost | Base per day + per-km bonus; keep both. |
| `costo_cotizado` | = the quote's `costo_total` (our estimated cost), **not** the carrier `tarifa`. The variance to track is estimated cost vs the actual carrier invoice and other booked costs. |
| Naming | Keep `estado` on Cotizacion Flete and `status` on Viaje. Do not align. |

## 0. Rules and labels

Rule 1: **`main` at `f5be324` is the contract.** Any name not in Sections 1–3 does not exist. Code, SQL, fixtures and reports must use these names.

Rule 2: new fields use Spanish `snake_case` with no accents. ERPNext standard names stay as they are (`company`, `naming_series`, `amended_from`).

Rule 3: stored Select values have no accents (`En Transito`). Labels may have accents.

Rule 4: a rename after data exists needs a patch that copies the old column (see `patches/v1_0/cotizacion_flete_spec_alignment.py`).

| Label | Meaning |
|---|---|
| BUILT | On `main` `f5be324`. |
| PROPOSED | Not built; needed by the dashboard, the report, the accounting dimension or Carga Precisa parity. |
| DATA | A value loaded on the test site, not shipped with the app. |

---

## 1. DocTypes on main

| DocType | Role | Naming | Type |
|---|---|---|---|
| Cotizacion Flete | Customer freight quote (calculator) | `CPQ-.YYYY.-.#####` (records created earlier keep `CF-…`) | **Submittable** |
| Tipo de Unidad | Unit class + per-unit cost profile | `field:tipo_de_unidad` | Master |
| Perfil Costos Negocio | Monthly business overhead, one per Company | `field:company` | Master |
| Costo Negocio Linea | Overhead line (child of Perfil Costos Negocio) | — | Child table |
| ENFA Settings | API key, fallback rates | Single | Settings |
| Viaje | Trip of record | `VIA-.YYYY.-.#####` | Not submittable |
| Cotizacion Transportista | Carrier bid on a Viaje | `COT-.YYYY.-.#####` | Not submittable |
| Carta Porte | Waybill data per Viaje | `CP-.YYYY.-.#####` | Not submittable |
| Accounting Dimension "Viaje Flete" | GL tag to Viaje, fieldname `viaje_flete` | label `Viaje Flete`, `document_type = Viaje` | PROPOSED |

Code outside DocTypes: `enfa_marketplace/rates.py` (`costo_km_variable()`, `resolver_tarifas()`, whitelisted `get_tarifas()`); daily scheduler `cotizacion_flete.expirar_cotizaciones`; patches `backfill_riesgo_regreso_vacio`, `cotizacion_flete_spec_alignment`.

---

## 2. Field contract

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

`google_maps_api_key` (Password), `costo_por_km_default`, `costo_fijo_dia_default` (Currency). The defaults are used only when `tarifas_manuales = 1` with empty rates, or when the unit has no profile. `dias_regreso_minimo` (Float, seeded 0.5): when a quote has no `dias_regreso`, `calcular_dias` uses `max(dias_ida, dias_regreso_minimo)`. `ruta_cache_dias` (Int, seeded 30): `estimacion.calcular_ruta` caches each route in `frappe.cache` under `enfa_ruta:<google|osm>:<sha1 of normalised origen|destino>` for that many days (OSM: 1 day at most; 0 = no cache); the unit's `factor_casetas` is still applied by the quote, the cache holds the car toll.

WhatsApp (Kapso) section **[26122010]**: `kapso_api_url` (Data, seeded `https://api.kapso.ai/meta/whatsapp/v24.0`), `kapso_phone_number_id` (Data), `kapso_api_key` (Password) configure the built-in outbound sender (`enfa_marketplace/kapso.py`); empty key = the server sends nothing and `notificar_cambio_estado_transportista` answers `notificado: false, motivo: sin_canal_salida`. `kapso_plantilla_aviso_transportista` (Data, optional approved Meta template; body parameters cliente, viaje, estado actual, estado reportado) and `kapso_plantilla_idioma` (Data, seeded `es_MX`) switch the notice from free text to a template. `mensaje_aviso_cliente_transportista` (Small Text, seeded with the default text) is the free text, placeholders `{cliente} {viaje} {origen} {destino} {estado_actual} {estado_reportado} {reporte} {siguientes}`.

Promoción por referidos **[26122201]**: `dias_promocion_por_referido` (Int, seeded 5; 0 disables crediting) and `tope_dias_promocion_referidos` (Int, seeded 0 = no cap) drive `enfa_marketplace/referidos.py` (tech spec 12.11). The referrer summary fields are Custom Fields on Customer and Supplier created by the patch `v1_2.promocion_referidos` (not fixtures): `custom_referidos_count`, `custom_dias_promocion_acumulados`, `custom_promocion_free_hasta`.

Invitaciones por WhatsApp **[26122203]**: `whatsapp_invitaciones` (Data, E.164 with +, never seeded: the Meta sandbox on the test site, the production line when Meta confirms), `mensaje_invitacion_whatsapp` (Data, seeded "Hola, quiero cotizar un flete") and `mensaje_compartir_invitacion` (Small Text, seeded) feed the Invitacion WhatsApp links and QR (tech spec 12.12); saving ENFA Settings with a change in any of them regenerates the active invitations.

Alta manual (puente) **[26122212]**: `whatsapp_aviso_alta_manual` (Data, E.164 with +, never seeded), `aviso_alta_manual_por_whatsapp` (Check, seeded off), `kapso_plantilla_aviso_alta_manual` (Data), `rol_aviso_alta_manual` (Link Role, seeded Operaciones), `horas_reaviso_alta_manual` (Int, seeded 24; 0 = no re-alert) and `mensaje_alta_manual_usuario` (Small Text, seeded) drive `enfa_marketplace/alta_manual.py` and the DocType Solicitud Alta Manual (tech spec 12.13).

Canales de WhatsApp **[26122216]**: the numbers live in `Canal WhatsApp` rows (E.164 with +, Meta ids, entorno, activo, aprobado); ENFA Settings only points at them: `canal_publico`, `canal_envios`, `canal_cotizador`, `canal_sandbox` (Link). `whatsapp_plataforma`, `kapso_phone_number_id` and `whatsapp_invitaciones` are legacy read-only fields, migrated into the rows by `v1_2.canales_whatsapp` and removed in a later commit (tech spec 12.14).

Bloqueo de números **[26122218]**: `intentos_bloqueo_whatsapp` (Int, seeded 3), `ventana_intentos_bloqueo_horas` (Int, seeded 24), `bloqueo_meta_habilitado` (Check, off until Meta approves the number), `intentos_solo_numeros_desconocidos` (Check, seeded 1 **[26122302]**: only numbers the system does not know count; a known one gets accion `omitir`) and `minutos_agrupacion_intentos` (Int, seeded 10 **[26122302]**: messages inside N minutes of the last counted attempt are one attempt, stored as `agrupado`; 0 = off) drive `enfa_marketplace/bloqueados.py` and the DocTypes Numero Bloqueado / Intento Numero WhatsApp (tech spec 12.15).

### 2.5 Viaje (unchanged since Phase 1)

`naming_series`, `cliente` (R), `fecha` (R), `status` (`Borrador/Abierto/Asignado/En Transito/Entregado/Cancelado`), `tipo_de_unidad`, `origen`, `destino`, `distancia_km`, `carga`, `cotizacion_flete` (RO), `cotizacion_aceptada` (Link Cotizacion Transportista, RO), `tarifa` / `moneda` / `transportista` / `vehiculo` (RO, fetched from `cotizacion_aceptada`), `rating`, `comentario`, `enfa_legacy_id`.

Note: on Viaje the status field is `status`, while on Cotizacion Flete it is `estado`. Both are BUILT; do not "fix" one without a patch.

P7 (2026-12-27) adds `conductor` (Link Driver, optional): see section 10.

### 2.6 Cotizacion Transportista and Carta Porte (unchanged)

Cotizacion Transportista: `viaje` (R), `status` (`Enviada/Aceptada/Rechazada`, RO), `transportista` (Supplier, R), `vehiculo` (Vehicle, R), `tarifa` (R), `moneda`, `observaciones`, `enfa_legacy_id`.
Carta Porte: `viaje` (R), `transportista` / `vehiculo` (fetched), `carga_*` and `descarga_*` (cliente, domicilio, ciudad, fecha, hora, contacto, telefono), `cantidad`, `peso_kg`, `valor`, `descripcion_mercancia`, `enfa_legacy_id`; P7 adds `conductor` (Link Driver, optional, follows the trip's driver): see section 10.

---

## 3. Retired names (migrate any code or SQL that still uses them)

| Retired (Phase 1 / Spec v2) | Current on main |
|---|---|
| `status` (Cotizacion Flete) | `estado` (+ `Expirada`) |
| `valida_hasta` | `vigencia_hasta` |
| `costo_por_km` | `costo_km_variable` |
| `costo_fijo_dia` (on the quote) | `costo_dia_fijo` |
| `casetas_base` | `casetas_ida_api` |
| `casetas` | `casetas_ida` |
| `dias` | `dias_ida` + `dias_regreso` + `dias_maniobra` |
| `costo_distancia` | part of `costo_ida` |
| `costo_dias` | `costo_fijo_ida` |
| `riesgo_retorno` | `costo_regreso_esperado` |
| `margen` | `margen_objetivo` |
| `precio` | `precio_sugerido` |
| `utilidad` | `utilidad_estimada` |
| naming `CF-.YYYY.-.#####` | `CPQ-.YYYY.-.#####` |
| `tipo_unidad`, `Tipo de Unidad Flete` (v1 spec) | `tipo_de_unidad`, DocType **Tipo de Unidad** |
| `Carga Precisa Settings` (v1 spec) | **ENFA Settings** |
| `customer` (v1 spec) | `cliente` |

Watch out: `costo_fijo_dia` still exists, but only in ENFA Settings as `costo_fijo_dia_default`. The quote uses `costo_dia_fijo`.

---

## 4. Calculation contract

Sources: `rates.py`, `CotizacionFlete.set_tarifas()`, `calcular_dias()`, `calcular()`. The JS mirror in `cotizacion_flete.js` must give the same numbers.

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

## 5. Data decisions (resolved, see 0.1)

| # | Item | Decision | Action | Owner |
|---|---|---|---|---|
| D1 | Days | Keep typed 2 + 2 on the reference quote; default `duracion_horas / 10` | none (code already does this) | — |
| D2 | Diesel | 26.98 MXN/L gross | set `Tipo de Unidad · Tortón · 3 ejes · precio_diesel = 26.98` on TEST | VM3 |
| D3 | Fuel economy | 2.5 km/L for now | revisit with fleet fuel logs | business |
| D4 | Operating days | 24 | none | — |
| D5 | Driver cost | base 800/day + 0.50/km bonus, both kept | none | — |
| D6 | Other 10 unit types | still open: load profiles or accept the ENFA Settings fallback | — | business |

## 6. Proposed changes (needed by dashboard, report, dimension)

### 6.1 P1: approved 2026-12-13

| # | DocType | Change | Why |
|---|---|---|---|
| P1-1 | Viaje | `company` (Link Company, **reqd**). Set it in `CotizacionFlete.crear_viaje()` from the quote and in the Phase 3 portal flow. | Company filter on every card and chart; dimension company check. |
| P1-2 | Viaje | `precio_cotizado`, `costo_cotizado` (Currency, RO). Copy them in `crear_viaje()` from the quote's `precio_sugerido` and `costo_total`. **`costo_cotizado` is our estimated cost, never the carrier `tarifa`.** | Estimated-vs-actual variance needs a frozen baseline. |
| P1-3 | Viaje | Add `Cerrado` to `status` (after `Entregado`) and `fecha_cierre` (Date, set on the change to `Cerrado`). | The report and margin cards count only closed trips whose costs are complete. |
| P1-4 | — | Decide that **Viaje** is the trip of record versus VSD Fleet MS "Trips" on the same server. | Still open. An accounting dimension points to one DocType. |

Phase 3 overlap (branch `feat/portal-workflows` at `5341662`, unmerged at the time of writing):
- It already adds `Viaje.company`, but **not required**. P1-1 makes it required, so a patch must fill existing trips first.
- It adds `Viaje.precio_cliente` (fetched from `cotizacion_aceptada.precio_cliente`), `Viaje.sales_order` and `Viaje.purchase_order`. It also adds custom fields `custom_viaje` on Sales Order and Purchase Order, and `custom_transportista` on Vehicle.
- `precio_cliente` (marketplace price shown to the customer from the carrier bid) and `precio_cotizado` (snapshot of our own quote) are different numbers; keep both. The review will confirm what `precio_cliente` is computed from.
- When the "Viaje Flete" accounting dimension is created, Sales Order / Purchase Order (and their items) get a `viaje_flete` field next to `custom_viaje`. Decide one source of truth: keep `custom_viaje` on the header and auto-copy it into `viaje_flete`, or drop `custom_viaje`.

Built since Spec v2 (no longer proposed): `company` on Cotizacion Flete; `Expirada` with its daily job; per-unit rates (Tipo de Unidad profile); the risk slider.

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

## 8. Questions for VM3 / Bunny (answered items closed)

1. ~~Approve P1-1 … P1-3?~~ Approved.
2. ~~D1–D5?~~ Decided (Section 5); D2 data update pending on TEST.
3. ~~`costo_cotizado` definition?~~ The quote's `costo_total`.
4. ~~Align `estado` / `status`?~~ No; keep both.
5. Phase 3: reconcile `Viaje.company` (make it reqd), `precio_cliente` vs `precio_cotizado`, and `custom_viaje` vs the future `viaje_flete` dimension (Section 6.1). The full review follows the merge.
6. Open: P1-4 (Viaje vs VSD Fleet MS as trip of record), D6 (profiles for the other 10 unit types).

---

## 9. Landing pages: field-contract deltas (2026-12-24 → 2026-12-28)

Branch `feat/v5-marketplace`, PRs #3 … #14 (tech_spec_v6 section 16). Two mechanisms put a custom field on a site: **fixture** = a record of `enfa_marketplace/fixtures/custom_field.json` (listed by name in the `fixtures` filter of `hooks.py`), imported by `bench migrate` after the patches and by `install_app`; **patch** = created in code with `create_custom_fields(update=False)`, which runs before the fixtures on a migrate. Where both apply, the patch creates the field only when it is missing (a fresh migrate needs it before its backfill) and the fixture is the definition of record. No Property Setter is shipped.

### 9.1 Lead

| Fieldname | Type | Options / default | Origin | Mechanism | Written by |
|---|---|---|---|---|---|
| `custom_origen_widget` | Select | `Widget` / `WhatsApp` / `Portal` / **`Landing`** (default `Widget`) | option added by P1 (`60385d0`) | fixture (the option list of the existing field; a migrate updates it) | `registrar_contacto` writes `Landing` on a new Lead; first-touch on an existing one (repeat rules below) |
| `custom_perfil_landing` | Select | `` / `Necesito transporte` / `Soy transportista` | P1 | fixture | `registrar_contacto`; first-touch: written only while empty |
| `custom_cargas_4_semanas` | Select | `` / `1` / `2-10` / `11-30` / `Más de 30` | P1 | fixture | `registrar_contacto`; updated to the latest when the submission carries one (the current need; carrier submissions carry none) |
| `custom_aviso_aceptado` | Link `Aviso Privacidad` | | P1 | fixture | `registrar_contacto`: the published notice accepted; updated on every submission (consent evidence) |
| `custom_aviso_aceptado_en` | Datetime | | P1 | fixture | `registrar_contacto`; updated with the newest timestamp on every submission (consent evidence) |
| `custom_utm_original` | Small Text, read-only | raw UTM JSON: `utm_source` / `utm_medium` / `utm_campaign` / `ref` 80 characters each, `utm_content` 140 (500 in all) | P1 | fixture | `registrar_contacto`: first touch kept, later visits merge key by key (stored keys win) |

Unchanged definitions (12.5 / 12.7) the form also feeds: `custom_transportista_slug` receives the carrier page's slug through `public.registrar_lead` on a new Lead and is first-touch on an existing one, so a repeat from the platform home (no slug) never erases the carrier; `custom_folio_cotizacion` is not written by the landing form and is never blanked.

**Repeat submission on an existing Lead (owner decision 1 = (b), decided in instructions-26122618; `api/public.py` `registrar_lead`, `PRIMER_TOQUE`):** the visitor is matched by WhatsApp (`mobile_no`), else by e-mail.

| Field | On a repeat submission |
|---|---|
| `custom_origen_widget`, `custom_transportista_slug`, `custom_perfil_landing` | first-touch: written only while empty; a submission from the platform home (no slug) never erases the carrier slug |
| `utm_source`, `utm_medium`, `utm_campaign`, `utm_content` | first-touch, as before (the three Links only when the master record exists; no matching source → UTM Source `Landing ENFA`) |
| `custom_utm_original` | merged key by key, stored keys winning |
| `custom_aviso_aceptado`, `custom_aviso_aceptado_en` | updated to the latest (consent evidence) |
| `custom_cargas_4_semanas` | updated to the latest when the submission carries one (current need) |
| `email_id` | takes a newly provided address unless another Lead already holds it; a timestamped Comment records the replaced address |
| `mobile_no`, `whatsapp_no` | kept (dedup by mobile finds the stored number); a known e-mail with another WhatsApp gets a timestamped Comment, and a Lead without any number takes the one received |
| `custom_folio_cotizacion` | never blanked by the landing; the quote forms move it to the newest folio |
| `first_name` | not changed |

The quote forms and the widget share `registrar_lead`, so their attribution fields follow the same first touch.

### 9.2 Supplier

| Fieldname | Type | Options / default | Origin | Mechanism | Notes |
|---|---|---|---|---|---|
| `custom_destacado` | Check | "Destacado en portada" | P1 | fixture + patch `v1_3.pagina_transportista_inicial` | P5 featured carriers (at most `Landing Plataforma.max_destacados`); staff only |
| `custom_constancia_fiscal` | Attach | | P1 | fixture + patch v1_3 | a **private** File written by `subir_documento_verificacion`; never rendered |
| `custom_permiso_sict_numero` | Data | | P1 | fixture + patch v1_3 | never rendered |
| `custom_permiso_sict_documento` | Attach | | P1 | fixture + patch v1_3 | private File, never rendered |
| `custom_verificacion_estado` | Select, read-only | `Sin verificar` / `En revisión` / `Verificado` / `Rechazado`, default `Sin verificar` | P1 | fixture + patch v1_3 (+ backfill to `Sin verificar`) | changed only by the P4b endpoints; the `validate` hook refuses state changes by non-staff and resets the state when the reviewed data changes; source of the public badge |
| `custom_verificacion_motivo` | Small Text | | P1 | fixture + patch v1_3 | rejection / revocation reason |
| `custom_verificado_por` | Link User, read-only | | P1 | fixture + patch v1_3 | stamped by `verificar`, cleared by a reset or a revocation |
| `custom_verificado_en` | Datetime, read-only | | P1 | fixture + patch v1_3 | same |

Pre-existing public-page and operation fields the landing reads (fixtures of 12.3 / 12.4, unchanged): `custom_slug`, `custom_plan` (`Gratis` / `Pro` / `Premium`), `custom_public_enabled`, `custom_descripcion_publica`, `custom_logo`, `custom_color`, `custom_whatsapp_publico`, `custom_widget_grace_until`, `custom_operacion_cargada`, `custom_plantilla_version`, `custom_horario` (Table `Horario Transportista`), `custom_cobertura` (Table `Cobertura Transportista`). Private and never public: `custom_whatsapp`, `custom_clabe`, `custom_curp`, `tax_id` (validated for the verification, never shown), the two documents, `Ruta Transportista.tarifa_base` / `notas`, `Vehicle.license_plate`.

### 9.3 User

| Fieldname | Type | Origin | Mechanism | Notes |
|---|---|---|---|---|
| `custom_transportista` | Link Supplier | patch `v1_2.transportista_admin` (not a fixture) | patch; PR #5 (`v1_4.usuario_transportista_permlevel`) moves it to **permlevel 1** and adds the System Manager permlevel-1 write rule when a site lacks it, with an audit row in Error Log | the landing and the operation page resolve the carrier from the Supplier's Portal Users (PR #6), never from this field |

### 9.4 Standard Singles touched by the landing patches (values, not fields)

| Single.field | Value | Set by | Rule |
|---|---|---|---|
| `Website Settings.home_page` | `inicio` | patch `v1_5.plataforma_inicio` (P5) | only when empty or `login`; guests only (signed-in users keep `me`) |
| `Website Settings.app_name` | `ENFA` | patch v1_5 | only when empty or `Frappe`; `app_logo` is the owner's (Q6) |
| `System Settings.language` | `es` | by hand on TEST (P2-fix) | production gate: no patch sets it |
| `System Settings.only_allow_system_managers_to_upload_public_files` | `0` | Frappe default | N12: the editor's image uploads are public files by a portal user |

### 9.5 App DocTypes added (JSON in `enfa_marketplace/doctype/`, module ENFA Marketplace, P1)

| DocType | Kind | Purpose |
|---|---|---|
| `Pagina Transportista` | document, one per Supplier | draft, state machine, published snapshot (fields in tech_spec_v6 16.3) |
| `Foto / Cliente / Testimonio / Pregunta Pagina Transportista` | child tables | gallery, client logos (with `consentimiento`), testimonials (with `consentimiento`), FAQ |
| `Landing Plataforma` | Single | the platform home's content and rules |
| `Menu Landing`, `Paso Landing`, `Servicio Landing`, `Mencion Medio`, `Red Social Landing` | child tables | menu rows (label, destination, visible_en, tipo), steps, services (two audiences), media mentions, social links |

Patches (all `post_model_sync`, idempotent): `v1_3.pagina_transportista_inicial` (P1; also run by `install.after_install`), `v1_4.usuario_transportista_permlevel` (#5), `v1_4.contacto_permiso_rol_all` (#7), `v1_4.logo_pagina_transportista_legado` (P4), `v1_5.plataforma_inicio` (P5; also run by `after_install`).

### 9.6 Plan caps read by the controller and the renderers

| Plan | `galeria` | `clientes` | `testimonios` | FAQ | routes section |
|---|---|---|---|---|---|
| Gratis | 3 | 0 | 0 | no | no |
| Pro | 12 | 8 | 6 | no | yes |
| Premium | 24 | 16 | 12 | yes | yes |

Row text limits checked in Spanish before Frappe's own length errors: photo description 120, client name 80, testimonial author 60 / company 80 / text 400, question 140 / answer 600; `titulo_hero` 80, `subtitulo_hero` 200, `quienes_somos` 1500. Downgrade rule OD-2: existing rows beyond a smaller plan's cap are kept and only new rows are refused; the public page renders at most the current cap.


## 10. Drivers (P7): field-contract deltas (2026-12-27, `feat/conductores`, PR #17, merged 2026-12-28 as `d2fe0fe`; tech spec 17)

### 10.1 Driver (ERPNext) — Custom Fields by patch `v1_6.conductores` (not fixtures)

| Field | Type | Where | Source | Notes |
|---|---|---|---|---|
| `custom_rfc` | Data (13) | after `cell_number` | patch + `install.after_install` | RFC of the driver (12 or 13 characters, `verificacion.normalizar_rfc` / `rfc_valido`). Never published. |
| `custom_apto_medico_vence` | Date | after `expiry_date` | patch + `install.after_install` | EXPIRY DATE of the medical fitness only; the medical document is health data and is never stored. Missing or past → blocks the assignment; within 30 days → warning. |

Standard Driver fields the app relies on: `full_name` (required), `status` (Active / Suspended / Left; the portal shows Activo / Suspendido / Baja, values unchanged), `transporter` (Supplier: the owning carrier), `cell_number` (E.164 with +), `license_number`, `issuing_date`, `expiry_date` (missing or past → blocks; within 30 days → warning), child `Driving License Category` (`class` free text, `description`, `issuing_date`, `expiry_date`). Permissions: Custom DocPerm rows System Manager (read / write / create / delete) and Operaciones (read / write / create); carriers hold none and use the portal endpoints (owner-checked, `ignore_permissions`).

### 10.2 Viaje and Carta Porte

| DocType | Field | Type | Notes |
|---|---|---|---|
| Viaje | `conductor` | Link Driver, optional (JSON, after `vehiculo`) | Validated only when it changes: the trip's awarded carrier's driver, Active, licence / medical / categories dated and current (`conductores.validar_asignacion`). Clearing is always allowed. Older trips save without one. |
| Carta Porte | `conductor` | Link Driver, optional (JSON, after `vehiculo`) | Defaults to the trip's driver; must match it when both are set; a trip without a driver accepts the carta's own after the same assignment rules, checked only when the carta's driver or its trip changes, so a saved carta keeps saving when its driver expires or leaves later (review F2 / N1); follows the trip's driver when it is assigned or changed later (`Viaje.on_update`). |

### 10.3 ENFA Settings

| Field | Type | Default | Notes |
|---|---|---|---|
| `exigir_conductor` | Check | 0 | At 1, a trip awarded at or after `exigir_conductor_desde` cannot move past Adjudicado without a driver: `{"error": "conductor_requerido"}` from `api.transportista.avanzar_estado_operativo` (portal and WhatsApp) and the same refusal on the `/viajes-abiertos` buttons (review F1). At 0 the move goes on; the portal answer carries an `avisos` entry `sin_conductor` and the /operacion row shows a visible warning (review F4); portal only: the WhatsApp answer is unchanged and the `/viajes-abiertos` buttons move with no warning. Stays 0 until the Kapso reply exists. |
| `exigir_conductor_desde` | Datetime, read-only | empty | Stamped by the controller when `exigir_conductor` is switched on; cleared when switched off. An empty Single Datetime reads back as `0001-01-01` through `get_single_value`: read the Single document and treat a year before 2000 as unset. |

### 10.4 Licence categories (`conductores.CATEGORIAS`, landing spec 16.3)

| Class | Description | Validity |
|---|---|---|
| B | Carga federal, salvo doble articulado y materiales peligrosos | 4 years |
| C | Camiones de dos y tres ejes (rabón, tortón), sin materiales peligrosos | 4 years |
| E | Doble articulado o materiales peligrosos | 2 years |

Stored in ERPNext's `Driving License Category` rows (`class` is free text; the app accepts only B / C / E and writes the description). A category sent with an issuing date and no expiry gets issuing date + validity; a class sent without dates keeps the stored dates (review F5); an expired category blocks the assignment and one within 30 days warns (review note). Unticking a category in the form removes its row and its dates on save (the form says so).

### 10.5 Gates and out of scope

The published Aviso Privacidad must cover driver data before any real driver is entered (TEST has none). The Kapso workflow reply for `conductor_requerido` must exist before `exigir_conductor` is switched on. Out of scope: driver login, driver job board or app, GPS, a customer-facing driver name, the public count of drivers with a current federal licence.

## 11. Carrier admin workspace (Phase 2A shell, 2026-12-31, `feat/carrier-admin-shell`; tech spec 18)

No field added or changed. Fields the shell reads (all existing):

| Field | Read for | Rule |
|---|---|---|
| `Supplier.custom_logo` | sidebar logo, first choice | public URL only (`api.public._imagen_publica`); it is the approved copy the page editor writes on approval (9) |
| `Pagina Transportista.logo` | sidebar logo, fallback | public URL only; the record is named after the Supplier |
| `Supplier.supplier_name` | brand text when there is no logo; header title | not the ERPNext Company |
| `User.full_name` | header name | read-only in Frappe, derived from first, middle and last name |
| `User.user_image` | header avatar | public URL only; initials when empty or private |
| `Portal User` (child of Supplier) | carrier identity | `portal.get_party("Supplier")`: the user has a row on the Supplier; no role involved |

Portal Settings rows are read, never written: for a carrier, the rows with role Supplier whose route is not one of this app's `standard_portal_menu_items` are dropped from `sidebar_items` at render time (tech spec 18.4).

## 12. Carrier admin workspace, Phase 2B-1: field-contract deltas (2026-12-31, `feat/carrier-admin-data`; tech spec 19)

### 12.1 Viaje (DocType JSON)

| Field | Type | Notes |
|---|---|---|
| `caja` | Data (60) | trailer id, optional, carrier-captured; empty on the existing trips |
| `fecha_carga_hora` | Datetime | optional; fallback `Carta Porte.carga_fecha` + `carga_hora` (`gastos.fechas_operativas`) |
| `fecha_descarga_hora` | Datetime | optional; fallback `Carta Porte.descarga_fecha` + `descarga_hora` |
| `gastos` | Table `Gasto Viaje` | per-trip costs; carrier writes only through `api.gastos` |
| `hubo_incidencias` | Select: empty / No / Sí | closing answer |
| `incidencia_tipo` | Select: empty / Faltante de origen / Devolución / Rechazo / Otro | shown when Sí |
| `incidencia_rechazo_tipo` | Select: empty / Daño / Código cambiado / Sobrante / Otro | shown when Rechazo |
| `incidencia_detalle` | Small Text | required only for Otro, top level or under Rechazo (Ruling 3) |
| `incidencia_comentario` | Small Text | optional, always available, with or without incidencias (Ruling 3) |
| `cerrado_por` | Link User, read-only, no copy | who closed: carrier from the panel, or staff from the panel or the Desk; cleared when the trip leaves Cerrado (Ruling 4) |
| `cerrado_por_transportista_en` | Datetime, read-only, no copy | stamped by `api.cierre.cerrar_viaje` only when a carrier closes; a staff close leaves it empty (Ruling 4) |
| `documentos` | Table `Documento Viaje` | evidencias / facturas / otros; private Files attached to the trip |

### 12.2 New child DocTypes

| DocType | Fields |
|---|---|
| `Gasto Fijo Transportista` | `concepto` Select (Seguro / Pagos / Permisos / Depreciación / Otro, R), `descripcion` Data (140), `importe_mensual` Currency (no default), `notas` Small Text |
| `Gasto Nomina Transportista` (not a child; own DocType, permissions System Manager only, Ruling 5) | `transportista` Link Supplier (R), `concepto` Select (Salario / IMSS base, R), `descripcion` Data (140), `importe_mensual` Currency (no default), `notas` Small Text |
| `Gasto Viaje` | `concepto` Select (Llantas / Mantenimiento / Refacciones / Combustible / Casetas / Viáticos / Comidas / Otro, R), `modo` Select (Subestimado / Realista / Conservador / Exacto), `importe` Currency (no default), `notas` Small Text, `capturado_por` Link User (RO), `capturado_en` Datetime (RO) |
| `Documento Viaje` | `tipo` Select (Evidencia / Factura / Otro, R), `archivo` Attach, `archivo_file` Link File (RO, the exact File record, D4), `nombre_archivo` Data (140, sanitised), `nota` Small Text, `subido_por` Link User (RO), `subido_en` Datetime (RO) |

### 12.3 Custom Fields (fixtures)

| Field | Type | Where | Notes |
|---|---|---|---|
| `Supplier.custom_permitir_multi_transportista` | Check, default 0 | after `portal_users` | carrier policy of the L3 rule |
| `Portal User.custom_permitir_multi_transportista` | Select: empty / No / Sí | after `user`, in the Portal Users grid | per-user, per-carrier override (empty inherits) |
| `Supplier.custom_section_gastos_fijos` | Section Break (collapsible) | after `custom_cobertura` | "Gastos fijos (panel del transportista)" |
| `Supplier.custom_gastos_fijos` | Table `Gasto Fijo Transportista` | after the section | never prefilled |
| `Supplier.custom_km_por_dia` | Int | after `custom_gastos_fijos` | km of distance that stand for one day of fixed costs; empty (0) inherits ENFA Settings (Ruling 2) |
| `Supplier.custom_gastos_nomina_nota` | HTML (static text) | after `custom_km_por_dia` | tells the staff that Salario / IMSS base live in `Gasto Nomina Transportista` |
| `Portal User.custom_km_por_dia` | Int | after `custom_permitir_multi_transportista`, in the grid | per-user override of the Supplier's km/day; empty inherits (Ruling 2) |

### 12.3b ENFA Settings (DocType JSON, Single)

| Field | Type | Notes |
|---|---|---|
| `km_por_dia_default` | Int, default 500 | section "Panel del transportista"; the last step of the km/day inheritance (row > Supplier > this); 500 in code while the record was never saved |

### 12.4 Rules

Revenue of a trip for its carrier, "Ingreso por viaje": `tarifa − comision_monto` (Marketplace) or `tarifa` (Reseller); `precio_cliente` is never used. While `Configuracion Plataforma.mostrar_comision_transportista` is off the carrier payloads carry only the net (`ingreso`); on, `tarifa` and `comision_monto` are added (Ruling 1). Proration of the fixed monthly total: by days (`fecha` to `fecha_entrega`, inclusive, / 30); only without days, by distance (`distancia_km` / `km_por_dia` days, inherited Portal User row > Supplier > ENFA Settings, 500 while empty) with the note "estimado por km; faltan fechas"; else none (Ruling 2). Amounts: well-formed, finite, non-negative decimals up to 100,000,000; anything else → 400 before saving; a blank amount is stored as 0 and never counts as captured; profitability is None until a row above 0 exists (D3). Saving without `filas` leaves the rows untouched; an explicit `[]` clears them (D2). Fixed costs: Seguro / Pagos / Permisos / Depreciación / Otro on the Supplier table, Salario / IMSS base in `Gasto Nomina Transportista` (System Manager only; the carrier through `api.gastos`; Operaciones never reads a salary, Ruling 5). After Cerrado or Cancelado the carrier only reads and downloads; System Manager may correct with a timeline note and the Version diff; `cerrado_por` on the closing transition only (never filled by a later save, N1), `cerrado_por_transportista_en` only for a carrier's close (Ruling 4); `asignar_conductor` refuses Cerrado and Cancelado trips (Ruling 4 extension). Crafted input → 400, never 500: km/day below 0 (N2), non-text values in text fields, integers too large for a float, numeric or date text over 40 characters, timezone-bearing date-times (the API takes naive local date-times), non-text ids; file names are cut at 140 characters and 200 bytes (N3). `costo_cotizado` / `precio_cotizado` are the platform's baseline, not a carrier cost. Nothing is backfilled on the existing trips.


## 13. Carrier admin workspace, Phase 2B-2: field-contract deltas (2026-12-31, `feat/carrier-admin-fletes`; tech spec 20; the fix commit of instructions-26123103 included)

No field, DocType, fixture, Web Form or Single value added or changed. Fields the Fletes UI reads (all existing):

| Field | Read for | Rule |
|---|---|---|
| `Viaje.status`, `estado_operativo`, `cotizacion_aceptada` | the bucket (Option C) and the sub-state | Borrador / Cancelado excluded; an unawarded trip is nobody's |
| `Viaje.transportista` | ownership of the lists | fetched from the accepted bid; the detail and the move re-check through `viaje_del_transportista` |
| `Viaje.conductor`, `vehiculo`, `caja` | Operador, Tracto, Caja | the driver selector lists own drivers only and disappears on Cerrado / Cancelado |
| `Viaje.fecha_carga_hora`, `fecha_descarga_hora`; `Carta Porte.carga_*`, `descarga_*` | the two date-times with their source | saved as local naive date-times; the empty string clears |
| `Viaje.gastos`, the Supplier and payroll fixed costs, `distancia_km`, `fecha`, `fecha_entrega` | Costo and Rentabilidad (`gastos.rentabilidad`) | never `costo_cotizado`, `precio_cotizado` or `precio_cliente` |
| `Viaje.tarifa`, `comision_monto`, `tier` | Ingreso por viaje (the net), on the detail and on «Mis viajes asignados» of `/viajes-abiertos` | `tarifa` and `comision_monto` leave only while `Configuracion Plataforma.mostrar_comision_transportista` is on (Option A, instructions-26123103: the same rule on every carrier-facing price surface) |
| `Cotizacion Transportista.tarifa`, `comision_estimada` | the «Cotizado» pill and «Mis cotizaciones» of `/viajes-abiertos`; the fee preview of the bid form | Option A: only `ingreso` (tarifa − comision_estimada) while the fee is hidden; tarifa, fee and ingreso when shown; the preview answers `{"mostrar": false}` to everyone while hidden |
| `Viaje.documentos` | the document list, uploads and downloads | no URL in the payload; at most 30 rows per trip |
| `Viaje.hubo_incidencias`, `incidencia_*`, `fecha_cierre`, `cerrado_por`, `cerrado_por_transportista_en` | the closing block | read-only once Cerrado |
| `Viaje Estado Log` (the Adjudicado row) | the driver rule on the lists (`conductor_requerido`) | the award time against `ENFA Settings.exigir_conductor_desde` |
| `Vehicle.custom_transportista` | the carrier of a bid placed by a user with several carriers | must be one the L3 rule allows (`portal.transportista_por_vehiculo`) |

Rules added: at most 30 document rows per trip (`api.cierre.MAX_DOCUMENTOS`; the next upload → 400); `0000-00-00` / `0001-01-01` dates → 400 (R1); a lone surrogate in any text, amount, date, km/day or file name → 400 (R2); `slug` on `actualizar_estado_operativo`, `actualizar_estado_viaje`, the Cotizar Viaje option endpoints and `/viajes-abiertos`; a bid of a user with several carriers takes the chosen vehicle's carrier. Fix commit (instructions-26123103): fixed costs alone are not a capture (Costo and Rentabilidad keep the empty state until a per-trip row above zero exists, F2); a cancelled trip's detail row exists without a bucket (F1); unsaved cost rows survive «Guardar datos» and the reloading actions ask first (F3); a lone surrogate in a trip id, state, nota, slug, vehicle, driver id or the driver form → 400 (R2 extended).


## 14. Carrier admin workspace, Phase 2C: field-contract deltas (2027-01-01, `feat/carrier-admin-cotizaciones`; tech spec 21)

No field, DocType, fixture, Web Form or Single value added or changed. Fields the Cotizaciones Abiertas block reads or writes (all existing):

| Field | Read for / written by | Rule |
|---|---|---|
| `Cotizacion Flete.custom_transportista_slug`, `estado`, `docstatus` | Source A: the carrier's own open quotes | submitted rows with the carrier's `Supplier.custom_slug` and `estado` Enviada or Cotizada; newest first, 200 at most |
| `Cotizacion Flete.custom_origen_publico` | the channel tag (Widget → "Plugin", Portal, WhatsApp) | the owner's derivation rule: the stamp, else a slug → Widget, else Portal; the WhatsApp bot now stamps WhatsApp (`api.whatsapp.cotizar_y_crear_viaje`); WhatsApp rows hidden behind the Pro key `whatsapp_cotizaciones` and the flag `cotizaciones.WHATSAPP_VISIBLE` (off) |
| `Cotizacion Flete.custom_folio_publico`, `origen`, `destino`, `fecha_viaje`, `tipo_de_unidad`, `carga`, `distancia_km`, `vigencia_hasta`, `viaje`, `creation` | the row | never `precio_sugerido`, `costo_*`, `precio_cliente` or `cliente` |
| `Viaje.status`, `fecha_limite_cotizacion`, `cotizacion_flete`, `transportista_slug` | the "Cotizar" action (Abierto and before the deadline) and `canal_de_viaje` | the action never touches `status` or `cotizacion_aceptada` |
| `Cotizacion Transportista.viaje`, `transportista`, `vehiculo`, `tarifa`, `observaciones`, `status`, `comision_estimada` | written by `api.cotizaciones.cotizar` (a new Enviada bid, or the carrier's own open bid updated); read for "Cotizado" | `tarifa` and `comision` leave only while `Configuracion Plataforma.mostrar_comision_transportista` is on; `ingreso` = tarifa − comision_estimada always (Option A) |
| `Supplier.custom_plan` | the Pro key `whatsapp_cotizaciones` of `api.public.features_por_plan` | `false` on Gratis, `true` on Pro / Premium; not a field, a code constant |
| `Vehicle.custom_transportista` | the inline form's vehicle options and the bid's vehicle check | the carrier's own vehicles only; another carrier's vehicle → 400 |

Rules added: a lone surrogate in `viaje`, `slug` or `vehiculo` of `portal.comision_para_tarifa` → 400 before any lookup (flag on or off); the Cotizar Viaje web form's folder script passes `?slug=` to its option endpoints and the fee preview and returns to `/viajes-abiertos?slug=…` (no Web Form change); the flete detail's unsaved-changes mark covers Caja and the dates ("Datos sin guardar") and follows the real difference from the saved cost rows.


## 15. Carrier admin workspace, Phase 2D: field-contract deltas (2027-01-01, `feat/carrier-admin-inicio`; tech spec 22)

No field, DocType, fixture, Web Form or Single value added or changed; nothing is written. Fields the Inicio dashboard reads (all existing):

| Field | Read for | Rule |
|---|---|---|
| `Viaje.transportista`, `cotizacion_aceptada`, `status`, `estado_operativo` | the buckets as query conditions (`inicio.condicion_bucket`, the twin of `fletes.bucket`: En espera / En curso / Terminado, Borrador and Cancelado excluded, legacy rows by status) | counts are queries, never a capped list's length |
| `Viaje.fecha_carga_hora`, `fecha` | Fletes de hoy | the own loading date-time within today, else (no capture) the trip date today; no Carta Porte fallback |
| `Viaje.fecha_cierre`, `fecha_entrega`, `fecha`, `hubo_incidencias`, `incidencia_tipo` | Terminados recientes | the last 30 days by `COALESCE(fecha_cierre, fecha_entrega, fecha)`; the incidencia badge when `hubo_incidencias` = Sí |
| `Viaje.origen`, `destino`, `conductor`, `vehiculo`, `caja`, `modified`, `creation` | the rows | as in the 2B-2 lists; never `tarifa`, `comision_monto` or `precio_cliente` in a row |
| `Gasto Viaje.importe` (child of `Viaje.gastos`) | the Rentabilidad gate | a trip counts with a row above zero (D3, F2); the count is a query |
| `Viaje.tarifa`, `comision_monto`, `tier`, `distancia_km`, `fecha_entrega`; `Supplier.custom_gastos_fijos`, `Gasto Nomina Transportista`, `custom_km_por_dia`, `Portal User.custom_km_por_dia`, `ENFA Settings.km_por_dia_default` | `gastos.rentabilidad` per captured trip (19) | "Ingreso por viaje" = tarifa − comision_monto (Marketplace) or tarifa (Reseller); `tarifa` and the fee surface only while `Configuracion Plataforma.mostrar_comision_transportista` is on; never `precio_cliente`, `costo_cotizado`, `precio_cotizado` |
| `Cotizacion Flete.*` of section 14 and `Viaje.status` of the quote's trip | Cotizaciones abiertas (count and newest) | a quote whose trip is Cancelado is out; hidden WhatsApp rows filtered before the limit (`cotizaciones.consulta`, `contar`) |

External source: the PETROIntelligence page `https://petrointelligence.com/api/api_precios.html?consulta=nac`, opened through a new-tab link (`rel="noopener noreferrer"`). The iframe (`sandbox="allow-scripts allow-same-origin"`, titled, `referrerpolicy="strict-origin-when-cross-origin"`) renders only while `inicio.PETRO_IFRAME_HABILITADO` is on, after the provider authorises our domains (tech spec 16.7 and 22.7, review of PR #24): it then receives our origin as referrer, the only data of ours that leaves to it.

Review fixes of PR #24 (2027-01-01, no field changed): the Rentabilidad payload carries, per row, `motivo` / `motivo_txt` / `costo_parcial` and, per block, `sin_calculo` / `sin_prorrateo` (a captured trip without dates or km cannot prorate its fixed costs; note a); the En curso count per state groups `estado_operativo` NULL and '' as one legacy group (note c).

## 16. Carrier admin workspace, Phase 2E: field-contract deltas (2027-01-02, `feat/carrier-admin-gastos`; tech spec 23)

No field, DocType, fixture, Web Form or Single value added or changed. What the Gastos page and the live Gastos block read and write (all existing, through the 2B-1 endpoints of tech spec 19.3):

| Field | Read / written for | Rule |
|---|---|---|
| `Supplier.custom_gastos_fijos` (child `Gasto Fijo Transportista`: `concepto`, `descripcion`, `importe_mensual`, `notas`) | the fixed-costs form, general concepts | written only through `api.gastos.guardar_gastos_fijos` (own Supplier; another carrier 403); amounts never prefilled; a stored 0 shows empty; rows left entirely empty are not sent |
| `Gasto Nomina Transportista` (`transportista`, `concepto` Salario / IMSS base, `descripcion`, `importe_mensual`, `notas`) | the same form, payroll concepts | System Manager only as a DocType (Ruling 5); the carrier reads and writes its own rows through the same endpoint, which presents one list |
| `Supplier.custom_km_por_dia`, `Portal User.custom_km_por_dia`, `ENFA Settings.km_por_dia_default` | not on the page | `km_por_dia` is never sent by the page (omitted, the endpoint keeps it); it surfaces only in the Rentabilidad fallback note |
| `Viaje.transportista`, `cotizacion_aceptada`, `status`, `estado_operativo`, `origen`, `destino`, `fecha`, `fecha_entrega`, `fecha_cierre`; `Viaje.gastos` (`Gasto Viaje.importe`) | the trips' capture state and the counts | `fletes.filas` rows (no money), `gastos.capturado_viaje` / `variable_viaje` per listed trip, the counts by query (`inicio.contar`, `inicio.viajes_con_gastos`); never `precio_cliente`, `costo_cotizado`, `precio_cotizado`, `tarifa`, `comision_monto` |
| `Cotizacion Transportista` of the carrier's open bid (`status`, `tarifa`, `comision_estimada`) | the 4a button | read as in 2C (`cotizaciones.mi_cotizacion`: only the net while the fee is hidden); the update goes through `api.cotizaciones.cotizar` |

Carries 4b, 6 and 7 change page scripts only (no field).
