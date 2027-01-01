# Landing pages — P6 QA report (2026-12-26)

| | |
|---|---|
| Branch / commit | `feat/landing-p6` from `feat/v5-marketplace` @ `562e63b0a6ab33262ea51d1a1ffabd601eb6b960` (P5 merged). P6 adds docs and QA evidence only; the app code is identical to `562e63b`. |
| TEST | `enfa-test` on VM3 (port 8005, served head `562e63b`). Read-only: GETs, no form submitted, no record changed; three server-created sessions (demo carrier owner, Administrator, an Operaciones user) were used for the signed-in checks and deleted afterwards. |
| Lab | `enfa-fresh` (Frappe 16.17.5, Python 3.14, `allow_tests`) for the suites; plain Python for `test_colores`; Lighthouse 13.9.1 with Chromium 140 (Playwright's) on VM3 against the TEST development server; Playwright for the screenshots. |
| Scope reference | landing spec 11 (security checklist) and 12.1 / 12.2 (QA); tech_spec_v6 section 16; field_contract_v3 section 9. |

## 1. Automated suites

**Whole app suite, enfa-fresh, at the P5 head** (tree identical to the merged `562e63b`):

```
START 2026-12-26 15:08:00 code=d2d7473da76c3f453a58601954bdfec6aeb5f809 branch=feat/landing-p5 dirty_files=0 site=enfa-fresh.localhost
(tree identical to 562e63b0a6ab33262ea51d1a1ffabd601eb6b960 after the squash)
Ran 353 tests in 350.644s
OK (skipped=1)
EXIT 0
```

The run on the P6 commit itself (docs only) is recorded in the PR comment.

**`test_colores` in plain Python** (`python3 enfa_marketplace/tests/test_colores.py`, no Frappe, no site), 2026-12-26:

```
OK test_defaults
OK test_3digit_normalized
OK test_empty_means_enfa_default
OK test_invalid_rejected
OK test_low_contrast_rejected
OK test_contraste_ratio
OK test_button_text_better_contrast
OK test_full_resolve_shape
ALL COLOR TESTS PASSED
```

## 2. Live checks on TEST (read-only)

Login redirect measured through Frappe's `LoginManager` (the value `/api/method/login` returns; no passwords): `{'carrier': '/portal', 'administrator': 'desk', 'operaciones': 'desk', 'guest_home_page': 'inicio'}` — staff land on the desk, the carrier on `/portal`, a guest's home page is `inicio`.

| check | result | detail |
|---|---|---|
| `guest_root_platform_home_200` | PASS | 200 http://127.0.0.1:8005/ |
| `guest_inicio_200` | PASS | 200 |
| `inicio_noindex_and_canonical` | PASS |  |
| `inicio_json_ld_organization` | PASS |  |
| `inicio_brand_enfa` | PASS |  |
| `inicio_hidden_sections_on_test_data` | PASS | trust / figures / featured / about hidden |
| `inicio_no_private_strings` | PASS | 8 strings |
| `landing_200` | PASS | 200 |
| `landing_no_badge_sin_verificar` | PASS |  |
| `landing_noindex_canonical` | PASS |  |
| `landing_json_ld_localbusiness` | PASS |  |
| `landing_no_private_strings` | PASS |  |
| `landing_form_present_no_slug_leak` | PASS | carrier form carries its slug |
| `landscape_301_keeps_query` | PASS | 301 /transportista/transportes-demo/landing?utm_source=x&utm_medium=qa |
| `guest_vista_previa_302` | PASS | 302 /transportista/transportes-demo/landing |
| `guest_operacion_302_login` | PASS | 302 |
| `unknown_slug_302_not_found_page` | PASS | 302 /transportista-no-encontrado |
| `login_200_brand_enfa` | PASS | 200 |
| `public_api_no_private_fields` | PASS | 200 |
| `guest_editor_endpoint_403` | PASS | 403 |
| `registrar_contacto_get_refused` | PASS | 403 (Frappe refuses a GET on a POST-only method with 403; nothing submitted) |
| `guest_resource_pagina_403` | PASS | 403 |
| `owner_operacion_200` | PASS | 200 |
| `owner_operacion_mi_pagina_y_verificacion` | PASS |  |
| `owner_operacion_no_private_urls` | PASS |  |
| `owner_vista_previa_200_banner` | PASS | 200 |
| `owner_root_not_home` | PASS | 200  |
| `owner_inicio_reachable` | PASS | 200 |
| `admin_desk_supplier_js` | PASS | js_len=8164 |
| `admin_desk_pagina_js_only_en_revision` | PASS | js_len=2423 |
| `admin_root_not_home` | PASS | 200  |
| `admin_inicio_reachable` | PASS | 200 |
| `ops_desk_supplier_js` | PASS | js_len=8164 |
| `ops_desk_pagina_js_only_en_revision` | PASS | js_len=2423 |
| `ops_root_not_home` | PASS | 200  |
| `ops_inicio_reachable` | PASS | 200 |
| `inicio_no_third_party_assets` | PASS | 23726 bytes html; external refs: [] |
| `inicio_a11y_basics` | PASS | h1=1 main=True nav=True viewport=True |
| `inicio_images_have_alt` | PASS | 0 images: proves nothing (no `<img>` on TEST data) |
| `landing_no_third_party_assets` | PASS | 26734 bytes html; external refs: [] |
| `landing_a11y_basics` | PASS | h1=1 main=True nav=True viewport=True |
| `landing_images_have_alt` | PASS | 0 images: proves nothing (no `<img>` on TEST data) |

42 / 42 PASS.

Notes:
- `*_no_private_strings`: the list of private values (private WhatsApp, CLABE, CURP, verification document URLs, SICT permit number, route prices and notes, plates) was read from the demo carrier's records and searched in the public HTML and the public API. On TEST the demo carrier publishes the same number it holds privately (`custom_whatsapp_publico` = `custom_whatsapp`), so that one value is shown by design and was excluded; the distinct case is covered by `test_whatsapp_publico_oculta_el_privado` and `test_sin_fuga_de_datos_privados`.
- `registrar_contacto_get_refused`: Frappe answers 403 to a GET on a POST-only whitelisted method; nothing was submitted.
- `*_images_have_alt`: neither page carries an `<img>` on TEST data (no hero image, no logos, no gallery), so these two checks prove nothing about `alt` texts, and no test in the suite checks `alt` text either (open: a render with a gallery image, a client logo and a hero image asserting their `alt`).
- Desk buttons: the Desk scripts served by `getdoctype` to a System Manager and to an Operaciones user contain the role guard `has_role(["Operaciones", "System Manager"])` and the `En revisión` condition (Pagina Transportista) / the `En revisión` and `Verificado` branches (Supplier). A browser click-through is not possible from VM3.

## 3. Security checklist (landing spec 11) — sign-off

| # | Rule | Tests (all pass on enfa-fresh) | Live evidence on TEST | Result |
|---|---|---|---|---|
| 1 | Private data absent from public HTML, public API and snapshot | `test_sin_fuga_de_datos_privados`, `test_f6_sin_fugas_en_inicio`, `test_invitado_sin_datos_personales`, `test_whatsapp_publico_oculta_el_privado`, `test_documentos_privados_nunca_publicos`, `test_vehiculos_sin_placas` | `inicio_no_private_strings`, `landing_no_private_strings`, `public_api_no_private_fields`, `owner_operacion_no_private_urls` | PASS |
| 2 | Only the published snapshot is public | `test_publico_muestra_snapshot_no_el_borrador`, `test_borrador_no_cambia_lo_publico_hasta_aprobar`, `test_vista_previa_solo_dueno_o_staff`, `test_f2_otro_transportista_no_ve_el_borrador`, `test_f2_borrador_no_quita_al_transportista` | `guest_vista_previa_302`, `owner_vista_previa_200_banner`; demo page `Publicada` v3 rendered from its snapshot | PASS |
| 3 | XSS payloads escaped | `test_xss_escapado`, `test_escapa_datos_del_transportista`, `test_quienes_somos_formulario_y_autoescape`, `test_formulario_con_campos_ocultos_escapados` | JSON-LD pre-escaped on both pages (`inicio_json_ld_organization`, `landing_json_ld_localbusiness`) | PASS |
| 4 | Colours hex only; images through `_imagen_landing` / `_imagen_publica` | `test_colores` (8), `test_colores_como_variables_css`, `test_f5_snapshot_con_colores_resueltos`, `test_f3_solo_imagenes_publicas`, `test_n2_n3_guardas_de_estado_e_imagenes` | no `/private/files/` URL on any page; no third-party asset | PASS |
| 5 | Owner checks on every portal endpoint | `test_permisos_de_los_endpoints`, `test_invitado_y_otro_transportista`, `test_verificar_y_rechazar_solo_staff`, `test_portal_y_desk`, `test_f3_archivos_de_verificacion_protegidos`, `test_f3_segundo_transportista`, `test_portal_sigue_subiendo_y_borrando` | `guest_editor_endpoint_403`, `guest_operacion_302_login`, `guest_resource_pagina_403`, Desk scripts with the role guard | PASS |
| 6 | Guest POST: rate limit, honeypot, minimum time, blocked numbers silent, uniform responses | `test_limite_por_ip_429` (10 / minute / IP, `test_landing_form.py`), `test_metodo_publico_solo_post` (guest access, POST only), `test_trampas_y_bloqueados_misma_respuesta_sin_registro`, `test_validaciones_400`, `test_sin_aviso_publicado_503`, `test_post_sin_js_devuelve_html` | `registrar_contacto_get_refused` (no live submission on TEST by rule) | PASS |
| 7 | Consent rows only | `test_consentimiento_en_el_snapshot`, `test_clientes_consentimiento_y_caso_exito` | clients / success story hidden on TEST (no consented rows) | PASS |
| 8 | CSRF for guests and signed-in visitors | `test_csrf_ambos_casos` | form carries `csrf_token`; signed-in checks sent `X-Frappe-CSRF-Token` | PASS |

## 4. Real SAT certificate — OPEN

No real RFC, constancia de situación fiscal or SICT permit was available; none was invented. The demo carrier on TEST holds no verification documents (`Sin verificar`, no files). What exists: the verification flow is exercised end to end on enfa-fresh with synthetic PDFs and images generated by the tests (`test_verificacion`: upload, request, approve, reject, revoke, file protection, damaged / encrypted / owner-password PDFs). **Before launch the owner supplies one real set on TEST** (RFC in `tax_id`, constancia PDF, permit number and PDF) and a reviewer runs request → verify from the Desk; expected result: the badge "Verificado" on the carrier page and the trust block on the home once the carrier is public and published.

## 5. Lighthouse (lab)

Conditions: Lighthouse 13.9.1, Chromium 140, default simulated throttling (mobile: slow 4G, 4× CPU; desktop preset for the desktop rows), against the TEST development server (`bench serve`: no gzip / brotli, no HTTP/2, no cache headers) on VM3. TEST also serves **unminified** bundles (built with `bench build` without `--production`: `frappe-web.bundle.js` is 1.86 MB in 51,125 lines), which no production host should do. The `is-crawlable` audit was skipped because TEST is `noindex` by design. Targets from the brief: performance ≥ 85, accessibility ≥ 90, SEO ≥ 90.

| Page | Form factor | Performance | Accessibility | Best practices | SEO | FCP | LCP | TBT | CLS | Speed Index |
|---|---|---|---|---|---|---|---|---|---|---|
| `/inicio` | mobile | **23** | **100** | 100 | **100** | 14.0 s | 14.0 s | 710 ms | 0.293 | 14.0 s |
| `/inicio` | desktop | **72** | **100** | 100 | **100** | 2.5 s | 2.5 s | 100 ms | 0 | 2.5 s |
| `/transportista/transportes-demo/landing` | mobile | **40** | **96** | 100 | **100** | 4.1 s | 4.1 s | 820 ms | 0.354 | 4.1 s |
| `/transportista/transportes-demo/landing` | desktop | **72** | **96** | 100 | **100** | 2.4 s | 2.4 s | 110 ms | 0 | 2.4 s |

Transfer weight per page (no compression on the dev server):

| Resource (carrier landing, mobile run) | Transfer | Owner |
|---|---|---|
| `frappe-web.bundle.5ZQPHQMX.js` | 1816 KB | Frappe website chrome |
| `frappe/icons/lucide/icons.svg` | 440 KB | Frappe icon sprite |
| `frappe/icons/espresso/icons.svg` | 193 KB | Frappe icon sprite |
| `frappe/icons/timeless/icons.svg` | 71 KB | Frappe icon sprite |
| `file_uploader.bundle.OF7IXU34.js` | 639 KB | Frappe website chrome |
| `website.bundle.OBVKNJ6K.css` | 552 KB | Frappe website chrome |
| `landing` | 27 KB | landing (this app) |
| `landing.bundle.FTU6GNCI.css` | 22 KB | landing (this app) |
| `landing.bundle.QJESMTD5.js` | 7 KB | landing (this app) |
| `erpnext-web.bundle.W52TPIAG.css` | 4 KB | Frappe website chrome |
| `pos-icons.svg` | 1 KB | Frappe website chrome |
| **total (14 requests)** | **3773 KB** | |

Reading:
- **Accessibility, best practices and SEO meet the targets** (96–100, 100, 100). The only accessibility audit that fails is one colour-contrast node on the carrier landing (finding F-P6-2).
- **Performance does not reach 85 on this lab, and the lab is not production.** Of the ~3.8 MB a page transfers, the landing's own assets are ~55 KB (HTML 25–28 KB, `landing.bundle.css` 22 KB, `landing.bundle.js` 7 KB); the rest is Frappe's website chrome pulled in by `templates/web.html` (`frappe-web.bundle.js` 1.86 MB, `file_uploader.bundle.js` 655 KB, `website.bundle.css` 565 KB and three icon sprites, lucide / espresso / timeless, ~0.7 MB), of which Lighthouse estimates 1.6 MB of unused JavaScript and 0.5 MB of unused CSS; all of it unminified on TEST. Comet's lab, mobile medians (home / landing): 67 / 63 minified without compression, menu as shipped; 83 / 81 minified and compressed, menu as shipped; 98 / 96 minified and compressed, menu closed by default. Sizes: ~3.8 MB per page is VM3's measurement of TEST (unminified); ~2.4 MB minified and ~0.58 MB compressed are Comet's; Comet never scored an unminified build. The production steps are therefore `bench build --production`, confirming that nginx serves the assets compressed (gzip / brotli) with cache headers, and the menu fix (F-P6-1): compression alone stays below 85 (83 / 81), the menu fix is what passes it. The main-thread cost of Frappe's bundles (TBT 0.7–1.0 s on the throttled mobile profile) remains a separate follow-up. Measured instead of a production score: no third-party or CDN asset on either page, one `h1`, `lang`, viewport meta, landmarks. The `alt` check proves nothing here: neither page carries an `<img>` on TEST data.
- Cross-check with applied throttling instead of the simulation (`--throttling-method=devtools`, mobile profile, same server):

| Page | Method | Performance | FCP | LCP | TBT | CLS | Speed Index |
|---|---|---|---|---|---|---|---|
| `/inicio` | mobile, devtools throttling | 22 | 11.5 s | 11.5 s | 750 ms | 0.293 | 14.3 s |
| `/transportista/transportes-demo/landing` | mobile, devtools throttling | 17 | 11.6 s | 11.6 s | 900 ms | 0.354 | 14.3 s |

  Both pages load the same stylesheets and scripts in the same order and, unthrottled, paint at 383 ms (`/inicio`) and 366 ms (landing); the 14.0 s first paint the simulation reports for `/inicio` against 4.1 s for the landing is an artefact of Lighthouse's simulated throttling on this server, not a difference between the pages: with the throttling applied, the home paints at 11.5 s and the landing at 11.6 s (performance 22 / 17). The layout shift is the same under both methods.

### Findings (not fixed in P6: docs and QA scope; owner decision)

- **F-P6-1 — layout shift on mobile (CLS 0.29 on `/inicio`, 0.35 on the carrier landing).** Below 768 px the header's `<nav id="lp-nav">` is rendered open and `landing.bundle.js` adds `lp-header__nav--cerrado` (`display: none`) when it runs, so the header drops from 321 px (home) / 369 px (landing) to 65 px and everything below jumps up (measured with Playwright at 360 px with and without JavaScript). Desktop has no shift (CLS 0). Proposed fix (small, CSS + template): render the nav closed by default on small screens (the closed class in the markup or a mobile `display: none` rule) and let the script only toggle it, keeping a no-JavaScript fallback (for example `:target` or a `<details>` element) so the menu stays reachable without scripts.
- **F-P6-2 — contrast of the version label in the carrier footer.** `span.lp-footer__version` (the "v3" after "ENFA Marketplace" in the credit line) renders at `#898b8d` on `#e9e9ea`: 2.81:1, below WCAG AA 4.5:1 for 14 px text. The credit line itself passes; the label fails only because `.lp-footer__version { opacity: .7 }` fades it. Proposed fix: remove the `opacity: .7` of `.lp-footer__version` so the label uses the credit colour `--lp-muted` as is (computed with `colores.contraste`: `--lp-muted` is ink 72 % over the page background `#ffffff` ≈ `#5f6265`, 5.06:1 on the footer's `#e9e9ea`; the opacity takes it to ≈ 2.85:1, Lighthouse measured 2.81:1), or give it that colour explicitly. The platform home's footer does not have this label.

The four HTML reports are kept on VM3 (`scratchpad/lh/out2/`) and can be attached on request.

## 6. Screenshots (for the design approver)

Full-page captures from the live TEST worker, Playwright + Chromium 140, JPEG quality 80, under `docs/qa/p6/`:

- `docs/qa/p6/inicio-1280.jpg` (192 KB)
- `docs/qa/p6/inicio-360.jpg` (372 KB)
- `docs/qa/p6/landing-1280.jpg` (199 KB)
- `docs/qa/p6/landing-360.jpg` (359 KB)

`inicio-*` = `/` as a guest (the platform home), `landing-*` = `/transportista/transportes-demo/landing`; `*-360` at 360 px (mobile emulation, 2× pixel density), `*-1280` at 1280 px.

What they show: the home with the single's default hero copy on a plain band (no `imagen_hero`), the P3 form without slug, the three steps, the six seeded services in two blocks, the platform footer; the demo carrier landing (orange palette, plan Pro) with hero, form, "¿Quiénes somos?", steps, units, coverage / schedule and footer. Sections that are hidden on TEST data (trust, figures, featured carriers, about, clients, media) are not in the captures.

## 7. Q6 copy status (owner; nothing invented)

Read from TEST on 2026-12-26. "Hidden" means the section and its menu link do not render while the field is empty.

| Field (`Landing Plataforma` unless noted) | State on TEST | Effect today | Owner action before launch |
|---|---|---|---|
| `titulo_hero`, `subtitulo_hero` | empty | code defaults: "Cotiza tu flete y encuentra transportistas" / "Publica tu carga, recibe cotizaciones y sigue tu viaje hasta la entrega." | confirm or supply |
| `imagen_hero` | empty | plain colour band (no image) | optional image |
| `cta_primario_texto`, `cta_secundario_texto` | "Publicar carga" / "Ir al portal de cargas" | shown | confirm |
| `menu` (5 rows), `pasos` (3 rows) | seeded | shown; step 2 reads "Transportistas te envían sus tarifas." (v1_5 patch) | confirm step 2 wording |
| `servicios` (6 rows) | seeded by v1_5 | shown in two blocks; the shipper row "Atención por WhatsApp" reads "Un asesor te atiende por WhatsApp en cada paso." and links to `#contacto` while no advisor number exists (see `whatsapp_asesor`) | review titles and texts; fix the advisor promise |
| `quienes_somos` | empty | **hidden** section and menu link | supply the text (≤ 1500 characters) |
| `confianza_titulo`, `confianza_texto` | empty | defaults "Cómo revisamos a los transportistas" + default text; block hidden anyway until a public published carrier is Verificado | confirm or supply |
| `caso_exito_titulo / texto / autor / empresa / consentimiento` | empty / 0 | **hidden** | optional, needs the customer's consent |
| `clientes` | 0 rows | **hidden** | optional, logos only with consent |
| `menciones` | 0 rows | **hidden** | optional |
| `redes` | 0 rows | no social icons in the footer | optional |
| `whatsapp_asesor` | empty | no floating WhatsApp button, no `contactPoint` in the JSON-LD; **flag:** the seeded service "Atención por WhatsApp" promises "Un asesor te atiende por WhatsApp en cada paso." without a number behind it | supply the advisor number, or reword / remove that service row until there is one |
| `invitacion_transportista` | empty | a "Soy transportista" submission gets the thank-you message without a WhatsApp link (`whatsapp_url` empty); the carrier waits for the staff contact | optional: pick an active `Invitacion WhatsApp` of type Transportista so carriers get the wa.me link at once |
| `razon_social`, `domicilio_publico` | empty | legal line shows the brand only; no `address` in the JSON-LD | supply the legal name and public address |
| `dominio_produccion` | `erp.kordinia.com` | canonical on that host; `noindex` elsewhere (TEST) | confirm the production host |
| `mostrar_cifras`, `min_transportistas / viajes / estados` | 1 / 10 / 50 / 5 | figures hidden below the minimums | confirm |
| `max_destacados` | 6 | featured block hidden until a carrier has `custom_destacado` | pick featured carriers |
| `Website Settings.app_name` | `ENFA` (v1_5) | brand text in header, login and JSON-LD | confirm |
| `Website Settings.app_logo` | empty | initial badge + text instead of a logo | supply the logo |

If a later seed / patch update is wanted for any of these, it is a separate change; P6 changes no copy.

## 8. Not in P6 and gate

Not in P6: code changes (the two findings above are reported, not fixed), P7 drivers, production gates changes, DocType JSON or fixture changes, migrate on TEST (none needed: docs only), deploy, merge. Gate: Comet review of this report and of docs sections 16 / 9, owner approval; the follow-up for F-P6-1 / F-P6-2 and the Frappe bundle weight is a separate ticket; the real SAT certificate test stays OPEN until the owner supplies the documents.
