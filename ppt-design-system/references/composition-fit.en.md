# Reviewed compositions and small data exhibits

[简体中文](composition-fit.md)

Use this optional extension within Reuse/Make when several source-compatible compositions are plausible, or when the manuscript needs a small data exhibit. Extract, Reuse and Make keep their existing responsibilities. These additions are experimental on this branch.

## Make a recipe specific enough to choose

Keep executable geometry in `design-system.json` and matching in `style-grammar.json`; do not create a second template engine. A useful recipe review records:

| Review item | What changes the decision |
| --- | --- |
| Relationship and role | The page's claim, comparison, sequence or evidence task |
| Source evidence | Actual source region or specification passage; distinguish measured from inferred rules |
| Visual behavior | Alignment, whitespace, paths, image treatment and field proportions, alongside palette and typography |
| Inherited / extended | Protected source groups versus new production geometry |
| Capacity | Required fields, item counts, limits and rendered wrapping |
| Counterexample | Content or density that makes this recipe inappropriate |
| Evidence | Same-copy render, thumbnail review and actual target export |

Put the selection rationale in the recipe's existing `layout` field and the element's `use`/`change` fields; keep detailed comparisons outside the frozen pack. Name alternate recipes with the existing `variant`. A warm editorial reference may favor an open cream field and a serif headline; a technical reference may favor alignment and rules. These are examples to verify against the active source, not universal style presets. A role name or word count cannot establish fit by itself.

## Bounded fitting among reviewed variants

The optional helper tries the unchanged manuscript first, followed by one or two reviewed variant assignments. It changes only chapter `variant` values. It does not invent layouts, shrink fonts, widen backing shapes, rewrite text, split pages or modify the source pack. An explicit manuscript variant remains locked. Candidates must already exist in the production pack with source evidence and, for reference-based work, an inheritance review.

```json
{
  "version": 1,
  "source_sha256": "SOURCE_SHA256",
  "candidates": [
    {
      "id": "reviewed-wide",
      "variants": {"insight": "wide"},
      "reason": "The reviewed wider composition preserves the full claim and inherited type scale.",
      "evidence": ["source-page"]
    }
  ]
}
```

```bash
python scripts/try_layouts.py production-pack manuscript.json layout-review.json \
  --inheritance-review inheritance-review.json --out fit-trial
```

