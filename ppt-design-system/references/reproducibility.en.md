# Reproduce a design language

**English** | [简体中文](reproducibility.md)

For handoff to another designer, model or renderer, derive `STYLE.md` and `design-system.json` from shared evidence. One explains judgments; the other locks replayable colors, type, radii, strokes, slots and motifs. Accept reproduction through the executable pack and actual renders.

## Select and approve the design language

1. Group same-scale references by canvas, type hierarchy, axes, image grammar and repetition. Choose one primary family and record supporting uses, exclusions and pages. Leave uncovered pages unclassified. Check each distinctive rule against a representative and contrast page. Resolve style conflicts through task scope and selected evidence.
2. Record source page/region per rule, with native PPTX IDs when available. Separate facts, inference and extensions. Measurements apply to observed samples; transplanted values, fallback fonts and new components are extensions. Unresolved identity rules stay unresolved in `STYLE.md` until evidence supports freezing.
3. Make visual judgments executable: shared top edges, image/text areas and whitespace direction; colors on canvas, titles, labels and within imagery. Image rules need role, subject/text-safe space, crop, color/light and replacement conditions. Distinguish retained original assets from transferred treatments.
4. Encode only reviewed rules. Bind color/type/radius/stroke rules to IDs; layouts name page tasks, families and rules. Multiple reviewed variants may remain selectable. New compositions start as extensions and enter candidates after evidence/review. Keep old versions and rerun affected samples when the pack changes.
5. Before freezing, replay representative pages with original copy and compare against actual sources on the same canvas. Record background, title ink height/left axis, line breaks, backing thickness and side padding. Mark approximated screenshot fonts/backgrounds. Replacement copy reveals variable rules. Record bilingual wrapping, type/backdrop sizing and contrast adaptations in production and select them via `variant`, leaving the baseline independent. If a legacy pack contains only production values, reconstruct that page type's source baseline first.

## Reproduction and review

