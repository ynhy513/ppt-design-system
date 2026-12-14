---
name: ppt-design-system
description: Extract reusable design packs from references, compose confirmed manuscripts with reviewed layouts, and make editable offline HTML and native PowerPoint decks.
---

# PPT-design-system

- **Setup:** Python 3.11 (`requirements-dev.txt`), `npm ci`, `npx playwright install chromium`, LibreOffice + Poppler (`SOFFICE_BIN` override) via [runtime setup](references/workflow.en.md). Run from repo root with fresh `--out` paths.
- **Schemas & samples:** `ppt-design-system/references/design-system.schema.json` ([reproducibility](references/reproducibility.en.md)), `ppt-design-system/schemas/style-grammar.schema.json`, `ppt-design-system/schemas/manuscript.schema.json`, `examples/minimal-pack/`, 3-page native data `examples/minimal-data-pack/`.
- **Installed skill (`ppt-design-system/`):** replace `ppt-design-system/` with `SKILL_DIR`; copy repo-root `examples/` to your workspace to run samples.

## Choose a route

| Input | Route | Done means |
| --- | --- | --- |
| Style name, brand, or IP only | [Style description only](#style-description-only) | User picks rendered direction |
| PPTX, PDF, screenshot, or `DESIGN.md` | [Extract](#extract) | Validated `design-pack.zip` + replay |
| Approved pack + new copy | [Reuse](#reuse) | Checked `manuscript.json`, `storyboard.json`, `compile-report.json` |
| Reviewed pack + `manuscript.json` | [Make](#make) | `layout_checked` (`--verify-html` + copy `passed`) + visual/PPTX check |

## Style description only

Follow [style selection](references/style-selection.en.md) and [preflight rules](references/style-preflight.en.md):

1. Search and view visual references first (familiarity, old packs, or delegated choice never waive research; only explicit user waiver does).
2. Ask direct brand/IP vs. independent similar-style imagery, render 2–3 distinct directions with identical copy, and wait for user choice.
3. Pass `--style-request original-request.txt --style-selection style-selection.json` to `make_deck.py` and `serve_deck.py`.

## Extract

For `DESIGN.md` (`.md`/`.markdown`), `extract_review.py scaffold DESIGN.md --out draft-pack` keeps the Markdown draft interface (`tokens.colors` + `font`-only `tokens.type`; finish manually), and `package_design.py --source DESIGN.md` enforces declared colors and sans-serif alignment unless bound `1:1` via `extended` + source lines ([Markdown guide](references/markdown-design.en.md)). For PPTX/PDF/screenshots:

1. Scan visual aids, scaffold a baseline, and preview ([workflow](references/workflow.en.md#automatic-asset-inventory-and-component-coverage)):
   ```bash
   python ppt-design-system/scripts/extract_review.py scan reference.pptx --out extract-scan
   python ppt-design-system/scripts/extract_review.py scaffold extract-scan --out draft-pack
   python ppt-design-system/scripts/design_replay.py draft-pack --out draft-preview
   ```
   `scan` outputs `asset-contact-sheets/sheet-01.png`... (`index.json` mapped to `asset-inventory.md`) and default `source-pages/page-01.png`... + `source-pages/overview.png` (PPTX via LibreOffice + Poppler, PDF via Poppler; missing dep/conversion failure exits `2`; explicit `--no-source-preview` skips and logs status in `component-coverage.json`). Inspect both to pick assets. PPTX/PDF `scaffold` copies `<=20` unique web originals (cover page 1 `<=8`, each `<=8 MiB`), pre-filling basic colors/fonts/backgrounds, `design-system.draft.json`, minimal `style-grammar.draft.json`, and `baseline-plan.json`. `design_replay.py draft-pack --out draft-preview` writes representative `replay.html`, `previews/slide-01.png`..., and 2-column `previews/overview.png` (`receipt.json` marks draft; draft text slots are trial layout—not formal delivery or visual approval).
2. Refine into formal `design-pack/` (`STYLE.md`, `design-system.json`, `element-catalog.json`, `style-grammar.json`, `assets/`), keeping core brand visuals (never zero `fixed_assets`; preserve single-object `source-p*-o*` image `evidence` unmerged with text + `assets-manifest.json` original records), binding semantics, and clearing `draft`/`draft-` markers ([image roles](references/image-roles.en.md), [surface evidence](references/style-guide.en.md#surface-language-and-implementation), [color fields](references/color-language.en.md)):
   - Colors: `#RRGGBB`/`#RRGGBBAA` only (never `rgba()`); alpha only on fill/stroke, never `text.ink`, `patterns.*.background`, or `AA=00` hiding.
   - `box.shape`: `"ellipse"` (`radius` ignored) for circles/ellipses; never fake with `"rect"` + large `radius`.
   - `tokens.type.*.size` (cqw): down to `0.6` (`1 cqw = 9.6 pt` on `16:9` `13.333 in`) for short metadata only.
3. Replay (`design_replay.py SYSTEM PLAN --out OUT` writes `<out>/previews/slide-01.png`... + 2-column `previews/overview.png`, logged in `receipt.json`; [replay](references/reproducibility.en.md#tools-and-limits)), then assess and package ([packaging](references/workflow.en.md#validate-a-deliverable-design-pack)):
   ```bash
   python ppt-design-system/scripts/extract_review.py assess extract-scan --pack design-pack --out baseline-review
   python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
   ```
   `package_design.py` rejects residual `draft`/`draft-` items (lists residuals, exits `2`, no ZIP), and with `>=3` PPTX/PDF web originals requires `patterns`/`motifs` to render source `fixed_assets` (`Source artwork reuse required`) unless top-level `source_asset_waiver` is set.

## Reuse

Keep the frozen source pack independent; adapt in a working copy.

1. Normalize copy into `manuscript.json` ([compiler](references/element-compilation.en.md)). Use `""` for empty slots (skipped cleanly without empty boxes). Use native `kind: "chart"` (`examples/minimal-data-pack/`) for comparisons/trends, never fake `box` bars.
2. **Copy fidelity gate (stop for confirmation):** Generate `copy-map.json` (fresh `--out`, longest-first; review repeats) and verify ([copy check](references/workflow.en.md#copy-fidelity-check)):
   ```bash
   python ppt-design-system/scripts/build_copy_map.py manuscript.json \
     --original original.txt --pack design-pack.zip --out copy-map.json
   python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack.zip \
     --original original.txt --copy-map copy-map.json --out copy-report.json
   ```
   Mapping is not approval. Zero-diff copy passes without approval (`original.txt` holds on-slide copy only). Added text, template labels, or manual `folio`/page numbers require `"origin": "added"` and **explicit user approval** (`copy-approval.json`, bound to effective inputs/diff); missing checks/approval cap at `draft`.
3. Compile `manuscript.json` to `storyboard.json` and `compile-report.json` ([extensions](references/element-compilation.en.md#4-design-extensions), [components](references/structural-components.en.md)); return roles/slots first for visual-only storyboards ([storyboard](references/visual-storyboard.en.md)).
4. Record adaptations in `inherited-layout.json` ([inheritance](references/page-composition.en.md#check-inherited-titles-and-emphasis-layers)); declare missing host fonts via `font_substitution` (`{"Font": {"to": "Replacement", "reason": "..."}}`) without editing the source pack.

## Make

Deliver via batch build or local editor ([HTML](references/html-layout.en.md), [reproducibility](references/reproducibility.en.md)):

- **Batch HTML + PPTX:**
  ```bash
  python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --verify-html --out ./build
  ```
  Pass `--approval copy-approval.json` for diffs (optional flags: `--inheritance-review`, `--original`, `--copy-map`, `--approval`; missing comparison/approval caps at `draft`). `--verify-html` defaults to `<out>/previews/slide-01.png`... + 2-column `previews/overview.png` (reusing audit screenshots; kept with diagnostics on audit failure `exit 2`; paths in `make-report.json` `html_layout_verification`).
- **Local editor (live PPTX/PDF):**
  ```bash
  python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --name "Presentation"
  ```
  Pass `--approval copy-approval.json` for diffs. Material edits or missing checks/approval cap exports at `draft` (unchanged/reverted matching edits keep prior approval); re-check with `check_manuscript_copy.py --edits` (same `--inheritance-review` if used; `--legacy-review-sha256` from archived original record only for legacy inherited patches; [workflow](references/workflow.en.md#copy-fidelity-check)).

**Done means:**
- `--verify-html` / `node ppt-design-system/scripts/audit_replay.cjs` and copy checks pass (`layout_checked`): no overflow, collisions, `<1px` motif strokes, distorted un-typed dots/circles, undeclared font swaps, or unapproved copy.
- Visually inspect `previews/overview.png` and reading size for overlap, reading order, color fields, crops, proportional data bars, and raster/Office text (previews never replace layout/visual approval); open `.pptx` in PowerPoint for editable objects and substituted fonts.
