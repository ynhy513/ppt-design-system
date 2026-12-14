# PPT-design-system

**English** | [简体中文](README.zh-CN.md)

Turn a reference deck, PDF, screenshot, or even just a style direction into a reusable design pack, then generate editable HTML and PowerPoint from your confirmed copy.

![Death Stranding-inspired cover: a mist-valley landscape, a walker at right, and an English title at left.](docs/images/examples/death-stranding/cover.jpg)

![Eight-page overview of the same handover deck.](docs/images/examples/death-stranding/overview.jpg)

An eight-page handover deck in a Death Stranding-inspired direction, built from copy rather than a ready-made template. [Read the story](docs/examples/death-stranding.en.md) · [Usage guide](docs/usage.en.md) · [Skill instructions](ppt-design-system/SKILL.md)

This is a skill for coding agents with local file and shell access. The agent reviews references and design choices; the included scripts scan, compile, render, and export supported objects.

[HTML layout rules](ppt-design-system/references/html-layout.en.md) ship with the Skill: fixed slide proportions, responsive editor/gallery layout, media sizing and offline edit/save checks. No separate Modern Web Guidance installation is required; the documented rendering/export dependencies still apply.

Final batch drafts can run `--verify-html` together with `--original`, `--copy-map`, and optional `--approval` (required when copy differences exist): Make records `layout_checked` only when both browser audit and copy-fidelity checks pass, capping unverified or unapproved runs at `draft` and retaining failed `rejected` reports. Reviewed type/geometry, declared `font_substitution`, motif stroke/shape checks, and required visual-family bindings run through the shared workflow; a technical pass still needs visual and requested native-format review.

## How it works

**Have a reference?** Extract a pack, match your manuscript in Reuse, then produce and edit the deck in Make. Keep the source pack separate from production extensions. Missing layouts appear in the match report.

**Have only a style description or brand/IP name?** Search for and inspect visual references first, even when the result will use generated backgrounds or the agent chooses the direction. Choose direct IP imagery or independent assets where needed, then compare same-copy rendered directions. Familiarity and remembered success do not establish approved reuse. A supplied concrete reference or an applicable user-approved direction keeps its existing path. [Selection rules](ppt-design-system/references/style-selection.en.md) · [Production preflight and model handoff](ppt-design-system/references/style-preflight.en.md)

![Workflow: Extract builds a design pack; Reuse matches new copy; Make delivers editable slides.](docs/images/workflow.en.svg)

[Full-size diagram](docs/images/workflow.en.svg)

## Quick start

Two ways to run:

1. **From a repository checkout (recommended for running bundled examples):**
   Clone or download the repository, set up Python 3.11 and the [runtime dependencies](ppt-design-system/references/workflow.en.md), and ask the agent to read [SKILL.md](ppt-design-system/SKILL.md). Schemas live at `ppt-design-system/references/design-system.schema.json`, `ppt-design-system/schemas/style-grammar.schema.json`, and `ppt-design-system/schemas/manuscript.schema.json`; runnable examples live outside `ppt-design-system/` at `examples/minimal-pack/` (single-slide pack) and `examples/minimal-data-pack/` (3-page native `bar` / `line` / `table` pack with `examples/minimal-data-source.md`):
   ```bash
   python ppt-design-system/scripts/package_design.py examples/minimal-pack
   python ppt-design-system/scripts/make_deck.py examples/minimal-pack examples/minimal-manuscript.json \
     --original examples/minimal-original.txt --copy-map examples/minimal-copy-map.json \
     --verify-html --out ./minimal-build
   python ppt-design-system/scripts/package_design.py examples/minimal-data-pack --source examples/minimal-data-source.md
   python ppt-design-system/scripts/build_copy_map.py examples/minimal-data-manuscript.json \
     --original examples/minimal-data-original.txt --pack examples/minimal-data-pack \
     --out /tmp/minimal-data-copy-map.json
   python ppt-design-system/scripts/make_deck.py examples/minimal-data-pack examples/minimal-data-manuscript.json \
     --original examples/minimal-data-original.txt --copy-map examples/minimal-data-copy-map.json \
     --verify-html --out ./minimal-data-build
   ```