Use the original `--style-request` and `--style-selection` arguments when the task originated from a style description. The same production preflight applies. Install the browser dependencies described in [runtime commands](workflow.en.md#produce-and-edit-a-complete-deck).

Each attempt retains its candidate manuscript, compile report and successful compile's replay/editor/PPTX. `browser-report.json` checks actual rendering at 1200/390 px; `fit-report.json` identifies the first technical fit. Missing browser verification stops selection. A failed candidate remains visible, and no passing candidate leaves `selected: null` with exit code 2. Outputs must be outside the input pack. Technical fit is not a visual ranking or user approval: inspect the retained pages against the source before delivery. A real content/density gap still needs the existing extension review.

## Protect source regions and rendered capacity

Use the existing inheritance-review sidecar; the source pack and the three modes stay unchanged. For each reviewed production pattern, optionally add:

```json
{
  "source_pattern": "content",
  "background": true,
  "layers": {"title": {}},
  "text_capacity": {"title": 2, "caption": 2},
  "protected_regions": [{
    "id": "logo", "box": [83, 2, 14, 15],
    "reason": "Keep new foreground content clear of the source logo",
    "evidence": "Source page 2, upper-right raster logo"
  }]
}
```

Coordinates are percentages of the slide. Derive regions from the actual source replay and confirm them visually; the helper does not discover logos automatically. A protected region requires background inheritance, including its artwork fingerprint. Give every region a unique ID, reason and source address. Record capacity for known top-level text-layer IDs at the reviewed geometry/font; this is a maximum actual rendered line count, not a word-count guess. Existing `lines` bindings still protect exact deliberate breaks. Test a long-copy counterexample before accepting a recipe, and recheck capacity when its geometry changes.

Make embeds the same validated review in its report and portable editor, and includes it in the edit fingerprint. Browser replay and PDF checks reject visible text ink, data frames, images or solid boxes overlapping a protected region; empty portions of text slots do not fail. The editor warns on the current page and blocks export while this review fails. Local PPTX downloads also run the browser audit, so they now require the same browser runtime as PDF. Batch Make still generates a candidate: run `audit_replay.cjs` before claiming fit. Review thin vector paths, transparency, foreground masks and visual balance manually; these checks do not establish aesthetics or native PowerPoint fidelity. Missing region annotations remain a review gap.

## Native data layers

For quantitative evidence, select the chart from the analytical question before styling it. This small implementation supports horizontal grouped bars for discrete comparisons, lines for ordered equally spaced observations, and rectangular text tables. Unequal intervals, negative values, stacks, dual axes, pie charts, irregular tables and arbitrary chart styling remain unsupported; choose another reviewed rendering route for those needs.

Top-level `chart`/`table` layers use an ordinary string slot containing compact JSON, so the existing semantic compiler remains unchanged. Each slot still has the recipe's character limit, at most 600 characters. This is a bounded exhibit, not a spreadsheet editor. Data layers inside motifs are unsupported.

```json
{
  "kind": "chart", "id": "adoption", "slot": "data",
  "box": [6, 40, 55, 46], "chart_type": "bar",
  "type": "body", "ink": "ink", "fill": "paper",
  "stroke": "rule", "weight": "fine", "palette": ["accent"]
}
```


Optional `"chart_finish": "printed"` on a horizontal bar layer adds first-series diagonal hatching, deterministic ink-dropout masks and dotted gridlines. Subsequent series keep their palette fill with the same wear; legends match. The default `flat` path retains its existing rendering. Both Python HTML and offline redraw keep the exact quantitative rectangles, labels, zero and missing states. Use it only where those features fit the source; this bounded preset does not reproduce arbitrary hand lettering or print textures.

Printed finish is verified for HTML. Native PPTX export rejects it with an explicit support gap, rather than silently dropping the style; browser PDF output needs its own requested-export check. For batch HTML use `--html-only`. A flat native adaptation must be deliberately reviewed as a different output. Inheritance review flags a changed `chart_finish` just as it flags changed series colors.

A chart slot contains `{"categories":["Trial","Routine"],"series":[{"name":"Weekly adoption","values":[24,68]}],"unit":"%"}`. Supply 1–6 unique categories (at least two for lines), 1–2 named series and finite nonnegative numbers. Percentages use 0–100. `null` means missing; lines break at missing points. Axes start at zero. Category order, units, source, sample and limits remain the author's responsibility. Distinguish illustrative figures from observed data.

A `table` layer uses the same common style fields, replaces `chart_type`/`palette` with `header_fill`, and accepts `{"headers":["Measure","Value"],"rows":[["Adoption","68%"]]}`. Support is 2–4 unique columns and 1–6 complete rows of text. Use an explicit missing marker. Labels are literal text; formula-like labels starting with `=` are rejected.

HTML renders chart SVG plus an accessible data table, or a semantic visible table. In the editor, select the data slot, edit the fixed rows/columns and click `应用数据` (Apply data). Undo and saved HTML retain changes. Independent conclusion text does not update automatically; review it after changing numbers. The local editor exports current data through the same PPTX/PDF path. Row/column insertion is not provided.

PPTX contains a native chart with an embedded workbook, or a native table with editable cells. Units appear once in an editable chart heading; tick/point labels use plain numbers, with five explicit major ticks. Horizontal charts display the native legend order (last series first) in both HTML rendering paths and PPTX; the workbook order and color/value associations remain unchanged. Reversed categories explicitly place their value axis below the bars. PowerPoint manages chart plotting and label geometry, so HTML and PPTX are not pixel-identical. Proprietary fonts may substitute; native fonts use regular/bold flags. Require actual target PowerPoint open/edit/save/reopen and screenshot review before claiming compatibility. An embedded workbook or a browser screenshot alone does not prove this. Keep frozen-pack hashes and production extensions separate in the trial evidence.


Native table export uses explicit point-based line spacing to match the CSS leading. A native client can still expand rows to fit wrapped cell text; reserve space and inspect the table against its caption in the actual export. The optional integration regression is `python -m pytest scripts/test_native_chart_render.py -q`; it checks real LibreOffice output when the renderer and `pdfplumber` are installed, otherwise reports a skip. A skip is not native acceptance.

Grouped bars reserve at least `1.4 × type size × series count` per category inside the plot, after legend/unit/axis allowances. HTML, offline editing and native writing share that bound; it is a conservative capacity screen, not proof of native fit. If rejected, choose a taller reviewed composition or split the data without shrinking inherited type. Native category axes explicitly use interval 1 and horizontal text. [OOXML's interval field](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.charts.ticklabelskip?view=openxml-3.0.1) alone did not prevent this trial's LibreOffice label suppression; its [axis importer](https://github.com/LibreOffice/core/blob/master/oox/source/drawingml/chart/axisconverter.cxx) also treats explicit zero rotation differently. Check that every category and value remains visible, in order and clear of the marks, after rendering and data edits. A correct workbook does not prove label visibility. This does not establish Microsoft PowerPoint compatibility.

## Branch trial evidence

The 2026-11-29 local trial used the same five-page synthetic manuscript in two previously reviewed public-source design studies: Mailchimp-inspired editorial and Vercel-inspired technical layouts. These are not new official company templates or a fresh extraction benchmark. Each retained the failing narrow-title render and selected a reviewed wider composition at the original type scale/tracking. Both five-page decks passed Chromium at 1200/390 px. All source-pack hashes and all style tokens remained unchanged; three data layouts per style were recorded as production extensions.

The real editor path passed chart/table data edits, redraw, Undo, rejection of a too-small chart and invalid imported geometry, saved HTML reopened in a fresh offline context, and current-state PPTX/PDF downloads. Exported chart values and native table cells reconciled with the editor, and the PDF had five 16:9 pages. The suite passed 62 Python tests plus five subtests, nine documentation-checker tests, Skill validation and JavaScript syntax checks. PowerPoint itself could not be tested because the Mac was locked and no document session was connected. Native Office edit/save/reopen, font substitution and visual fidelity remain unverified; this is a candidate branch, not a release acceptance.

### Corrective regression on public templates

The subsequent local correction reused all six frozen candidate selections (three per RIT Arrows/McMurry template), without resampling the model. The old McMurry review copies failed the new source-region check at the long title and three captions; the production copies reserve the logo/footer without changing type/color tokens, wording, data or page selection. All six corrected eight-page decks passed Chromium at 1200/390 px. Source-region annotations and the production geometry repairs were reviewed input, not autonomous extraction results.

Two representative complete decks (16 pages) were independently rendered by LibreOfficeDev 26.8. Numeric values, the missing week, one unit heading, legend display order and the bottom bar axis reconciled with the corrected rendering contract. Programmatic chart edits were saved, reopened and rendered again. This is renderer and API evidence, not Microsoft PowerPoint UI acceptance. The RIT raster source page numbers and independent narrative captions still require production review; automatic data edits do not reconcile prose. No release is authorized by these results.
