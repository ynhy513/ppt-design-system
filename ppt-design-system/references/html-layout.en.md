# HTML layout and delivery

**English** | [简体中文](html-layout.md)

Read this when Make produces HTML, when extending the editor, or when building a reference/output comparison page. These rules ship with this Skill. No companion web-development Skill, npm guidance CLI or external documentation service is required. Python, Node and browser/export requirements remain those in the [runtime guide](workflow.en.md).

## Choose the layout boundary

| Surface | Layout contract |
| --- | --- |
| **Slide canvas** | Use the existing renderer's supported 16:9 canvas, percentage layer geometry and container-relative type. Fit the whole slide in the available stage. A narrow screen must not independently shrink a title, widen its backing, reorder layers or turn an inherited two-column composition into one column. Record a different source aspect as a production adaptation. A separate reading view can reflow, but is not the slide or its export. |
| **Editor/player shell** | Toolbars, inspector and navigation adapt around the canvas. Use wrapping Flexbox for a row of controls and Grid for stage/inspector regions; keep controls outside exported slide content. Keep visible keyboard focus, source/DOM order and usable form controls. Use the existing [editor](workflow.en.md#direct-export-from-the-editor) rather than recreating its editing/save contract. |
| **Comparison or asset gallery** | Cards can move from two columns to one at narrow widths; the slide preview inside each card keeps its own ratio. This is an evidence page, not a replacement slide renderer. |

Prefer the included Make/replay commands and shared editor assets. New HTML/CSS should fill a demonstrated gap, not introduce a parallel renderer. Preserve source tokens and the [inheritance review](page-composition.en.md#check-inherited-titles-and-emphasis-layers).

For a fixed slide canvas, a minimum pixel font size in `clamp()` must not override the reviewed canvas-relative type scale on phones. Provide zoom or a separate reading view if needed. Do not enlarge title/body independently while keeping their old boxes or backing.

Container units need the **slide itself** to establish the sizing context. Setting `4cqw` without a qualifying canvas container can silently use the viewport or a wider shell, changing type relative to its backing. Put `container-type: inline-size` on each slide at every viewport; a container on the padded stage is not equivalent. Avoid a nested sizing container around text unless its type scale was reviewed for that smaller region.

```css
.slide { position: relative; inline-size: 100%; aspect-ratio: 16 / 9; container-type: inline-size; }
/* Example only: use the current pack's reviewed sizes and geometry. */
.slide-title { font-size: 4cqw; }
```

## Prevent loading shifts, distortion and hidden overflow

- **Reserve media geometry.** Give a known image its real `width`/`height` or give its frame the reviewed `aspect-ratio` before the asset loads. Use 16:9 for slide previews, 4:3 only for an actual 4:3 slot; do not assign 16:9 to every source image. Make images block-level to avoid inline baseline gaps. `aspect-ratio` reserves a box; it does not select a crop or reproduce the reference's composition.
- **Keep subject proportions.** Use `object-fit: contain` for complete characters, diagrams or products. Use `cover` only in a crop-approved photo/background slot, retaining the reviewed focal position. `fill` is reserved for deliberately stretched source surfaces, not people or character faces. For SVG derivatives compare the actual renderer's clipping and paint order with the source; see [asset selection](element-compilation.en.md#select-reusable-assets).
- **Allow shell tracks to shrink.** Use `minmax(0, 1fr)` for flexible Grid tracks and `min-inline-size: 0` on Grid/Flex children where long names or URLs can overflow. Wrap gallery captions and inspector prose; this is not permission to insert breaks into inherited slide titles. Bound ordinary content with `inline-size: 100%`/`max-inline-size`, rather than blindly using `100vw` in a scrolling document.
- **Repair the overflowing component.** Do not hide slide copy or chart labels with clipping, line clamps or a global `overflow: hidden` fix. Reviewed canvas/artwork clipping and visually hidden accessibility text are legitimate separate uses. Keep the renderer's intentional clipping while checking the actual text/data bounds with the shared audit.
- **Keep offline assets local.** Use the pack/production asset paths and existing embedding commands. Do not silently depend on CDN scripts, external fonts or a local filesystem path outside the delivered bundle. A font fallback may run, but is not source typography acceptance.

For a new comparison gallery, this is a starting point for its **surrounding page only**; the active reference still owns slide styling:

```css
.comparison-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
}
.comparison-grid > * { min-inline-size: 0; }
.comparison-grid figcaption { overflow-wrap: anywhere; }
.preview { inline-size: 100%; aspect-ratio: 16 / 9; }
.media-4x3 { inline-size: 100%; aspect-ratio: 4 / 3; }
.media-frame > img {
  display: block;
  inline-size: 100%;
  block-size: 100%;
  object-fit: contain;
}
@media (max-width: 760px) {
  .comparison-grid { grid-template-columns: minmax(0, 1fr); }
}
```

Frames need both the `media-frame` class and their aspect class. Override `object-fit`/`object-position` only for an explicitly approved crop; captions stay outside the fixed media frame.

## Check the delivered HTML, not just CSS

1. Await `document.fonts.ready` and actual image load/decode before final measurements or screenshots; also check the reserved boxes before delayed media loads. A settled font does not prove the requested family rendered: use the existing actual-font audit.
2. Run `audit_replay.cjs` on the generated static replay, with the existing inheritance report/receipt beside it. At a desktop and narrow viewport, inspect the actual player/editor too: one visible slide, canvas ratio, title/backdrop proportions, no unintended page overflow, clipping, collisions or changed reading order. Gallery reflow must not change slide geometry.
3. Exercise navigation, a text edit and any supported image/data edit involved in the task. Save HTML, clear browser state, and open the saved copy offline; check the edited content and local assets. Reuse shared controls and checks. If a custom player was requested, it needs the same actual interaction evidence; the standard renderer's guarantees do not transfer automatically.
4. Check requested exports separately. HTML layout success does not establish editable native PowerPoint or PDF fidelity. Record unavailable browser or target-app verification instead of treating file existence as a pass.

These checks support layout reliability, not reference understanding or cross-model stability. Continue source/output visual review for material, illustration identity and density.

### Close the delivery check

Use `make_deck.py ... --verify-html --node /path/to/node` for the final batch draft. `make-report.json` distinguishes `draft`, `layout_checked` and `rejected`; the real browser result is retained in `replay-audit.json`. Failed verification exits with code 2 while preserving diagnostic files. Missing browser/Node is a failed verification, not a pass. Layout checking is not final visual or native-Office acceptance.

The standard renderer supplies the audit contract. Custom HTML must map slide pages to `main > article` with `data-pattern`, text frames to `.text[data-layer]`, and artwork to `data-layer`; preserve source geometry while adding markers. Visible unmapped text now fails instead of producing an empty check. Keep source-derived `font_size_cqw`, `box`, `rotation` and `canvas_ratio` in the existing `inheritance-report.json`; the pack [inheritance review](reproducibility.en.md#rendered-delivery-and-required-visual-families) emits these automatically for reviewed layers. Do not copy current wrong CSS measurements into the expected values.

Run the audit, read all page/layer errors, repair their binding or type rule, and rerun. Keep the rejected attempt. Saving an editable recovery copy is allowed; do not present it as a layout-checked delivery. An audit mapping and a green technical result do not establish that character/material identity was preserved.

Checks cover every text run in a frame, including later spans, and reject hidden confirmed text. A reviewed single type size applies to all its runs; a source with intentional mixed sizes needs a separately reviewed representation. PDF export checks required fixed-image bytes too, using the same receipt/Make bindings as the replay audit.

## Basis and maintenance

This is a presentation-specific synthesis, not a bundled copy of a web-development Skill. The authoring environment used Modern Web Guidance's `css-layout` and `responsive-design` guides as additional review inputs; they are optional authoring aids, not runtime or installation dependencies. The Skill's measured source/production rules take precedence over generic responsive-page examples.

Primary references checked 2026-12-03: [MDN aspect-ratio](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/aspect-ratio), [Grid flexible tracks](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Values/flex_value), [object-fit](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/object-fit), [font readiness](https://developer.mozilla.org/en-US/docs/Web/API/FontFaceSet/ready). Check target-browser support when adding a new API; this guide does not promise all-browser compatibility.
