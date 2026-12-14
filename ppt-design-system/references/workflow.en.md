# Runtime setup and reference evidence

**English** | [简体中文](workflow.md)

Run these commands from the repository root, or replace `ppt-design-system` with the installed Skill path. Use fresh, non-existing output directories for every run and Python 3.11 in a separate virtual environment.

```bash
python -m pip install -r requirements-dev.txt
npm ci
npx playwright install chromium
python ppt-design-system/scripts/style_catalog.py reference.pptx --out element-catalog.json
```

If using a standalone Skill copy without repository-root `requirements-dev.txt`, install `python-pptx Pillow jsonschema pdfplumber pytest` directly. Scanning records the source fingerprint, object positions, layers, styles and media fingerprints. Ordinary PPTX inputs support 1–120 slides and a maximum of 200 MB. Review representative renders with the [extraction guide](style-guide.en.md), then compile new copy through the [reuse workflow](element-compilation.en.md) and check it against the [reproduction contract](reproducibility.en.md).

For blank PPTX placeholders, inspect `placeholder-type` tokens. They distinguish first-level type-size, family, weight, italic and alignment candidates from the matching layout and master text styles. Visible text properties remain in `type`. These candidates are not a complete PowerPoint style calculation; check actual rendering, available fonts and leading when placing text.

Default source-page rendering in `extract_review.py scan` requires LibreOffice and Poppler for PPTX inputs, and Poppler for PDF inputs: on macOS install `brew install --cask libreoffice` and `brew install poppler`; on Ubuntu install `sudo apt-get install libreoffice-impress poppler-utils`. Set `SOFFICE_BIN` to override the LibreOffice executable path. Missing dependencies or conversion failures exit with code `2` unless `--no-source-preview` is passed explicitly.

Browser checks and default preview capture require Node.js, Playwright and Chromium (`npm ci` and `npx playwright install chromium` in the repository root), then `node ppt-design-system/scripts/audit_replay.cjs /path/to/replay.html`. When the skill or repository directory is read-only, install Playwright into an external directory (`npm install --prefix /path/to/pw-env playwright && npx --prefix /path/to/pw-env playwright install chromium`) and set `REPLAY_PLAYWRIGHT_PACKAGE=/path/to/pw-env/node_modules/playwright` (plus `REPLAY_CHROMIUM` for an existing browser binary). Existing installations can be selected with the same two environment variables.

For references defined by flat-color fields, run `python ppt-design-system/scripts/check_color_fields.py color-review.json --out color-report.json` on actual slide screenshots and reviewed bounds. See [color roles and review format](color-language.en.md). This optional check changes neither the pack nor Make commands. Without reviewed regions, do not claim automatic color-area acceptance.

## Automatic asset inventory and component coverage

```bash
python ppt-design-system/scripts/extract_review.py scan reference.pptx --out extract-scan
python ppt-design-system/scripts/extract_review.py scaffold extract-scan --out draft-pack
python ppt-design-system/scripts/design_replay.py draft-pack --out draft-preview
# After refining draft-pack into formal design-pack/ (clearing draft status and draft- markers):
python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
python ppt-design-system/scripts/extract_review.py scaffold DESIGN.md --out /tmp/design-draft
python ppt-design-system/scripts/extract_review.py scan reference.pdf --image-context image-context.json --out extract-with-context
python ppt-design-system/scripts/extract_review.py assess extract-scan --pack baseline.zip --out baseline-review
python ppt-design-system/scripts/extract_review.py assess extract-scan --pack completed.zip \
  --baseline baseline.zip --review decisions.json --out completed-review
```

`scan` writes visual review aids alongside structured metadata so you can inspect source layouts and choose assets visually:
- **Asset contact sheets:** `asset-contact-sheets/sheet-01.png`... and `asset-contact-sheets/index.json` map index numbers, asset IDs, exported files, and page numbers directly to the contact sheets and `asset-inventory.md`.
- **Source-page previews (default):** PPTX inputs convert via LibreOffice to PDF and render through Poppler; PDF inputs render directly through Poppler to emit `source-pages/page-01.png`... and `source-pages/overview.png`. Missing dependencies or conversion failures exit with code `2`. Only explicit `--no-source-preview` skips source-page rendering, recording the status in `component-coverage.json`.