- **Single page:** fill reviewed slots; compare subject placement, proportion and text-safe regions before cropping replacement photos. Check long titles/body and CJK/Latin mixtures.
- **Multiple pages:** select by narrative role. Reuse the same `motif` for callbacks; approved layouts control scale/highlights. Critical order lives in `sequences`, defining permitted patterns, focus, density and strength per step.
- **Asset replacement:** compare source/output using new images and redrawn shapes. Check visual-language continuity, topic over decoration, and composition after hiding brand/original imagery. If the treatment only works with source assets, revisit roles and relationships.
- **Original backgrounds:** when fidelity requires them, register approved 16:9 art, SHA-256 and source evidence in family `backdrop`. Export source background layers separately beneath new content. Use a separate reconstructed-background pack for replacement review.
- **Across models:** freeze pack, page roles, content, assets and runtime. Models independently submit pattern IDs/slots. Repeated identical mappings should reproduce; different approved layouts need separate focus/order/family review. Do not conflate deterministic rendering with independent visual-selection performance.
- **Two scales:** inspect thumbnail rhythm/focus first, then contrast, weight, crops, collisions and space at viewing size. Assess narrative importance, density and visual strength separately. Title/image must support the same relation. Fix incorrect families, assets, reading order, occlusion or overflow before rechecking.
- **Local detail:** trace source region → rule → actual layer/slot → render observation. Recheck bindings with changed copy/wrapping. Keep technical/visual results distinct; uncertain sources or renderer limits remain unresolved/unreplicated.
- **Type/backdrops:** [check inherited layers](page-composition.en.md#check-inherited-titles-and-emphasis-layers), size ratios and text/backing positions. Record deliberate changes and compare actual glyphs, lines, backing extent and occlusion.
- **Color fields/rhythm:** review [color roles](color-language.en.md) in actual output, not just token presence. Flat areas can use screenshot coverage; photos/gradients/state meaning still need visual/semantic review.

## Effective fonts and text anchors

The existing inheritance review also emits reviewed canvas ratio, layer boxes and text `font_size_cqw`. Shared browser/editor/PDF checks compare those values with actual output, so a responsive CSS minimum cannot silently override the frozen scale. Only reviewed layers are protected; visual review remains necessary.

PPTX catalog type tokens retain direct `font`/`pt`/`align`, plus `resolved_type` and `resolved_type_origins` for available layout/master candidates. These are native-property evidence, not installed-font or full mixed-run rendering guarantees. `vertical_align` records shape → layout → master-placeholder → DrawingML-default inheritance with its origin; unsupported anchors stay null and are listed in `unsupported_anchor`. Insets remain separate measurements. Review paragraph spacing, bullets, mixed runs and conflicting defaults on the actual source render before binding a uniform text component.

Text layers optionally set `vertical_align` to `top`, `middle` or `bottom`, consistently in HTML and native PPTX. Omitted fields preserve the legacy `middle`; source extraction must explicitly carry its observed/resolved anchor. Inheritance review rejects a change to that anchor. Use native text-frame coordinates and insets, not the visible ink box, to derive geometry.

`audit_replay.cjs` records declared and actual platform font families for text, visible table cells and chart labels using Chromium's `CSS.getPlatformFontsForNode`. For Latin text it rejects a concrete primary family that did not render. Generic families are recorded, not identity-approved; pure CJK and script-specific fallback still require glyph review. Loaded custom font aliases can differ from binary family names. Audit and PDF export share this check; local PPTX downloads already run the audit. Offline editor warnings alone do not prove fonts are available, and batch Make can generate an unaccepted draft before audit. Fonts are not automatically sourced, installed or licensed; HTML embedding requires the explicit registration below.

When a font is missing, retain the failed source replay and obtain an appropriately licensed local font, rerun in a runtime containing it, or declare `font_substitution` in `inherited-layout.json` ([check inherited layers](page-composition.en.md#check-inherited-titles-and-emphasis-layers)) for production. Never switch to Arial, relabel a fallback as the source font, shrink type, alter title frames, or enlarge a highlight just to clear source checks. A failed source pack can be retained for diagnostics but cannot become the approved baseline. Native PowerPoint still needs its own font and edit/save/reopen checks.

### Local font files and collision repair

When licensed local font files are supplied, the existing `assets/assets-manifest.json` can optionally register `font_faces`. Each face needs `family`, `file`, `sha256`, `weight` (100–900), `style` (`normal` or `italic`), `license`, `license_file`, `license_sha256`, `source_url` (HTTPS) and `distribution_basis`. File paths are relative to `assets/`; retain actual redistribution evidence and the license file. Directory and ZIP validation check paths, fingerprints and metadata. Make/replay embed registered TTF/OTF/WOFF/WOFF2 files into offline HTML, without installing them or changing type tokens. This is explicit packaging, not automatic sourcing or a legal determination. PPTX does not embed these font binaries: the recipient's native application still needs appropriate fonts.

The editor, browser audit and PDF export share text collision/overflow checks, including page text intersecting data frames. Editor export measures hidden slides too, after fonts are ready. Where available, canvas ink metrics distinguish painted glyphs from DOM font ascent/descent boxes; unsupported/mismatched metrics fall back to conservative range bounds. The check is a screen, not proof of all occlusion or script shaping. The editor names affected layers, and Undo can recover after export rejection. Native text leading is written in absolute points derived from the same type size/leading token, avoiding an additional multiplication by the font's intrinsic line height.

Repair the actual composition: title components carry headlines, prose components carry paragraphs, and native data exhibits need their own clear regions. When a full finding/caveat plus its chart cannot fit at the inherited scale, split them in a production copy and keep the complete content once in order. Check the corrected exported pages as well as the rejection counterexample. Do not present the still-overlapping intermediate image as a fixed result or infer autonomous layout stability from manually reviewed repairs.

## Tools and limits

The [schema](design-system.schema.json) defines allowed fields. `patterns` are ordered 16:9 layers: text, boxes, lines, curves, images and motifs. Positions use canvas percentages; font sizes/radii use container width; strokes use a 1600 × 900 reference canvas. Layers reference named tokens; layouts position/scale/remap motifs.

Color tokens accept `#RRGGBB` or `#RRGGBBAA` only (never `rgba()`; alpha is allowed only on fill and stroke, never on `text.ink`, `patterns.*.background`, or `AA=00` to hide text). `box` layers accept optional `"shape": "rect" | "ellipse"` (default `"rect"`; when `"ellipse"`, `radius` is optional and ignored, rendering as `border-radius: 50%` and `data-shape="ellipse"` in HTML and `MSO_SHAPE.OVAL` in PPTX). Declare `"shape": "ellipse"` explicitly for both true circles and deliberate non-1:1 ellipses rather than faking circles with `"rect"` and a large `radius`. On a 16:9 `13.333 in` canvas (`1 cqw = 9.6 pt`), `tokens.type.*.size` (in cqw; `font_size_cqw` is only the `inheritance-report.json` output field) reaches `0.6` (`≈ 5.76 pt`); values below `1.0 cqw` are for short metadata (`folio`, `footer`, `pill`, `caption`, `kicker`) only, not readable body copy.

Motifs declare text slots in `motifs`. A layout's `motif` layer uses `box` for placement and `bindings` to map each component slot to one page slot, for example `{"party-1": "aside-party-1"}`. Recipes fill page slots and rendering resolves bindings. Motif graphics scale with placement; bound text retains slide type sizing. Bound motifs support text, boxes, lines and single-segment cubic Bézier curves in HTML/native PPTX.

Use `rotation` for slanted boxes, short titles and images. Register selected source pictures in `fixed_assets` with file, SHA-256 and one source-picture object. Source-backed runs compare original image bytes. Replaceable images remain manuscript slots. Check rotated bounds, occlusion and visual balance.

`storyboard.json` contains `version: 1` and `pages`; each page has `id`, `role`, `pattern`, `focus`, `density`, `weight`, `slots`, with focus naming a layer ID. When sequences exist, supply `sequence`; every page must satisfy its allowed pattern/focus/strength.

Run from the repository root into a new output directory, retaining earlier evidence.

```bash
skill=ppt-design-system
python "$skill/scripts/design_replay.py" design-system.json storyboard.json \
  --source /path/to/reference.pptx --assets /path/to/replacement-assets --out /path/to/new-run
node "$skill/scripts/audit_replay.cjs" /path/to/new-run/replay.html
```

- `--source` checks fingerprints, page counts and supplied PPTX object numbers. For PPTX replacement, it also rejects media byte-identical to embedded originals. Recompressed copies, screenshots and PDF image provenance need source/visual review. Supply the source for first freezing; later approved-pack replay receipts state whether source checking ran.
- Pictures/fixed backgrounds stay within `--assets` and are embedded offline. `receipt.json` records pack/storyboard/renderer/HTML/asset hashes and actual original backgrounds. Browser checks use local Playwright/Chromium, selectable through `REPLAY_PLAYWRIGHT_PACKAGE` and `REPLAY_CHROMIUM`.
- Checks cover source addresses, allowed families/patterns, fields, bounds, bindings, sequence, Chromium text collisions/overflow, motif geometry (`[stroke_too_thin]` < 1.0px rendered stroke, `[rounded_rect_deformed]` when `rect` with `radius >= 15` cqw squashes below `0.45 × min(w, h)`, and `[dot_stretched]` when un-typed `rect` circular dots with `radius >= 15` cqw and rendered short side `<= 40px` exceed `1.35` aspect ratio; explicit `shape: "ellipse"` is permitted), and image loading. Reports include versions and screenshot hashes. Same-runtime screenshots can check replay consistency. Reaccept when fonts, OS, browser or medium change. Focus, evidence-supported inference and family recognition after replacements require design review.
- The command renders reviewed packs into HTML visual samples. Collect web/image/PDF evidence through the [extraction guide](style-guide.en.md).

## Fixed original asset acceptance

Declare `required_fixed_assets` when a layout must retain original PPTX foreground media. Keys are top-level image-layer IDs; `asset` names a `fixed_assets` entry and `purpose` describes its page role.

```json
{
  "left-paper": {
    "asset": "creased-paper",
    "purpose": "Carry the left party and its constraints"
  }
}
```

Packaging, compilation and replay check the binding to the required original. Receipts record required layers, purposes, evidence IDs and asset hashes per page. Keep `receipt.json` beside HTML for browser checking of rendered layers, visible areas and actual embedded bytes. `requiredFixedAssetChecks` records counts per width; checking old HTML alone yields zero. Separately compare source/output for occlusion, role and hierarchy.

## Rendered delivery and required visual families

Use the existing inheritance-review input to declare a defining visual family required by the selected reference/task. Add `visual_requirements` beside `reviews`/`extensions`; each entry needs source evidence IDs from `source_system`, a reason, a `reuse`/`extend` decision, and actual pattern/layer uses:

```json
"visual_requirements": {
  "characters": {
    "evidence": ["source-character-family"],
    "reason": "The approved direction uses this geometric character family on the opening",
    "decision": "extend",
    "uses": [{"pattern": "opening", "layer": "characters"}]
  }
}
```

Bind each use to an `image` or `motif` layer. `pending`/`exclude`, an empty use list, a generic text/box substitute, and uses confined to layouts absent from the actual deck are rejected for a declared requirement. Do not register every optional decoration as required. An extension should preserve observed silhouette/face/proportion rules; a functional icon is not automatically an equivalent character family.

The result carries `required_visuals` into the existing browser/editor/PDF helper, which checks the mapped layer is present, nonzero and visible. For an original image use `required_fixed_assets` too to protect its bytes. These checks enforce the declared binding/presence, not the artwork's aesthetic or semantic identity; compare actual source/output and keep unsupported extension or extraction claims unresolved.

For a PDF vector group's fixed PNG derivative, keep its reviewed `catalog_refs` in the evidence and the derivative's source links/fingerprint in the manifest. PDF fixed assets require that derivative chain; they do not use PPTX's native-media `source_sha256` field. Checking the PDF fingerprint/page count and approved derivative does not independently re-extract or validate the path selection. PPTX fixed originals keep their existing native-object/media checks. Make carries required-image bindings into its report for browser byte checks as well as layer presence.

For final batch HTML use `make_deck.py ... --verify-html`. The static replay must pass the shared browser audit before its Make report can say `layout_checked`; otherwise it remains `draft` or `rejected`. Rejected files are retained for correction. Text, media, offline editing and requested native exports still need the actual task-specific checks; this status is not full source-fidelity acceptance.
