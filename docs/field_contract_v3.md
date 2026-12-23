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

### 2.6 Cotizacion Transportista and Carta Porte (unchanged)

Cotizacion Transportista: `viaje` (R), `status` (`Enviada/Aceptada/Rechazada`, RO), `transportista` (Supplier, R), `vehiculo` (Vehicle, R), `tarifa` (R), `moneda`, `observaciones`, `enfa_legacy_id`.
Carta Porte: `viaje` (R), `transportista` / `vehiculo` (fetched), `carga_*` and `descarga_*` (cliente, domicilio, ciudad, fecha, hora, contacto, telefono), `cantidad`, `peso_kg`, `valor`, `descripcion_mercancia`, `enfa_legacy_id`.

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