`scaffold` accepts either an existing scan directory (`element-catalog.json` + `assets/assets-manifest.json`) or a UTF-8 `.md`/`.markdown` specification (`DESIGN.md`), always requiring a new output directory and exiting with code `2` if the input is missing, mismatched, or the output directory already exists (`status: "draft"`—never deliverable directly):
- **For PPTX/PDF scans:** `scaffold` outputs `design-system.draft.json`, `style-grammar.draft.json`, `baseline-plan.json`, plus selected assets and source evidence (`element-catalog.json`, `assets/assets-manifest.json`, `scaffold-report.json`). It copies up to `20` unique web-renderable embedded originals (`PNG`, `JPG`/`JPEG`, `WebP`, `SVG`, each `<= 8 MiB` / `8,388,608` bytes; skipping `TIFF`, `EMF`, undecodable `BIN`, and masked PDF streams requiring PDF context) into `assets/` and `fixed_assets`, prioritizing eligible cover images on page 1 (up to `8`) before filling the remaining slots across pages (without claiming semantic brand recognition; `scaffold-report.json` records selected and skipped reasons). It pre-fills basic colors, fonts/type, page backgrounds, representative page layouts with normalized `image` frames (`fit`, `position`) and trial text slots (without copying source prose), a minimal valid draft `style-grammar.draft.json` using `draft-` placeholder identifiers, and `baseline-plan.json`. Run `python ppt-design-system/scripts/design_replay.py draft-pack --out draft-preview` directly on the draft directory to generate representative `replay.html`, `previews/slide-01.png`..., and 2-column `previews/overview.png`. Draft body slots are for trial layout only, and `receipt.json` marks the run as a draft. **Baseline replay is for visual inspection, not formal delivery or automatic visual approval:** keep core brand visuals rather than zeroing `fixed_assets`, trim extras, preserve each `fixed_assets` entry's source provenance—for PPTX, keep single-object image `evidence` (such as `scaffold`'s `source-p*-o*`, without merging text objects into it) and its matching original-asset object record in `assets/assets-manifest.json`; for PDF, keep actual `catalog_refs` (such as `scaffold`'s `source-p*-image-*` evidence referencing `p*-image-*`, without fabricating PPTX `source-p*-o*` IDs) and the matching original or `derivatives` entry in `assets/assets-manifest.json` (keeping existing `sources`/file/hash rules)—bind semantic slots, reorganize into formal pack structure (`STYLE.md`, `design-system.json`, `element-catalog.json`, `style-grammar.json`, `assets/`), and clear `draft` status and all `draft-` placeholder identifiers before running `package_design.py`.
- **For Markdown specs (`DESIGN.md`):** keeps the existing interface—sets `source.kind="markdown"`, `pages=1`, extracts explicit hex/traceable `var(--name)`/`{colors.name}` tokens, a `tokens.type` draft containing only `font`, an empty-skeleton `style-grammar.draft.json`, and 1-based `evidence.*.lines` / `finding`; layout values, rules, and recipes require manual completion (see [Markdown input guidance](markdown-design.en.md)).

Both stages write `asset-inventory.md`, `component-coverage.md` and `component-coverage.json`. Use a new output directory for each run. Scanning also writes `element-catalog.json` and `assets/assets-manifest.json` for selecting original assets and regions. PPTX scanning retains embedded pictures in the visible slide object tree, occurrences, package addresses and crops. PDF extraction follows drawing occurrences, deduplicates originals by fingerprint and records regions, filters, decoding and mask dependencies. A screenshot initially supplies whole-image pixel evidence; crops and reconstructions can be recorded later. Master-only objects, linked resources, PDF vector drawings and layers within screenshots need separate source review.

Scanning also writes `image-decisions.md` and `image-decisions.json`; `assess` copies decisions from the same source. Every page is covered, with object-level captions, recommendations, reasons and uncertainties. PDF drafts use pairable “IMAGE AT TOP / IMAGE BELOW” or Chinese top/bottom captions and process clues. PPTX native charts and tables can suggest redrawing. Unpaired captions, screenshots and semantically unclear photos or illustrations remain for visual review.

PDF pages with vector drawing objects also receive a page-level review notice, even when no image streams were exported. This is not automatic artwork segmentation: inspect previews to distinguish backgrounds, outlined text, exhibits and sticker/path groups, then record selected groups and unresolved assets separately.

`--image-context` describes **subjects the new manuscript needs**, without preselecting actions. Associate a target with an original PDF region using a 1-based physical page and top-left percentage box `[x, y, width, height]`. Add `purpose` if useful. Set `identity_required: true` when a specific artwork must be shown. Overlapping targets without a unique association still require review.

```json
{"regions":[{"page":7,"region":[0,0,50,45],"subject":"Gulf Islands National Seashore","purpose":"Show regional orientation"}]}
```

Reuse recommendations assume the subject, original, crop and permission all fit. A target/caption mismatch can flag possible aliases; it produces a [search recommendation](photo-sourcing.en.md), not a download or replacement. Artistic extensions, redrawn graphics and process nodes still need final-page review.

The default probe covers a two-way feedback loop and three-stage action checkpoints. Use `--probe` for another neutral semantic manuscript, keeping it identical for baseline and completion runs. If the pack requires a deck sequence, the probe must name it. Initial scan coverage awaits human review. Assessment uses the actual compiler to check recipes, slot capacity and independent motif bindings. Directories and ZIPs are accepted. Record adaptation/extension judgments with chapter IDs, catalog evidence IDs and a short explanation.

```json
{"checkpoints":{"decision":"adapt","evidence":["p8-o52"],"note":"Reuse the stage band and add action and acceptance fields."}}
```

`decision` accepts `adapt`, `extend` or `pending`. A manual judgment cannot turn a compilation gap into a slot-binding pass. Add selected assets' `role` and `follows` to manifest occurrences: distinguish layout surfaces, decoration, replaceable content and evidence, and whether they follow a page, component or slot. Include the latest coverage table in `STYLE.md` after completion; keep probes and generated reports outside the pack.

## Extract decorative assets from PPTX

Keep the original PPTX. Scan objects first, then use PDF/image previews to decide which decorations are reusable. Map visible icons, cutouts, paper textures and brush marks to catalog object IDs. For groups, use `parent` to locate embedded-picture children. The command below re-exports selected objects. If only a PDF preview is available, locate PDF image streams; native PPTX objects require the PPTX source.

```bash
python ppt-design-system/scripts/style_catalog.py reference.pptx --out element-catalog-reviewed.json \
  --assets-out design-pack/assets --asset-object p4-o23 --asset-object p4-o42
```

`assets-manifest.json` records source fingerprints, pages, objects, package addresses, crops and asset fingerprints. Export preserves original embedded bytes, including transparent PNG, SVG and available raster fallbacks. Register selected files and reuse conditions in the pack. HTML supports PNG, JPEG and WebP. Native drawings, whole-group effects and linked-only objects may lack independent media. For `no-embedded-image`, record the object and isolate-render or reconstruct its visible result.

## Validate a deliverable design pack

The source pack contains `STYLE.md`, `design-system.json`, `element-catalog.json`, `style-grammar.json` and `assets/`. Record a matching `source_sha256` in `assets/assets-manifest.json`. Pure-layer/vector packs still include the manifest, with `objects` allowed to be empty. Keep manuscripts, storyboards, compilation reports and finished HTML in separate production directories.

- Put originals under `assets/` and retain their exported SHA-256. Renaming a file requires updating its manifest path. A manifest without the file requires re-export from source.
- Put converted, cropped or composited render derivatives under `assets/` too. Register `file`, derivative `sha256`, source object ID array `sources` and `treatment` in `derivatives`. Page-only sources can use `evidence` IDs from the system. When a PPTX derivative cites an independently exportable picture, include that original in the manifest and package.
- For a fixed PPTX image, `file`/`sha256` identify the render, its `evidence` must remain a single-object image reference (do not merge image and text objects into the same `evidence`; reuse `scaffold`'s `source-p*-o*` single-object entries where available), and `assets/assets-manifest.json` must retain the corresponding original-asset object record. If it is a derivative, also supply `source_sha256` for the original embedded media. For a fixed PDF derivative, use the [reviewed catalog-and-manifest link](reproducibility.en.md#rendered-delivery-and-required-visual-families) and omit `source_sha256`. Check the isolated artwork against the original page and record its region and treatment. The PDF check verifies the file, page count, recorded linkage and approved derivative bytes. The artwork comparison belongs to the source review.
- New content assets such as product photos belong with production, referenced through manuscript media slots.
- For low-resolution screenshots, follow [bilingual photo search and permission review](photo-sourcing.en.md). Approved redistributable external photos go in manifest `stock_photos` and use `pack:filename` in Make image fields. Project-only images use `--assets` under their actual delivery conditions; the pack retains slots and source links.

```bash
python ppt-design-system/scripts/package_design.py ./design-pack --out ./design-pack.zip
python ppt-design-system/scripts/package_design.py ./design-pack.zip
python ppt-design-system/scripts/package_design.py examples/minimal-pack
python ppt-design-system/scripts/package_design.py examples/minimal-data-pack --source examples/minimal-data-source.md
python ppt-design-system/scripts/build_copy_map.py examples/minimal-data-manuscript.json \
  --original examples/minimal-data-original.txt --pack examples/minimal-data-pack \
  --out /tmp/minimal-data-copy-map.json
python ppt-design-system/scripts/make_deck.py examples/minimal-data-pack examples/minimal-data-manuscript.json \
  --original examples/minimal-data-original.txt --copy-map examples/minimal-data-copy-map.json \
  --verify-html --out /tmp/minimal-data
```

Structural validation enforces `ppt-design-system/schemas/style-grammar.schema.json` and `ppt-design-system/schemas/manuscript.schema.json` alongside `references/design-system.schema.json`. Inspect `examples/minimal-pack/` (with `examples/minimal-manuscript.json`, `examples/minimal-original.txt`, and `examples/minimal-copy-map.json`) for a single-slide pack, and `examples/minimal-data-pack/` (with `examples/minimal-data-manuscript.json`, `examples/minimal-data-original.txt`, `examples/minimal-data-copy-map.json`, and `examples/minimal-data-source.md`) for a 3-page native `BAR_CLUSTERED` bar chart, marked native `LINE_MARKERS` line chart, and table pack mapped via `path` + `data_path` (you can swap in `/tmp/minimal-data-copy-map.json` from `build_copy_map.py` with a fresh `--out` directory to verify the same `layout_checked` result). When slides present comparisons or trends, use native `kind: "chart"` rather than faking bar/line charts with multiple `box` rectangles.

The command checks structure, syntax, asset fingerprints and declared source links. Formal packs must follow the deliverable directory structure with semantic bindings completed and all `draft` status and `draft-` placeholder identifiers cleared; submitting an uncleaned scaffold draft directly to `package_design.py` lists residual draft items, exits with code `2`, and writes no ZIP. When `source` is PPTX/PDF and the source catalog/manifest records at least `3` distinct web-renderable embedded originals (counted across the full source scan by Web format, SHA-256 dedup, and ranking rules—not only the `<= 20`/`<= 8 MiB` draft subset), `package_design.py` rejects directory or ZIP packs (`exit 2` before writing ZIP) if no complete `pattern` (including referenced `motif`s) renders a corresponding source `fixed_asset` via an `image` layer (`Source artwork reuse required`, reporting eligible count, reason, `Top source assets` up to 5 with objects/page counts, `scaffold` command hint, and waiver field; defining tokens, declaring `required_fixed_assets`, or using unsourced images alone does not pass). To intentionally discard all source imagery, set a concrete non-placeholder top-level `"source_asset_waiver": "<reason>"` in `design-system.json` (trimmed string; punctuation-only, filename-only, or `TODO` placeholders fail, and relevance still requires manual review; `STYLE.md` prose alone is not an exemption entry). Packs with `< 3` eligible originals or non-PPTX/PDF sources keep existing behavior. When `--source DESIGN.md` is supplied and `source.kind == "markdown"`, it verifies original SHA-256 and enforces source palette and sans-serif alignment (`markdown-color` / `markdown-font`, exit `2` unless bound `1:1` per token via `extended` + source-line `evidence`; sans-serif checking applies only when the source clearly declares sans-serif without a serif declaration, and legacy calls without `--source` remain compatible). `--out` refuses to overwrite an existing `.zip` file (exit code `2`; remove the old file or write to a new path). A valid ZIP has `design-pack/` as its only root. Supply `--source` separately to replay when checking against the original PPTX or PDF.

Common validation errors name the exact object/layer ID, field path, current value, and fix (all exit `2`):
- **Evidence bounds & cross-page refs:** `evidence/<id>/region` reports the box and requires `0–100` source canvas bounds; `evidence/<id>/catalog_refs/<index>` names the ref ID and both page numbers.
- **Recipe relation mismatch:** `Incompatible element` names the recipe, pattern, layer, `elements/<id>/relations`, actual relation, and `recipes/<id>/relation`.
- **Extended element explanation:** `Explain the extension on element` names `elements/<id>/change` and bound layers when `change` is missing or blank.
- **Native data stroke:** `Unknown stroke token` locates the chart/table layer and `patterns/<id>/layers/<index>/stroke` (select a `tokens/colors` ID; bind line width via `weight`).
- **Required image fields:** `Invalid fields` locates the image layer and missing/invalid `position: [x, y]` (`0–100`%) or `fit: "cover" | "contain" | "fill"`.

## Copy fidelity check

First generate a draft `copy-map.json` automatically from a compilable pack (directory or ZIP) and raw UTF-8 `original.txt`, then verify with `check_manuscript_copy.py`:

```bash
python ppt-design-system/scripts/build_copy_map.py manuscript.json \
  --original original.txt --pack design-pack --out copy-map.json
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack \
  --original original.txt --copy-map copy-map.json --out copy-report.json
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack \
  --original original.txt --copy-map copy-map.json \
  --html out/deck.html --html out/replay.html --pptx out/deck.pptx \
  --approval copy-approval.json --out out/copy-report.json
```

`build_copy_map.py` requires a new `--out` path (exits `2` if the file already exists) and writes `version: 1` `copy-map.json` deterministically (`0` on success, `2` on input/compile/output errors). It covers `path`, `path + data_path`, and fixed template `page + layers` (omitting blank targets, image paths, empty data, and underline controls), folding newlines/Unicode whitespace and normalizing full/half-width and half-width voiced kana. Longest normalized targets match first (ties follow compiled page/layer/data order), claiming the earliest unused contiguous substring once; unmatched targets become `"origin": "added"`, and unmatched source runs stay as unreferenced non-overlapping fragments. Review repeated or ambiguous spans manually—generating the map is **not** user approval and never writes an approval file; run `check_manuscript_copy.py` so zero-diff copy passes while any added/omitted diffs stay `draft` for disclosure and explicit approval.

When independently checking an `--edits` file generated from a `--inheritance-review` Make or editor run, pass the same optional `--inheritance-review` file so the checker does not trust a self-reported base in the patch (ordinary copy/artifact checks omit both):

```bash
python ppt-design-system/scripts/check_manuscript_copy.py manuscript.json --pack design-pack.zip \
  --original original.txt --copy-map copy-map.json \
  --edits edits.json --inheritance-review inherited-layout.json \
  --html out/deck.html --pptx out/deck.pptx \
  --approval copy-approval.json --out out/copy-report.json
```

For legacy-format `edits.json` patches created with `--inheritance-review` only (not ordinary runs or new-format edits), `check_manuscript_copy.py`, `make_deck.py`, and `serve_deck.py` accept optional `--legacy-review-sha256` alongside `--edits` and the same `--inheritance-review`. That SHA-256 must come from an independently preserved acceptance record, immutable archive, or trusted original copy of `inherited-layout.json`; a digest self-reported by the patch or computed on the spot from the unverified current file does not establish provenance, and missing or mismatched digests cannot be treated as verified. When valid, the tools verify the digest, run inheritance checks, rebuild the legacy base, and preserve original patch bytes and existing `copy-approval.json` bindings without generating an approval.

Passing `--html` to `check_manuscript_copy.py` also invokes Node + Playwright/Chromium (using `--node`, `REPLAY_PLAYWRIGHT_PACKAGE`, and `REPLAY_CHROMIUM` as above).

- `copy-map.json` (`version: 1`) splits `original.txt` into non-overlapping `fragments` covering every non-whitespace Unicode character (whitespace-only gaps before, between, or after fragments are allowed; overlaps and uncovered non-whitespace characters are rejected), and maps all visible copy targets—manuscript slots (`path` via RFC 6901 JSON Pointer) or fixed template layers (`page` + `layers`)—with `"origin": "source"` or `"added"` (empty slots `""`, image paths, and values that only control decorative underlines do not need mapping). For native `chart` and `table` slots (when non-empty), do **not** map the whole slot `path` as a single string target: decoded JSON leaves must be targeted individually using `path` + `data_path` (such as `/categories/0`, `/series/0/name`, `/series/0/values/0`, `/unit`, `/headers/0`, `/rows/0/0`). If `original.txt` contains notes, role labels, or layout instructions, unused non-whitespace text will fail fragment coverage or appear as `omitted` diffs awaiting approval—put only on-slide source copy in `original.txt` for zero-diff runs:
  ```json
  {
    "version": 1,
    "original_sha256": "<64-char sha256>",
    "fragments": [
      {"id": "title-1", "start": 0, "end": 2},
      {"id": "cat-1", "start": 3, "end": 8}
    ],
    "targets": [
      {"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["title-1"]},
      {"path": "/chapters/0/fields/kicker", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/categories/0", "origin": "source", "fragments": ["cat-1"]},
      {"path": "/chapters/1/fields/data", "data_path": "/series/0/name", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/series/0/values/0", "origin": "added"},
      {"path": "/chapters/1/fields/data", "data_path": "/unit", "origin": "added"},
      {"path": "/chapters/2/fields/table", "data_path": "/headers/0", "origin": "added"},
      {"path": "/chapters/2/fields/table", "data_path": "/rows/0/0", "origin": "added"},
      {"page": "p01", "layers": ["brand", "footer"], "origin": "added"}
    ]
  }
  ```
- Comparison normalizes only line breaks, whitespace, and full/half-width characters; omitted fragments, unmapped additions, rewrites, unmapped template labels, and rendered HTML/PPTX mismatches are flagged. Non-slide editor UI (such as toolbar counters) is excluded, while there is no configurable automatic slide-number layer: manual page numbers or `folio` values (such as `01`–`04`) placed in manuscript slots or fixed template layers are checked as visible copy regardless of field name or numeric format (map them as `"source"` if already in `original.txt`, or disclose as `"origin": "added"` with user approval); slide footer text is also checked.
- `"origin": "added"` is disclosure only. Zero-diff manuscripts pass without an approval file; when disclosed additions or template labels exist, present them to the user and obtain an explicit `copy-approval.json` (approval checks effective inputs, content, and diff digests: material changes cap status at `draft` until newly approved, while unchanged exports or edits reverted to the approved state with matching bindings can match the existing approval):
  ```json
  {
    "version": 1,
    "decision": "approved",
    "approved_by": "<actual approver>",
    "approved_at": "<ISO 8601 timestamp with offset>",
    "evidence": "<reference to user approval message>",
    "inputs": {
      "original_sha256": "<sha256>",
      "manuscript_sha256": "<sha256>",
      "copy_map_sha256": "<sha256>",
      "edits_sha256": null
    },
    "diff_sha256": "<sha256>",
    "approved_change_ids": ["<approved change id>"]
  }
  ```
- Use `""` for intentionally empty slots: HTML, editor, audit, and PPTX skip the slot cleanly without creating empty boxes.
- Standalone `check_manuscript_copy.py` returns `0` (`passed`), `1` (`draft`: missing comparison, unapproved diffs, or stale approval), or `2` (`rejected`: invalid inputs, hash/pointer error, or rendered mismatch). In `make_deck.py` and `serve_deck.py`, pass `--original`, `--copy-map`, and optional `--approval` (required only when copy differences exist; zero-diff copy still needs `--original` and `--copy-map` without an approval file). Reaching `layout_checked` requires both `--verify-html` and copy `passed`; missing comparison, unapproved diffs, or edits that materially change effective inputs, copy, or diffs cap status at `draft` until newly approved (unchanged exports or reverting to the approved state with matching bindings can still match the prior approval). Re-run `check_manuscript_copy.py` with `--edits` on exported files to finalize (when the edits came from a `--inheritance-review` run, pass that same `--inheritance-review` file too). Rasterized text inside bitmaps and Office-specific layout adjustments still require visual inspection.

## Produce and edit a complete deck

For delivery from the editing page, use the [local editor](#direct-export-from-the-editor). These commands suit batch production and portable-file delivery.

```bash
python ppt-design-system/scripts/design_replay.py design-pack/design-system.json replay-plan.json --out ./replay-out
python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --original original.txt --copy-map copy-map.json \
  --verify-html --out ./first-draft
python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --edits ./edits.json \
  --original original.txt --copy-map copy-map.json --verify-html --out ./edited-draft
```

Input can be a validated directory or ZIP. The manuscript uses Reuse's semantic structure. Fixed assets come from the pack; replaceable assets come from `--assets`, or registered packed photos via `pack:filename`. `--source` rechecks the source and fixed assets. Initial matching gaps go into `compile-report.json`; complete them explicitly before rerunning.

`--verify-html` uses Node/Playwright/Chromium and accepts `--node /path/to/node`. Both `design_replay.py SYSTEM PLAN --out OUT` and `make_deck.py PACK MANUSCRIPT --original ORIGINAL --copy-map MAP --verify-html --out OUT` write `<out>/previews/slide-01.png`... and a 2-column `<out>/previews/overview.png` by default, reusing screenshots captured during browser auditing. Actual preview paths are recorded in `receipt.json` (for replay) and under `html_layout_verification` in `make-report.json` (for Make). `make_deck.py` retains `replay-audit.json` and marks `make-report.json` as `layout_checked` only when both `--verify-html` passes and copy verification passes (zero-diff copy still requires `--original` and `--copy-map` without needing an approval file; when copy differences exist, a valid user `copy-approval.json` bound to the current inputs and diff is required); omitting `--verify-html`, copy comparison, or required approval caps the result at `draft`. When browser auditing fails (exit `2`), already-captured slide PNGs, their overview image, and diagnostic files remain in the output directory for visual troubleshooting. Visually inspect `previews/overview.png` after Make; layout checking and preview output do not replace editor interaction, visual review, native export inspection, or the existing layout/visual approval process.

If the request began with only a style name/description, pass `--style-request original-request.txt --style-selection style-selection.json` to Make and `serve_deck.py`. This [reference preflight](style-preflight.en.md) checks research/selection evidence before production and writes `style-selection-report.json`. Delegated choice and generated backgrounds do not waive research. Concrete supplied references and explicitly approved reuse keep the existing commands.

For reference-based reuse, pass `--inheritance-review inherited-layout.json` to production and local-editor commands (see the [review checklist](page-composition.en.md#check-inherited-titles-and-emphasis-layers); legacy-format inherited `--edits` patches additionally require `--legacy-review-sha256` from an independent original record as noted above).

- `deck.html` is the offline presentation/editor. It starts with one slide per screen, navigation and full screen. Enable editing, then select a canvas layer or list entry. Drag/resize with the lower-right handle; enter exact geometry, slot text and replacement images in the sidebar. Component text edits independently; position/size changes apply to the group. Replacements support PNG, JPEG and WebP up to 6 MiB.
- Edits can remain in the current browser. Save HTML includes them in an editable copy. Export edits produces `edits.json`, which can be reimported into the same deck or used by the command above to rebuild PPTX/static replay. Rebuild from the original pack and `manuscript.json` (with `original.txt`, `copy-map.json`, and any current `copy-approval.json`); these remain the editing baseline.
- `storyboard.md` supports sequence/task/layout review; `replay.html` supports static layout checks. HTML overflow warnings check text slots; inspect occlusion, focus and reading order separately.
- PPTX supports native text, shapes, straight arrows, single-segment cubic Bézier freeforms, pictures and groups. Curves allow size/stroke adjustment in PowerPoint; moving one node leaves the line in place. This branch experimentally supports [small native tables and data-linked bar/line charts](composition-fit.en.md#native-data-layers), using fixed-row/column data editing and the same export commands. Check fonts and fidelity in the target Office environment. Opening, editing, saving and reopening are separate checks.

### Direct export from the editor

```bash
python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --original original.txt --copy-map copy-map.json \
  --name "Presentation"
```

`--original`, `--copy-map`, and `--approval` (pass `--approval copy-approval.json` when disclosed copy differences exist) are optional flags that run the shared copy check during editor export: missing comparison, unapproved differences, or browser edits that materially change effective inputs, copy, or diffs cap exports at `draft` until newly approved (unchanged exports or edits reverted to the approved state with matching bindings can still match the prior approval; re-run `check_manuscript_copy.py` with `--edits` to finalize). Open the printed link. Export downloads the current editable PPTX or 16:9 PDF; Save HTML creates an offline editable copy. Geometry uses canvas percentages. Undo restores the last drag, resize, text/image edit, reset or import. Current UI labels are Chinese: `编辑` = Edit, `导出` = Export, `撤销` = Undo, `另存 HTML` = Save HTML.

Exports use the edit state when clicked. PPTX uses native production; Chromium PDF puts one slide on each page. Install Node.js, Playwright and Chromium as above, or set `REPLAY_PLAYWRIGHT_PACKAGE`, `REPLAY_CHROMIUM` and `--node`. The editor runs while the server is active, by default at `http://127.0.0.1:8769/`. Saved single-file HTML edits offline; direct PPTX/PDF export uses the local server.

With `--inheritance-review`, PDF export checks protected line breaks/backgrounds and text-slot overflow in print state. Deviations identify the page and layer while retaining current edits for correction. Passing slot checks still requires visual review of overlap and reading order.