2. **From an installed skill directory (`ppt-design-system/` copied alone):**
   Copy the entire `ppt-design-system/` folder into your tool's skills directory (for example `~/.agents/skills/ppt-design-system`) and invoke `$ppt-design-system`. Replace `ppt-design-system/` in commands with your installed skill path (`SKILL_DIR`); the pack schemas stay inside `SKILL_DIR`, while `examples/` is at the repository root outside `ppt-design-system/`. Copy `examples/` into your project workspace if you want to run the minimal sample from an installed skill:
   ```bash
   python /path/to/skills/ppt-design-system/scripts/package_design.py ./examples/minimal-pack
   ```

With a reference:

> Use $ppt-design-system to extract a pack from this reference and make a 6–8-slide deck from my confirmed manuscript. Preserve facts and numbers. Report which pages match and which need extensions. Give me editable HTML and a local editing page where I can download PPTX and PDF.

With only a style direction:

> Use $ppt-design-system to make this manuscript in a Death Stranding-inspired direction. I have no template. First let me choose direct IP imagery or independent similar-style assets. Then render 2–3 different directions using the same cover and content-page copy. Let me choose before producing the full deck.

The [worked story](docs/examples/death-stranding.en.md) explains reference research, image decisions, layout gaps and delivery limits.

## Choose an entry

| What you have | Entry | What you receive |
| --- | --- | --- |
| A style description or brand/IP name | Select imagery and direction | Rendered candidates, source evidence and a recorded choice |
| A reference PPTX, PDF or screenshot | Extract | Asset inventory, component coverage and a reviewed design-pack ZIP |
| A `design.md` or other Markdown design specification | Extract | An agent-reviewed pack separating declarations, interpretation, extensions and unknowns |
| A pack and a new manuscript | Reuse | Storyboard, matched layouts, density/slot usage and explicit gaps |
| A reviewed pack and confirmed manuscript | Make | Editable offline HTML, supported native PPTX objects and a 16:9 PDF |

Markdown is interpreted by the agent, not passed through a generic Markdown parser. Third-party brand analyses retain their non-official status. [Markdown input](ppt-design-system/references/markdown-design.en.md)

Image roles determine whether to reuse, search, extend or redraw. For photo needs, the agent can search with Chinese and English keywords, check original dimensions and cropping, and retain source/license conditions. Only distributable assets travel with a reusable pack. [Image roles](ppt-design-system/references/image-roles.en.md) · [Photo sourcing](ppt-design-system/references/photo-sourcing.en.md)

