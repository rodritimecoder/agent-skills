# material3-expressive

> Google Material Design 3 Expressive — Baseline Violet (#6750A4) tonal surfaces, Light & Dark themes, spring physics, and shape morphing.

**Source:** Google Material Design 3 Expressive (`https://m3.material.io/`) — official Baseline Violet (`#6750A4`) Light and Dark color schemes, tonal surface container hierarchy, M3 Expressive shape scale, and spring-physics motion tokens.

## Zone 1 · References (what to copy)

All five Zone 1 references were captured live at `1280×800` (`fullPage: false`, `deviceScaleFactor: 1`, light scheme) via headless Chromium on `2026-11-27` with HTTP `200` and zero anti-bot fallback plates required.

| Reference | Official Source | Provenance | What to copy |
| :--- | :--- | :--- | :--- |
| [ref_01_m3e_overview.png](references/ref_01_m3e_overview.png) | `https://m3.material.io/blog/building-with-m3-expressive` | Live capture (`2026-11-27`, HTTP `200`, `1280×800`, `407.7 KB`) | **Tonal shell & expressive mosaic:** Soft tonal navigation rail (`Blog` pill active), XL rounded tonal hero card (`Start building with Material 3 Expressive`), segmented pill clusters (`Going` filled primary + `Not Going` / `Maybe` tonal), scalloped polygon badges, and side-by-side light/dark expressive app cards without heavy grey card borders. |
| [ref_02_m3e_motion.png](references/ref_02_m3e_motion.png) | `https://m3.material.io/styles/motion/overview` → `/how-it-works` | Live capture (`2026-11-27`, HTTP `200`, `1280×800`, `56.8 KB`) | **Physics-driven motion framing:** XL rounded tonal header card paired with organic kinetic spring illustration demonstrating spatial bounce/elasticity versus calm tonal navigation chrome (`Styles` pill active). |
| [ref_03_m3e_shape.png](references/ref_03_m3e_shape.png) | `https://m3.material.io/styles/shape/overview-principles` | Live capture (`2026-11-27`, HTTP `200`, `1280×800`, `44.3 KB`) | **Shape scale & contour morphing:** XL rounded tonal intro banner paired with continuous fluid shape interpolation artwork demonstrating expressive corner radii and organic morph targets. |
| [ref_04_m3e_buttons.png](references/ref_04_m3e_buttons.png) | `https://m3.material.io/components/buttons/overview` | Live capture (`2026-11-27`, HTTP `200`, `1280×800`, `123.1 KB`) | **Button hierarchy & editorial spacing:** Tonal hero banner with compact `Resources` pill chip (`+4`) above a clean elevated mobile card frame showing generous whitespace, circular avatar crop, and display typography. |
| [ref_05_m3e_toolbars.png](references/ref_05_m3e_toolbars.png) | `https://m3.material.io/components/toolbars/overview` | Live capture (`2026-11-27`, HTTP `200`, `1280×800`, `146.7 KB`) | **Floating toolbar + tertiary FAB pairing:** Detached vibrant primary-container pill toolbar (`--md-shape-full`, 4 icon actions with subtle elevated shadow) anchored beside a pink/tertiary-container squircle FAB (`+`, `16px` radius) floating above a clean tonal surface card. |

## Zone 2 · Style sheet

**Production constraint:** *Tonal-surface elevation + spring-physics spatial feedback.*

**`NEVER` block (patterns banned by this constraint):**

- **NEVER** use unlayered raw hover hexes — hover (`8%`), focus (`10%`), pressed (`10%`), and dragged (`16%`) states must apply state-layer mixes over the surface/container using its `--md-on-*` ink.
- **NEVER** put `1px` grey border boxes on every card — use the 5 tonal surface container tiers for hierarchy and grouping; reserve `--md-outline-variant` hairlines for Outlined cards and dividers.
- **NEVER** use pure `#000000` shadows or pure `#000000` dark grounds — Dark mode rests on `--md-surface` (`#141218`, lowest `#0f0d13`); shadows blend soft ambient + key layers with tonal shifts.
- **NEVER** apply spring overshoot to color or opacity — `effects` curves are critically damped (`0%` overshoot); overshoot belongs exclusively to `spatial` geometry, size, corner morphing, and position.
- **NEVER** use arbitrary `ease`, `ease-in-out`, or stepped animations — every transition/animation uses one of the 6 declared M3E spring-equivalent tokens.
- **NEVER** place more than one Filled CTA or FAB per screen region — preserve the 5-level emphasis hierarchy (Filled > Tonal > Elevated > Outlined > Text).
- **NEVER** use `--md-outline` or `--md-outline-variant` as text ink — hairline border roles fail readable body contrast.

### 8-section contract

1. **Idea:** Replace flat border-heavy chrome with a **tonal surface elevation ladder** (`lowest` → `highest`), interactive ink **state layers**, and **spring-physics spatial feedback** (pill-to-square pressed morphing) across **8 closed primitives**: Surface/Card, Button, FAB, Toolbar (Floating & Docked), Chip, Switch, Navigation (Rail & Bar), and Shape-Morphing Loader.
2. **Voice:** Human, active, scannable sentence case with zero robotic jargon. Real UI states map directly to crisp action language:
   - **Loading:** `"Syncing…"`
   - **Empty:** `"Nothing queued yet"`
   - **Error:** `"Check connection — try again"`
   - **Done:** `"Saved"` / `"Updated"`
3. **Mark:** Signature visual signatures are the **pill-to-square pressed button morph** (`9999px` → `12px`/`8px` via Fast Spatial spring), the **shape-morphing SVG polygon loader** (soft burst → 9-lobe cookie → pentagon → pill → sun → 4-lobe cookie → oval), and the **vibrant tertiary squircle FAB** paired beside a floating pill toolbar.
4. **Colour — by proportion, plus Python-verified WCAG 2.1 contrast:**
   - **Proportion budget:** `72%` tonal surfaces (`--md-surface` & `--md-surface-container-*`) · `14%` ink & hairline outlines (`--md-on-surface`, `--md-on-surface-variant`, `--md-outline*`) · `8%` tonal containers (`--md-primary-container`, `--md-secondary-container`, `--md-tertiary-container`) · `6%` primary, tertiary, and error accents (`#6750a4`, `#7d5260`, `#b3261e` in Light; `#d0bcff`, `#efb8c8`, `#f2b8b5` in Dark).
   - **Light Theme WCAG 2.1 contrast (Python-verified):**

     | Role Pair | Foreground | Background | Ratio | Grade |
     | :--- | :--- | :--- | :---: | :--- |
     | `--md-on-surface` on `--md-surface-container-lowest` | `#1d1b20` | `#ffffff` | **17.07:1** | AAA |
     | `--md-on-surface` on `--md-surface` | `#1d1b20` | `#fef7ff` | **16.23:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-low` | `#1d1b20` | `#f7f2fa` | **15.48:1** | AAA |
     | `--md-on-surface` on `--md-surface-container` | `#1d1b20` | `#f3edf7` | **14.85:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-high` | `#1d1b20` | `#ece6f0` | **13.94:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-highest` | `#1d1b20` | `#e6e0e9` | **13.17:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface` | `#49454f` | `#fef7ff` | **8.88:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface-container` | `#49454f` | `#f3edf7` | **8.13:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface-container-highest` | `#49454f` | `#e6e0e9` | **7.21:1** | AAA |
     | `--md-on-primary` on `--md-primary` | `#ffffff` | `#6750a4` | **6.44:1** | AA |
     | `--md-primary` on `--md-surface-container-lowest` | `#6750a4` | `#ffffff` | **6.44:1** | AA |
     | `--md-primary` on `--md-surface` | `#6750a4` | `#fef7ff` | **6.12:1** | AA |
     | `--md-primary` on `--md-surface-container-low` | `#6750a4` | `#f7f2fa` | **5.84:1** | AA |
     | `--md-primary` on `--md-surface-container` | `#6750a4` | `#f3edf7` | **5.60:1** | AA |
     | `--md-primary` on `--md-surface-container-high` | `#6750a4` | `#ece6f0` | **5.26:1** | AA |
     | `--md-primary` on `--md-surface-container-highest` | `#6750a4` | `#e6e0e9` | **4.97:1** | AA |
     | `--md-on-primary-container` (Tone 10) on `--md-primary-container` | `#21005d` | `#eaddff` | **13.32:1** | AAA |
     | `--md-on-primary-container` (Tone 30) on `--md-primary-container` | `#4f378b` | `#eaddff` | **7.23:1** | AAA |
     | `--md-on-secondary` on `--md-secondary` | `#ffffff` | `#625b71` | **6.45:1** | AA |
     | `--md-on-secondary-container` (Tone 10) on `--md-secondary-container` | `#1d192b` | `#e8def8` | **13.24:1** | AAA |
     | `--md-on-secondary-container` (Tone 30) on `--md-secondary-container` | `#4a4458` | `#e8def8` | **7.19:1** | AAA |
     | `--md-on-tertiary` on `--md-tertiary` | `#ffffff` | `#7d5260` | **6.47:1** | AA |
     | `--md-on-tertiary-container` (Tone 10) on `--md-tertiary-container` | `#31111d` | `#ffd8e4` | **13.18:1** | AAA |
     | `--md-on-tertiary-container` (Tone 30) on `--md-tertiary-container` | `#633b48` | `#ffd8e4` | **7.20:1** | AAA |
     | `--md-on-error` on `--md-error` | `#ffffff` | `#b3261e` | **6.54:1** | AA |
     | `--md-error` on `--md-surface` | `#b3261e` | `#fef7ff` | **6.21:1** | AA |
     | `--md-on-error-container` (Tone 10) on `--md-error-container` | `#410e0b` | `#f9dedc` | **12.77:1** | AAA |
     | `--md-on-error-container` (Tone 30) on `--md-error-container` | `#8c1d18` | `#f9dedc` | **7.17:1** | AAA |
     | `--md-inverse-on-surface` on `--md-inverse-surface` | `#f5eff7` | `#322f35` | **11.65:1** | AAA |
     | `--md-inverse-primary` on `--md-inverse-surface` | `#d0bcff` | `#322f35` | **7.73:1** | AAA |

   - **Dark Theme WCAG 2.1 contrast (Python-verified):**

     | Role Pair | Foreground | Background | Ratio | Grade |
     | :--- | :--- | :--- | :---: | :--- |
     | `--md-on-surface` on `--md-surface-container-lowest` | `#e6e0e9` | `#0f0d13` | **14.90:1** | AAA |
     | `--md-on-surface` on `--md-surface` | `#e6e0e9` | `#141218` | **14.35:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-low` | `#e6e0e9` | `#1d1b20` | **13.17:1** | AAA |
     | `--md-on-surface` on `--md-surface-container` | `#e6e0e9` | `#211f26` | **12.57:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-high` | `#e6e0e9` | `#2b2930` | **11.08:1** | AAA |
     | `--md-on-surface` on `--md-surface-container-highest` | `#e6e0e9` | `#36343b` | **9.47:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface` | `#cac4d0` | `#141218` | **10.91:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface-container` | `#cac4d0` | `#211f26` | **9.56:1** | AAA |
     | `--md-on-surface-variant` on `--md-surface-container-highest` | `#cac4d0` | `#36343b` | **7.20:1** | AAA |
     | `--md-on-primary` on `--md-primary` | `#381e72` | `#d0bcff` | **7.71:1** | AAA |
     | `--md-primary` on `--md-surface` | `#d0bcff` | `#141218` | **10.91:1** | AAA |
     | `--md-primary` on `--md-surface-container` | `#d0bcff` | `#211f26` | **9.56:1** | AAA |
     | `--md-primary` on `--md-surface-container-highest` | `#d0bcff` | `#36343b` | **7.20:1** | AAA |
     | `--md-on-primary-container` on `--md-primary-container` | `#eaddff` | `#4f378b` | **7.23:1** | AAA |
     | `--md-on-secondary` on `--md-secondary` | `#332d41` | `#ccc2dc` | **7.74:1** | AAA |
     | `--md-on-secondary-container` on `--md-secondary-container` | `#e8def8` | `#4a4458` | **7.19:1** | AAA |
     | `--md-on-tertiary` on `--md-tertiary` | `#492532` | `#efb8c8` | **7.75:1** | AAA |
     | `--md-on-tertiary-container` on `--md-tertiary-container` | `#ffd8e4` | `#633b48` | **7.20:1** | AAA |
     | `--md-on-error` on `--md-error` | `#601410` | `#f2b8b5` | **7.66:1** | AAA |
     | `--md-error` on `--md-surface` | `#f2b8b5` | `#141218` | **10.89:1** | AAA |
     | `--md-on-error-container` on `--md-error-container` | `#f9dedc` | `#8c1d18` | **7.17:1** | AAA |
     | `--md-inverse-on-surface` on `--md-inverse-surface` | `#322f35` | `#e6e0e9` | **10.17:1** | AAA |
     | `--md-inverse-primary` on `--md-inverse-surface` | `#6750a4` | `#e6e0e9` | **4.97:1** | AA |

   - **`AVOID` contrast pairs (banned for readable text or cross-theme misuse):**

     | `AVOID` Pair | Foreground | Background | Ratio | Reason |
     | :--- | :--- | :--- | :---: | :--- |
     | Light `--md-outline` text on `--md-surface` | `#79747e` | `#fef7ff` | **4.33:1** | Fails AA body text (`< 4.5:1`); UI boundaries/borders only |
     | Light `--md-outline` text on `--md-surface-container` | `#79747e` | `#f3edf7` | **3.96:1** | Fails AA body text (`< 4.5:1`); borders only |
     | Light `--md-outline` text on `--md-surface-container-highest` | `#79747e` | `#e6e0e9` | **3.51:1** | Fails AA body text (`< 4.5:1`); borders only |
     | Light `--md-outline-variant` text on `--md-surface` | `#cac4d0` | `#fef7ff` | **1.62:1** | Fails all text/UI thresholds; decorative dividers only |
     | Dark `--md-outline` text on `--md-surface-container-highest` | `#938f99` | `#36343b` | **3.87:1** | Fails AA body text (`< 4.5:1`); borders only |
     | Dark `--md-outline-variant` text on `--md-surface` | `#49454f` | `#141218` | **1.99:1** | Fails all text/UI thresholds; decorative dividers only |
     | Dark `#ffffff` text on Dark `--md-primary` | `#ffffff` | `#d0bcff` | **1.70:1** | Fails AA/UI; must use `--md-on-primary` (`#381e72`, `7.71:1`) |
     | Light `--md-primary` on Dark `--md-surface` | `#6750a4` | `#141218` | **2.89:1** | Fails AA and `3:1`; never mix Light accent onto Dark ground |

5. **Type:** `--font-sans`: `"Roboto Flex", "Google Sans", "Roboto", "Noto Sans", system-ui, sans-serif`; `--font-mono`: `"Roboto Mono", ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace`. Supports **15 Baseline + 15 Emphasized** roles spanning the `11px` floor (`Label Small`) to `57px` (`Display Large`) across Display (`57/45/36px`), Headline (`32/28/24px`), Title (`22/16/14px`), Body (`16/14/12px`), and Label (`14/12/11px`). Emphasized styles step up weight (`500`–`700`) and optical tracking (`-0.02em` on Display) without violating the `11px` type floor.
6. **Layout:** Discrete `4px` spacing ladder (`4, 8, 12, 16, 20, 24, 32, 40, 48, 64px`), **5 tonal surface container tiers** (`lowest`, `low`, `default`, `high`, `highest`), and **7 M3 verification viewports** (`375×812`, `412×915`, `600×960`, `840×1024`, `1024×768`, `1280×800`, `1440×900`) covering Compact (`< 600px`), Medium (`600–839px`), Expanded (`840–1199px`), and Large (`>= 1200px`) window classes with zero horizontal overflow or clipping.
7. **Imagery:** Inline SVG vector icons (`24px` grid), inline SVG **shape-morphing polygon loaders**, and shape-clipped tonal media frames (`12px`–`28px` corners). Zero pixel sprites or raster icon sheets.
8. **Texture & Motion:**
   - **8-step shape ladder (`4px`–`9999px`):** `4px` (XS), `8px` (S), `12px` (M), `16px` (L), `20px` (L-increased), `28px` (XL), `48px` (XXL expressive), `9999px` (Full pill/circle) — plus `0px` (None) reserved for edge-to-edge sheets and docked bars.
   - **3 ambient + key elevation shadow levels** (Levels 1–3) layered with tonal surfaces, never pure `#000000` drop shadows.
   - **6 M3E spring-equivalent `linear(...)` tokens** (17 samples each, emitted from the Compose `MotionScheme.expressive()` `(damping, stiffness)` pairs; `motion.js` reuses the same specs for interrupted runtime state):

     | Spring Token | Declared CSS Value | Duration | Peak | Assigned Targets |
     | :--- | :--- | :---: | :--- | :--- |
     | **Fast Spatial** | `--ease-spatial-fast` (`linear()` 17 stops) | `350 ms` | `1.0924` overshoot | Button pill-to-square press morph, switch thumb, chips |
     | **Default Spatial** | `--ease-spatial-default` (`linear()` 17 stops) | `500 ms` | `1.0149` overshoot | Floating toolbars, cards, nav pills, dialogs |
     | **Slow Spatial** | `--ease-spatial-slow` (`linear()` 17 stops) | `650 ms` | `1.0148` overshoot | Large container transforms & modal sheets |
     | **Fast Effects** | `--ease-effects-fast` (`linear()` 17 stops) | `150 ms` | `1.0000` critically damped | Hover (`8%`), focus (`10%`), press (`10%`) state layers |
     | **Default Effects** | `--ease-effects-default` (`linear()` 17 stops) | `200 ms` | `1.0000` critically damped | Color/fill crossfades, icon opacity swaps |
     | **Slow Effects** | `--ease-effects-slow` (`linear()` 17 stops) | `300 ms` | `1.0000` critically damped | Backdrop scrims, theme surface transitions |

   - `prefers-reduced-motion: reduce` collapses spatial overshoot to critically damped / instant feedback while keeping state clarity intact.

**Countable inventory:** `8` primitives · `2` themes (light/dark) · `5` tonal surface tiers · `6` spring tokens · `8` shape steps · `7` viewports · `<= 100 ms` press latency. Every rule is backed by drawn `DO / DON'T` pairs in `pack.html`.

## Runtime motion engine

`motion.js` is the zero-dependency runtime half of the look (no npm, no bundler, no Shadow DOM). `tokens.css` declares the curves; the engine executes what CSS cannot:

- **Spring state** — `SPRINGS` holds the 6 frozen `(damping, stiffness)` specs; `createSpring(name, value, onFrame)` integrates them under `requestAnimationFrame` so an interrupted press resumes from its current value/velocity instead of snapping.
- **Shape-morphing loader** — `.m3-loader > .m3-loader__morph` is upgraded on mount to an SVG path that cycles all 7 M3E shapes (`softBurst → cookie9 → pentagon → pill → sunny → cookie4 → oval`) with spring-driven rotation. The CSS morph stays as the pre-JS fallback.
- **Wavy progress** — `.m3-progress-wavy` renders an animated sine wave with a track gap and travelling dot; call `M3Motion.setProgress(el, 0..1)`. The viewBox tracks the rendered width (`1 unit = 1 CSS px`, kept in sync by `ResizeObserver`), so the `24px` wavelength and `8px` gap stay constant from `375` to `1440`, and the stop dot sits on the track end. The inactive track uses the `--md-outline` role (`3.51–5.39:1` on these surface tiers) instead of M3's `secondary-container`, which measures only `1.00–1.84:1` here; the active wave and stop dot stay `--md-primary`.
- **Pointer-origin ripple** — state-layer ripple anchored to the pointer, on the closed interactive inventory (buttons, FABs, chips, toolbar buttons, split buttons, group items).
- **Neighbour-push groups** — `.m3-btn-group` marks the pressed item plus its immediate neighbours.
- **Staggered FAB menu** — `.m3-fab-menu` opens items in sequence with `aria-expanded`, Escape-to-close, and focus return.

Wire it with one tag before your own script (`<script src="motion.js"></script>` at the look root, `../motion.js` under `examples/`); `mount()` runs on `DOMContentLoaded`. Opt out of any subtree with `data-dont`; freeze one loader/bar with `data-static`; leave a loader or bar to its CSS fallback with `data-engine="off"`; `M3Motion.setPaused(true)` parks the shared loop for pause controls. Under `prefers-reduced-motion: reduce` the engine renders final states only.

## Files

| File | What it is |
| :--- | :--- |
| `look.json` | Look gate manifest: declared curves, tokens, Light & Dark theme variants, 7 M3 viewports |
| `tokens.css` | The contract: Baseline Violet Light & Dark palettes, 5 tonal tiers, state layers, 30 type roles, 4px space, 8-step shape ladder, 6 spring tokens |
| `motion.js` | Zero-dependency runtime engine: spring solver, 7-shape SVG morph loader, wavy progress, pointer ripple, neighbour-push groups, staggered FAB menu |
| `pack.html` | Retrieval target across all 5 Design Pack zones + proportions, contrast, state matrix, and `DO / DON'T` pairs |
| `README.md` | Zone 1 live-capture provenance & Zone 2 8-section contract with Python-verified WCAG 2.1 Light & Dark ratios |
| `examples/workspace.html` | Expressive desktop/mobile workspace with navigation rail, tonal cards, floating toolbar, and tertiary FAB |
| `examples/settings.html` | Light/Dark themeable settings sheet built from tonal surface tiers, switches, chips, and 5-variant buttons |
| `examples/motion.html` | Interactive showcase of all 6 M3E spring tokens (spatial overshoot vs effects damping), pill morph, and polygon loader |

## Gate evidence

- `design-pack verify looks/material3-expressive` — PASS (2026-12-12): 5 files, 0 fail / 0 warn.
- `design-pack check looks/material3-expressive` — PASS (2026-12-12): 4 HTML targets × 7 viewports × Light+Dark = 56 viewport checks, 0 issues (headless Chromium; ≤100 ms press budget, 11 px type floor, 4.5:1 contrast floor).
- Negative controls stay in `tests/fail_control*.html`; the unit suite (22 tests) was green on the same date. Human sign-off is not part of the gate — a PASS is machine conformance and behaviour only.
