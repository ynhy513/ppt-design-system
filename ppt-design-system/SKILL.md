---
name: ppt-design-system
description: Extract reusable design packs from references, compose confirmed manuscripts with reviewed layouts, and make editable offline HTML and native PowerPoint decks.
---

# PPT-design-system

Use this skill to build reusable presentation design packs and editable HTML / native PPTX decks.

- **First-time setup:** install Python 3.11, Playwright, and Chromium via [runtime setup](references/workflow.en.md).
- **From a repository checkout:** run from repo root; schemas are at `ppt-design-system/references/design-system.schema.json` ([reproducibility](references/reproducibility.en.md)), `ppt-design-system/schemas/style-grammar.schema.json`, and `ppt-design-system/schemas/manuscript.schema.json`; minimal sample is `examples/minimal-pack/` (with `minimal-manuscript.json`, `minimal-original.txt`, `minimal-copy-map.json`).
- **From an installed skill (`ppt-design-system/` only):** replace `ppt-design-system/` with your skill path (`SKILL_DIR`); schemas stay in `SKILL_DIR`, while `examples/` sits outside at repo root—copy `examples/` to your workspace to run it there.

## Choose a route

| Input | Route | Done means |
| --- | --- | --- |
| Style name, brand, or IP only | [Style description only](#style-description-only) | User picks a rendered direction |
| Reference PPTX, PDF, screenshot, or `design.md` | [Extract](#extract) | Validated source `design-pack.zip` + replay |
| Approved pack + new copy / prose | [Reuse](#reuse) | Checked `manuscript.json`, `storyboard.json`, `compile-report.json` |
| Reviewed pack + `manuscript.json` | [Make](#make) | `layout_checked` (`--verify-html` + copy `passed`) + visual/PPTX check |

## Style description only

When given only a style description, brand, or IP without a concrete reference or approved pack, follow [style selection](references/style-selection.en.md) and [preflight rules](references/style-preflight.en.md).

1. Search for and view actual visual references before choosing a direction (familiarity, old packs, or delegated choice do not waive research; only an explicit user waiver does).
2. Ask whether to use direct brand/IP imagery or similar-style independent assets, render 2–3 distinct directions with identical sample copy, and wait for user selection.
3. Pass `--style-request original-request.txt --style-selection style-selection.json` into `make_deck.py` and `serve_deck.py`.

## Extract

For `design.md` or Markdown specs, use [Markdown input guidance](references/markdown-design.en.md) instead of scanning. For PPTX, PDF, or screenshots:

1. Scan assets, coverage, and draft image decisions, then scaffold a skeleton ([workflow](references/workflow.en.md#automatic-asset-inventory-and-component-coverage)):
   ```bash
   python ppt-design-system/scripts/extract_review.py scan reference.pptx --out extract-scan
   python ppt-design-system/scripts/extract_review.py scaffold extract-scan --out draft-pack
   ```
   `scaffold` fills only known scan metadata into `design-system.draft.json` and `style-grammar.draft.json`; it never infers layouts or recipes.
2. Copy `element-catalog.json` and `assets/` from `extract-scan/` into `design-pack/`, complete `design-system.draft.json` / `style-grammar.draft.json` as `design-system.json` / `style-grammar.json`, and add `STYLE.md` using [image roles](references/image-roles.en.md), [surface evidence](references/style-guide.en.md#surface-language-and-implementation), and [color fields](references/color-language.en.md).
   - Color tokens accept 6- or 8-digit hex only (`#RRGGBB`/`#RRGGBBAA`, never `rgba()`). Alpha is allowed only on fill/stroke, never on `text.ink`, `patterns.*.background`, or `AA=00` hiding.
   - Declare `box.shape` as `"ellipse"` (with `radius` optional and ignored) for both true circles and deliberate ellipses; never fake circles with `"rect"` + large `radius`.
   - `tokens.type.*.size` (in cqw) goes down to `0.6` (`16:9` `13.333 in` => `1 cqw = 9.6 pt`, `0.6 cqw ≈ 5.76 pt`) for short metadata only, not body copy.
3. Replay representative pages with original copy (`design_replay.py` + `audit_replay.cjs`; see [replay command](references/reproducibility.en.md#tools-and-limits)), then assess and package ([packaging rules](references/workflow.en.md#validate-a-deliverable-design-pack)):
   ```bash
   python ppt-design-system/scripts/extract_review.py assess extract-scan --pack design-pack --out baseline-review
   python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
   ```

## Reuse

Keep the frozen source pack independent; put production adaptations in a working copy.

1. Normalize raw user copy into semantic `manuscript.json` ([compiler guide](references/element-compilation.en.md)). Use `""` for intentionally empty slots (skipped across HTML, audit, and PPTX with no empty box).
2. **Copy fidelity gate (stop for confirmation):** Map raw copy segments in `copy-map.json` and run ([copy check rules](references/workflow.en.md#copy-fidelity-check)):
   ```bash
   python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack.zip \
     --original original.txt --copy-map copy-map.json --out copy-report.json
   ```
   Zero-diff manuscripts pass without approval (keep `original.txt` to on-slide copy only). Any added copy, fixed template text, or manual `folio`/page number not in `original.txt` must carry `"origin": "added"` (disclosure only); present all differences to the user and **stop until explicit approval** (`copy-approval.json`, bound to effective inputs/diff). Without comparison or required approval, status caps at `draft`.
3. Compile `manuscript.json` to `storyboard.json` and `compile-report.json` ([extensions](references/element-compilation.en.md#4-design-extensions), [structural components](references/structural-components.en.md)). For visual-only storyboards, return page roles and placeholder slots before drafting copy ([storyboard guide](references/visual-storyboard.en.md)).
4. Record layout/type adaptations in `inherited-layout.json` ([inheritance review](references/page-composition.en.md#check-inherited-titles-and-emphasis-layers)). If the host lacks source fonts, declare `font_substitution` (`{"Font": {"to": "Replacement", "reason": "..."}}`) in `inherited-layout.json` instead of editing the source pack.

## Make

Deliver via batch build or local interactive editor using `manuscript.json` ([HTML rules](references/html-layout.en.md), [reproducibility](references/reproducibility.en.md)):

- **Batch HTML + PPTX:**
  ```bash
  python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --verify-html --out ./build
  ```
  When disclosed copy differences exist, also pass `--approval copy-approval.json`. `--inheritance-review`, `--original`, `--copy-map`, and `--approval` are optional flags; omitting comparison or required approval caps status at `draft`.
- **Local editor (live PPTX/PDF export):**
  ```bash
  python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
    --assets ./content-assets --inheritance-review inherited-layout.json \
    --original original.txt --copy-map copy-map.json --name "Presentation"
  ```
  Pass `--approval copy-approval.json` when differences exist. Omitting comparison/required approval, or edits that materially change inputs, copy, or diffs, cap exports at `draft` (unchanged or reverted edits matching bindings keep prior approval); re-check HTML/PPTX with `check_manuscript_copy.py --edits` (passing the same `--inheritance-review` if used, plus `--legacy-review-sha256` from an archived original review only for legacy inherited patches; see [workflow](references/workflow.en.md#copy-fidelity-check)) to finalize.

**Done means:**
- `--verify-html` / `node ppt-design-system/scripts/audit_replay.cjs` and artifact copy checks pass (`make-report.json` status `layout_checked`, not `draft` or `rejected`), confirming no overflow, collisions, `<1px` motif strokes, distorted un-typed dots/circles, undeclared font swaps, or unapproved copy changes.
- Manually review thumbnails and reading size for overlap, reading order, color fields, image crops, proportional data bars, and rasterized/Office text; open the `.pptx` in PowerPoint/Office to verify editable native objects and substituted fonts.