Multi-page production separates shared style anchors from the selected sample’s frame. Review repeated crops and layouts by their role, retain useful repetition, and add images only for named gaps. [Storyboard review](ppt-design-system/references/visual-storyboard.en.md#4-keep-a-selected-sample-from-becoming-a-universal-master) · [Apple, NASA and Oatly cases](ppt-design-system/references/visual-rhythm-cases.en.md)

Identity-bearing surface texture is reviewed alongside palette and type. An optional printed bar finish retains vector hatching and ink wear through offline HTML edits; native PPTX export reports its unsupported finish instead of silently flattening it. [Surface review](ppt-design-system/references/style-guide.en.md#surface-language-and-implementation) · [Format limits](ppt-design-system/references/composition-fit.en.md#native-data-layers)

## Run locally

After the agent maps confirmed copy into the [semantic manuscript format](ppt-design-system/references/coverage-probe.json):

```bash
python ppt-design-system/scripts/serve_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --name "Project review"
```

Open the printed local link. Edit text, replace images, move/resize components, and download the current state through Export. PDF requires Node.js, Playwright and Chromium. Omit `--assets` if no replacement images are needed. [Setup and editor](ppt-design-system/references/workflow.en.md#direct-export-from-the-editor)

For a batch build or portable editable HTML:

```bash
python ppt-design-system/scripts/make_deck.py design-pack.zip manuscript.json \
  --assets ./content-assets --out ./first-draft
```

Open `first-draft/deck.html`. The single-file HTML remains editable offline; direct in-page PPTX/PDF downloads require the local editor.

**Export scope:** native text, images, basic shapes, straight arrows, single-segment cubic Bézier curves and groups. The editor/export path also supports small native tables and data-linked bar/line charts, plus optional fitting among reviewed recipe variants. [Trial usage and limits](ppt-design-system/references/composition-fit.en.md) · [Production and limits](ppt-design-system/references/workflow.en.md#produce-and-edit-a-complete-deck)

The local correction also checks reviewed raster-logo/footer regions and actual line capacity, and makes chart units, ticks and legend display order explicit. Six frozen candidate runs passed browser regression; two full decks were independently rendered in LibreOffice. Source-region annotation and Microsoft PowerPoint acceptance remain separate review steps. See the current overlap-repair evidence and limits below.

## Use stories and reviewed examples

- **Death Stranding-inspired English handover deck.** Eight pages combine a landscape opening, practical handover principles, a route process, and three fictional quantitative exhibits. Official images informed the reference; the final atmospheric image was separately generated. The story explains the new selection entry and distinguishes standard export from a separate native-chart adapter. [Read the story](docs/examples/death-stranding.en.md)
- **Different design languages from public Markdown analyses.** Two fictional manuscripts produced 30 pages across Figma, Mailchimp and Spotify-inspired packs: multicolor sections, yellow/cream/brown editorial pages, and a near-black action interface. These inputs are third-party analyses, not official company specifications. [Figma analysis](https://github.com/VoltAgent/awesome-design-md/blob/main/design-md/figma/DESIGN.md) · [Mailchimp analysis](https://github.com/administrakt0r/design-systems/blob/main/designs/mailchimp.design.md) · [Spotify analysis](https://github.com/VoltAgent/awesome-design-md/blob/main/design-md/spotify/DESIGN.md)
- **Bilingual adaptation with explicit gaps.** An IBM-inspired pack first rejected missing process/comparison layouts, then added them in a production copy. Fifteen Chinese/English pages received layout, editing, color-field and native-text checks. Font substitutions, an inconsistent color-step label and native weight approximation remained documented limits. [Third-party source](https://github.com/VoltAgent/awesome-design-md/blob/main/design-md/ibm/DESIGN.md) · [Official color reference](https://www.ibm.com/design/language/color/)
- **One manuscript, two public templates.** Four rounds produced 18 corrected pages from Colorado State System Fonts and Purdue Polytechnic Gold Widescreen. A six-item checklist took two three-column pages in one pack and one page in the other. Frozen source replays stayed unchanged; a Purdue title edit survived Mac PowerPoint save/reopen. [Colorado State](https://brand.colostate.edu/templates/) · [Purdue](https://polytechnic.purdue.edu/office-marketing-communications/toolbox-guides/templates)
- **Freeze the source before adapting copy.** A Texas A&M Duotone PPTX was replayed with original text, then used for a five-page fictional sensor-loan brief with separate long-title/two-column adaptations. Original replay HTML and screenshot hashes held. [Public template](https://marcomm.tamu.edu/template/presentation-templates/)
- **Image decisions in a mixed report.** A 14-page public US National Park Service PDF received per-page image decisions. Adding the new target location changed one photo from reuse to search; unclear objects stayed unresolved. [Decision workflow](ppt-design-system/references/workflow.en.md#automatic-asset-inventory-and-component-coverage)
- **Editable relationship diagrams.** Fictional manuscripts exercised flows, cycles, hierarchies, swimlanes and Gantt structures. Mac PowerPoint checks covered editing process labels, resizing a Gantt bar and recoloring a return curve, then saving/reopening. [Structural components](ppt-design-system/references/structural-components.en.md)
- **A fog-forest report with role-based image choices.** Search for the 16:9 photo cover, reuse a crop of a CC0 Huangshan original for a 4:3 card, redraw a trend from simulated data, and extend abstract artwork with nine editable shapes. Two placements of the same packed photo rendered in HTML/PPTX. [Image roles](ppt-design-system/references/image-roles.en.md) · [Photo and license](https://commons.wikimedia.org/wiki/File:Dense_fog_over_Huangshan_%28Unsplash%29.jpg)
- **A ten-page, three-chapter pilot.** A screenshot-derived pack supported green chapter pages, a green/blue/white three-column page and white analysis pages. Text edits, image replacement and component movement reached the exported PPTX/PDF. [Follow the walkthrough](docs/usage.en.md#walkthrough-a-ten-page-return-pilot)

These are bounded historical examples, not claims that every reference or model behaves identically. Templates, private inputs, generated decks and test output are not bundled with this documentation.

## Latest update

- **Copy fidelity gate:** Added `check_manuscript_copy.py` and `--original` / `--copy-map` / `--approval` flags on `make_deck.py` to compare normalized copy and rendered HTML/PPTX text against the user's raw UTF-8 text. Added copy or template text must be disclosed with `"origin": "added"` and approved via `copy-approval.json` (checked against effective inputs, content, and diff digests: material edits fail to match until newly approved, while unchanged runs or edits reverted to the approved state with matching bindings can re-match the prior approval); missing copy comparison or unapproved changes cap delivery at `draft`. Explicit `""` empty slots skip HTML, audit, and PPTX rendering cleanly without empty boxes. [Copy check workflow](ppt-design-system/references/workflow.en.md#copy-fidelity-check)
- **Declarative font substitution:** `inherited-layout.json` now supports `font_substitution` (`to` + `reason`) so reviewed fallback fonts are verified in both HTML and PPTX without editing the frozen source pack or skipping overflow/geometry checks. [Inheritance review](ppt-design-system/references/page-composition.en.md#check-inherited-titles-and-emphasis-layers)
- **Schemas, minimal example, and scan skeleton:** Added `ppt-design-system/schemas/style-grammar.schema.json`, `ppt-design-system/schemas/manuscript.schema.json`, runnable `examples/minimal-pack/` (with sample manuscript, raw copy, and copy map), and `extract_review.py scaffold` to generate draft skeletons from scan outputs. [Packaging and scaffold](ppt-design-system/references/workflow.en.md#automatic-asset-inventory-and-component-coverage)
- **Format relaxations and motif checks:** Pack tokens now support `#RRGGBBAA` alpha on fill/stroke (hex only, no `rgba()`), `"shape": "rect" | "ellipse"` on `box` layers (`OVAL` in PPTX), and `tokens.type.*.size` (in cqw) down to `0.6` (`≈ 5.76 pt` on `16:9` `13.333 in` canvas, for short metadata only). `audit_replay.cjs` now catches `<1px` motif strokes (`[stroke_too_thin]`), collapsed rounded-rect circles (`[rounded_rect_deformed]`), and stretched un-typed dots (`[dot_stretched]`) while permitting explicit `ellipse` shapes. [Tools and limits](ppt-design-system/references/reproducibility.en.md#tools-and-limits)
- **Concise Skill & CI setup:** Rewrote `ppt-design-system/SKILL.md` under 900 words across all four routes (`Style selection`, `Extract`, `Reuse`, `Make`), moved detailed rules into bilingual `references/` guides, added `pytest` to dev dependencies, and prepared GitHub test + docs check workflows (remote CI runs once the branch is pushed).
- **Markdown scaffold & source palette/font gate:** `extract_review.py scaffold DESIGN.md` extracts explicit hex or uniquely traceable `var(--name)`/`{colors.name}` colors, `font`-only type drafts, and 1-based line evidence into draft skeletons (requiring manual completion before packaging). `package_design.py --source DESIGN.md` (`source.kind == "markdown"`) enforces declared colors and sans-serif alignment (`markdown-color` / `markdown-font`, unless bound `1:1` per token via `extended` + source-line evidence; legacy calls without `--source` stay compatible). [Markdown scaffold guide](ppt-design-system/references/markdown-design.en.md#scaffold-and-source-verification)
- **Automatic copy-map & precise packaging diagnostics:** Added `build_copy_map.py` (accepting compilable directories or ZIPs) to generate `copy-map.json` across `path`, `path + data_path`, and `page + layers` using deterministic longest-first substring matching (marking unmatched items `"origin": "added"` without generating approval; zero-diff maps pass `check_manuscript_copy.py` while diffs stay `draft`). `package_design.py` now reports exact IDs, paths, and expected inputs for five common errors (`evidence` bounds/cross-page refs, `Incompatible element`, missing `extended` `change`, non-color `chart`/`table` `stroke`, and missing `image` `position`/`fit`). [Copy check workflow](ppt-design-system/references/workflow.en.md#copy-fidelity-check)
- **3-page native data sample:** Added `examples/minimal-data-pack/` (with outer `examples/minimal-data-manuscript.json`, `examples/minimal-data-original.txt`, `examples/minimal-data-copy-map.json`, and `examples/minimal-data-source.md`) covering native `BAR_CLUSTERED` bar charts, marked native `LINE_MARKERS` line charts, and tables mapped via `path` + `data_path`; comparisons and trends must use native `kind: "chart"` rather than fake `box` rectangles.
- **Caught by scripts vs. manual review / Known limitations:** Scripts now intercept unapproved/undisclosed copy additions, rewrites, omissions, leftover template labels, undeclared font substitutions, unaligned Markdown colors/serif swaps, motif `<1px` strokes, un-typed circle deformation, overflow/collisions, and schema errors. **Still requires human review and known limitations:** PPTX source-page previews in `scan` require LibreOffice and Poppler, and PDF previews require Poppler (`--no-source-preview` skips them); data bar lengths are not automatically scaled proportionally to numeric values; gradients are not yet supported; raster-baked text, Office native rendering, image crops, and overall aesthetics require manual review.

### Earlier update: local fonts and collision repair

- Corrected native text leading and inherited top/middle/bottom anchors; browser audits inspect the fonts that actually render. Explicitly registered local font assets can travel in offline HTML with their source/license evidence.
- The editor, browser audit and PDF export share collision checks, including hidden pages and text entering chart frames. Grouped charts need space for every category/series label; invisible table ink/paper bindings are rejected.
- Two contrasting public SlidesCarnival templates each produced a reviewed 12-page production adaptation, replayed three times. Twenty-four native pages were rendered in LibreOffice; both editor paths passed edit/Undo/offline reopen, PPTX/PDF downloads and deliberate collision rejection. 70 Python tests plus five subtests, nine browser tests and nine documentation-checker tests passed locally.
- These production layouts were reviewed by the agent. The independent extraction/selection trial did not establish autonomous density or layout stability, and source replay failures remain separate. Microsoft PowerPoint UI, WPS and Windows compatibility are not established by this regression. [Repair workflow and limits](ppt-design-system/references/reproducibility.en.md#local-font-files-and-collision-repair)

### Earlier documentation update

- All 15 reference guides now have English editions and reciprocal language links. English documentation stays English through internal navigation; automated checks reject missing translations, broken anchors and accidental Chinese fallbacks.
- Added the conditional imagery-and-direction selection entry; Extract → Reuse → Make remains unchanged.
- Added separate English/Chinese README and usage pages with language links.
- Added the Death Stranding-inspired story, including copy/data status and standard-export limits.

The new instructions received format/link validation and ten static scenario walkthroughs. This does not establish independent-model selection stability. Earlier runtime regression results belong to their tested samples.

### Existing review tools

Markdown source fingerprints, explicit style extensions, source/production separation, inherited typography/backdrops and source-backed title line breaks remain part of the workflow. The screenshot color-field checker validates reviewed flat-color bounds; gradients, photos and aesthetics require visual review. The prior release passed 32 Python tests and a Chromium print regression, with color checks across 45 rendered Chinese/English pages and three rejected counterexamples. Windows/WPS and unavailable brand fonts remain outside that evidence. [Color checks](ppt-design-system/references/color-language.en.md) · [Inheritance review](ppt-design-system/references/page-composition.en.md#check-inherited-titles-and-emphasis-layers)

## Credits

- **[@ynhy513](https://github.com/ynhy513)** initiated the project, defined the design-system and component-reuse direction, supplied use cases and reviewed designs.
- **OpenAI Codex** assisted with implementation, testing and documentation.

## License

[Apache 2.0](LICENSE). The Skill originated in Deck AI Studio. External reference images and fonts retain their own rights.
