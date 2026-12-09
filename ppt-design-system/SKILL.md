---
name: ppt-design-system
description: Extract reusable design packs from references, compose confirmed manuscripts with reviewed layouts, and make editable offline HTML and native PowerPoint decks.
---

# PPT-design-system

Build reusable presentation design packs and editable HTML / native PPTX decks.

- **First-time setup:** install Python 3.11, Playwright, and Chromium via [runtime setup](references/workflow.en.md).
- **Repository checkout:** run from repo root; schemas are `ppt-design-system/references/design-system.schema.json` ([reproducibility](references/reproducibility.en.md)), `ppt-design-system/schemas/style-grammar.schema.json`, and `ppt-design-system/schemas/manuscript.schema.json`. Minimal samples: `examples/minimal-pack/` and 3-page native data `examples/minimal-data-pack/`.
- **Installed skill (`ppt-design-system/` only):** replace `ppt-design-system/` with `SKILL_DIR`; schemas stay in `SKILL_DIR`, while `examples/` is at repo root—copy `examples/` to your workspace to run samples.

## Choose a route

| Input | Route | Done means |
| --- | --- | --- |
| Style name, brand, or IP only | [Style description only](#style-description-only) | User picks a rendered direction |
| Reference PPTX, PDF, screenshot, or `DESIGN.md` | [Extract](#extract) | Validated source `design-pack.zip` + replay |
| Approved pack + new copy / prose | [Reuse](#reuse) | Checked `manuscript.json`, `storyboard.json`, `compile-report.json` |
| Reviewed pack + `manuscript.json` | [Make](#make) | `layout_checked` (`--verify-html` + copy `passed`) + visual/PPTX check |

## Style description only

Without a concrete reference or approved pack, follow [style selection](references/style-selection.en.md) and [preflight rules](references/style-preflight.en.md):

1. Search and view real visual references before choosing (familiarity, old packs, or delegated choice never waive research; only an explicit user waiver does).
2. Ask whether to use direct brand/IP imagery or independent similar-style assets, render 2–3 distinct directions with identical sample copy, and wait for user choice.
3. Pass `--style-request original-request.txt --style-selection style-selection.json` into `make_deck.py` and `serve_deck.py`.

## Extract

For `DESIGN.md` (`.md`/`.markdown`), scaffold `tokens.colors` and `font`-only `tokens.type` with `extract_review.py scaffold DESIGN.md --out draft-pack`, complete metrics/rules/recipes manually (drafts are not deliverable), and package with `--source DESIGN.md` to enforce declared colors and sans-serif alignment unless bound `1:1` per token via `extended` + source lines ([Markdown guide](references/markdown-design.en.md)). For PPTX, PDF, or screenshots:

1. Scan assets, coverage, and draft image decisions, then scaffold ([workflow](references/workflow.en.md#automatic-asset-inventory-and-component-coverage)):
   ```bash
   python ppt-design-system/scripts/extract_review.py scan reference.pptx --out extract-scan
   python ppt-design-system/scripts/extract_review.py scaffold extract-scan --out draft-pack
   ```
   `scaffold` never infers layouts or recipes.
2. Copy `element-catalog.json` and `assets/` from `extract-scan/` into `design-pack/`, complete `design-system.draft.json` / `style-grammar.draft.json` as `design-system.json` / `style-grammar.json`, and add `STYLE.md` ([image roles](references/image-roles.en.md), [surface evidence](references/style-guide.en.md#surface-language-and-implementation), [color fields](references/color-language.en.md)):
   - Colors: 6/8-digit hex only (`#RRGGBB`/`#RRGGBBAA`, never `rgba()`); alpha only on fill/stroke, never `text.ink`, `patterns.*.background`, or `AA=00` hiding.
   - Declare `box.shape` as `"ellipse"` (`radius` optional/ignored) for true circles and deliberate ellipses; never fake circles with `"rect"` + large `radius`.
   - `tokens.type.*.size` (in cqw) goes down to `0.6` (`16:9` `13.333 in` => `1 cqw = 9.6 pt`, `0.6 cqw ≈ 5.76 pt`) for short metadata only.
3. Replay representative pages (`design_replay.py` + `audit_replay.cjs`; [replay command](references/reproducibility.en.md#tools-and-limits)), then assess and package ([packaging rules](references/workflow.en.md#validate-a-deliverable-design-pack)):
   ```bash
   python ppt-design-system/scripts/extract_review.py assess extract-scan --pack design-pack --out baseline-review
   python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
   ```

## Reuse

Keep the frozen source pack independent; put production adaptations in a working copy.

1. Normalize user copy into `manuscript.json` ([compiler guide](references/element-compilation.en.md)). Pass `""` for intentionally empty slots (skipped across HTML/audit/PPTX with no empty box). For comparisons or trends, use native `kind: "chart"` (see `examples/minimal-data-pack/`) rather than faking charts with multiple `box` rectangles.
2. **Copy fidelity gate (stop for confirmation):** Generate `copy-map.json` (new `--out` path; deterministic longest-first matching; review repeated spans) and verify ([copy check](references/workflow.en.md#copy-fidelity-check)):
   ```bash
   python ppt-design-system/scripts/build_copy_map.py manuscript.json \
     --original original.txt --pack design-pack.zip --out copy-map.json
   python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack.zip \
     --original original.txt --copy-map copy-map.json --out copy-report.json
   ```
   Generating the map is not approval. Zero-diff copy passes without approval (`original.txt` holds on-slide copy only). Added copy, fixed template text, or manual `folio`/page numbers not in `original.txt` require `"origin": "added"` and **explicit user approval** (`copy-approval.json`, bound to effective inputs/diff). Missing comparison or required approval caps status at `draft`.
3. Compile `manuscript.json` to `storyboard.json` and `compile-report.json` ([extensions](references/element-compilation.en.md#4-design-extensions), [structural components](references/structural-components.en.md)); for visual-only storyboards, return page roles/slots before drafting copy ([storyboard guide](references/visual-storyboard.en.md)).
4. Record adaptations in `inherited-layout.json` ([inheritance review](references/page-composition.en.md#check-inherited-titles-and-emphasis-layers)). If host fonts are missing, declare `font_substitution` (`{"Font": {"to": "Replacement", "reason": "..."}}`) there instead of editing the source pack.

## Make

Deliver via batch build or local editor using `manuscript.json` ([HTML rules](references/html-layout.en.md), [reproducibility](references/reproducibility.en.md)):

- **Batch HTML + PPTX:**
  ```bash
  python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --verify-html --out ./build
  ```
  Pass `--approval copy-approval.json` when differences exist. `--inheritance-review`, `--original`, `--copy-map`, and `--approval` are optional; omitting comparison or required approval caps status at `draft`.
- **Local editor (live PPTX/PDF export):**
  ```bash
  python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --name "Presentation"
  ```
  Pass `--approval copy-approval.json` when differences exist. Material input/copy/diff edits or missing comparison/approval cap exports at `draft` (unchanged or reverted edits matching bindings keep prior approval); re-check HTML/PPTX with `check_manuscript_copy.py --edits` (passing same `--inheritance-review` if used, plus `--legacy-review-sha256` from an archived original review only for legacy inherited patches; [workflow](references/workflow.en.md#copy-fidelity-check)).

**Done means:**
- `--verify-html` / `node ppt-design-system/scripts/audit_replay.cjs` and artifact copy checks pass (`make-report.json` status `layout_checked`, not `draft` or `rejected`), confirming no overflow, collisions, `<1px` motif strokes, distorted un-typed dots/circles, undeclared font swaps, or unapproved copy changes.
- Manually review thumbnails and reading size for overlap, reading order, color fields, image crops, proportional data bars, and rasterized/Office text; open `.pptx` in PowerPoint/Office to verify editable native objects and substituted fonts.
