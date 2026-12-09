from copy import deepcopy
from hashlib import sha256
import json

from PIL import Image
import pytest
from jsonschema import ValidationError

from design_replay import check_plan, check_source, check_system, make_renderer, render
from check_inherited_layout import check_inherited_layout, verify_inherited_layout
from review_variants import apply_review
from structural_components import handoff_swimlane, standard_motif, variant_options


@pytest.fixture
def design_system():
    return {
        "version": 1,
        "source": {"kind": "image", "sha256": "0" * 64, "pages": 2},
        "primary_family": "main",
        "families": {
            "main": {"scope": "primary", "pages": [1], "reason": "Main identity"},
            "guest": {"scope": "excluded", "pages": [2], "reason": "Guest brand"},
        },
        "evidence": {
            "main-page": {"page": 1, "region": [0, 0, 100, 100], "finding": "Main layout"},
            "guest-page": {"page": 2, "region": [0, 0, 100, 100], "finding": "Guest layout"},
        },
        "rules": {
            "main-rule": {"kind": "inferred", "policy": "locked", "statement": "Keep the main layout",
                          "evidence": ["main-page"]},
            "guest-rule": {"kind": "observed", "policy": "variant", "statement": "Use for guest pages",
                           "evidence": ["guest-page"]},
        },
        "tokens": {
            "colors": {"paper": "#FFFFFF", "ink": "#20182C"},
            "type": {"body": {"font": "Arial, sans-serif", "size": 2, "weight": 400, "leading": 1.2}},
            "radii": {}, "strokes": {},
        },
        "token_rules": dict.fromkeys(["colors.paper", "colors.ink", "type.body"], "main-rule"),
        "motifs": {},
        "patterns": {
            "editorial": {
                "family": "main", "role": "comparison", "reason": "Compare peers", "rules": ["main-rule"],
                "background": "paper", "layers": [
                    {"kind": "text", "id": "title", "slot": "title", "box": [10, 10, 80, 10],
                     "ink": "ink", "type": "body", "align": "center"},
                ],
            },
        },
    }


def test_markdown_source_is_distinct_and_retains_fingerprint_guard(design_system, tmp_path):
    source = tmp_path / "design.md"
    source.write_text("# Design\nPaper: #FFFFFF\n", encoding="utf-8")
    design_system["source"] = {"kind": "markdown", "pages": 1,
                               "sha256": sha256(source.read_bytes()).hexdigest()}
    del design_system["families"]["guest"]
    del design_system["evidence"]["guest-page"]
    del design_system["rules"]["guest-rule"]
    design_system["evidence"]["main-page"]["finding"] = "design.md lines 1-2; document declaration, not measured pixels"
    check_system(design_system)
    check_source(design_system, source)
    source.write_text("# Changed specification\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Source SHA-256"):
        check_source(design_system, source)


def test_typography_retains_precise_weight_tracking_and_safe_unicode_font(design_system):
    style = design_system["tokens"]["type"]["body"]
    style.update(font="Söhne Mono, Arial, sans-serif", weight=653, tracking=-0.035)
    check_system(design_system)
    draw, _, _ = make_renderer(design_system, None, set())
    layer = design_system["patterns"]["editorial"]["layers"][0]
    html = draw(layer, {"title": "Sample"}, "test")
    assert "653 2cqw" in html and "letter-spacing:-0.035em" in html and "Söhne Mono" in html
    revised = deepcopy(design_system)
    del revised["tokens"]["type"]["body"]["tracking"]
    assert any("tracking" in issue for issue in check_inherited_layout(design_system, revised, {
        "source_pattern": "editorial", "production_pattern": "editorial", "layers": {"title": {}}}))
    style["font"] = "Arial; color:red"
    with pytest.raises(ValidationError):
        check_system(design_system)


def test_vertical_alignment_is_rendered_and_inherited(design_system):
    original = deepcopy(design_system)
    layer = design_system["patterns"]["editorial"]["layers"][0]
    review = {"source_pattern": "editorial", "production_pattern": "editorial", "layers": {"title": {}}}
    layer["vertical_align"] = "middle"
    assert not check_inherited_layout(original, design_system, review)  # Legacy default.
    for anchor, css in [("top", "flex-start"), ("bottom", "flex-end")]:
        layer["vertical_align"] = anchor
        check_system(design_system)
        draw, _, _ = make_renderer(design_system, None, set())
        assert f"align-items:{css}" in draw(layer, {"title": "Two\nlines"}, "p1")
        assert any("vertical_align" in x for x in check_inherited_layout(original, design_system, review))
    layer["vertical_align"] = "justify"
    with pytest.raises(ValidationError):
        check_system(design_system)


def test_excluded_family_cannot_enter_via_a_color_token(design_system):
    design_system["token_rules"]["colors.ink"] = "guest-rule"
    with pytest.raises(ValueError, match="Excluded source evidence"):
        check_system(design_system)


def test_inherited_layout_detects_wider_title_field_and_typography_drift(design_system):
    original = design_system
    original["patterns"]["editorial"]["layers"].insert(
        0, {"kind": "box", "id": "highlight", "box": [10, 10, 80, 10], "fill": "paper"})
    production = deepcopy(original)
    review = {"source_pattern": "editorial", "production_pattern": "editorial",
              "layers": {"title": {}, "highlight": {}}}
    assert not check_inherited_layout(original, production, review)

    production["patterns"]["editorial"]["layers"][0]["box"][2] += 4
    production["tokens"]["type"]["body"].update(size=1.8, leading=1.4)
    issues = check_inherited_layout(original, production, review)
    assert any("highlight → highlight: box" in issue for issue in issues)
    assert any("title → title: size" in issue for issue in issues)
    assert any("title → title: leading" in issue for issue in issues)

    review["layers"]["title"] = {"size": 1.8, "reason": "Long title variant"}
    issues = check_inherited_layout(original, production, review)
    assert [issue.split(": ")[0] for issue in issues] == [
        "title → title", "highlight → highlight",
    ]
    assert not any("size" in issue for issue in issues)


def test_inheritance_review_covers_used_patterns_and_guards_backdrop(design_system, tmp_path):
    layers = design_system["patterns"]["editorial"]["layers"]
    layers.insert(0, {"kind": "box", "id": "highlight", "box": [10, 10, 80, 10], "fill": "paper"})
    (tmp_path / "original.json").write_text(json.dumps(design_system))
    production = deepcopy(design_system)
    revised = production["patterns"]["editorial"]["layers"]
    revised[1]["box"] = [10, 10, 75, 10]
    binding = {"box": revised[1]["box"], "reason": "Leave room for the folio"}
    record = {
        "source_system": "original.json",
        "reviews": {"editorial": {"source_pattern": "editorial", "layers": {"highlight": {}, "title": binding}}},
        "extensions": {"new-layout": "Reference has no matching layout"},
    }
    path = tmp_path / "review.json"
    path.write_text(json.dumps(record))
    page = {"id": "cover", "pattern": "editorial", "slots": {"title": "开放小站\nOpen Desk"}}
    assert set(verify_inherited_layout(path, production, [page, {"pattern": "new-layout", "id": "interior"}])) == {
        "editorial", "new-layout",
    }
    rendered = verify_inherited_layout(path, production, [page])["editorial"]
    assert rendered["canvas_ratio"] == 16 / 9
    assert rendered["layers"]["title"]["font_size_cqw"] == 2
    assert rendered["layers"]["title"]["box"] == revised[1]["box"]
    with pytest.raises(ValueError, match="Missing inheritance review for: missing"):
        verify_inherited_layout(path, production, [page, {"pattern": "missing"}])
    binding["lines"] = 2
    path.write_text(json.dumps(record))
    verify_inherited_layout(path, production, [page])
    record["reviews"]["editorial"]["background"] = True
    path.write_text(json.dumps(record))
    assert verify_inherited_layout(path, production, [page])["editorial"]["background"] == "#FFFFFF"
    production["patterns"]["editorial"]["background"] = "ink"
    with pytest.raises(ValueError, match="background #FFFFFF → #20182C"):
        verify_inherited_layout(path, production, [page])


    production["patterns"]["editorial"]["background"] = "paper"
    color_only = {"source_pattern": "editorial", "production_pattern": "editorial", "background": True, "layers": {}}
    assert not check_inherited_layout(design_system, production, color_only)
    production["families"]["main"]["backdrop"] = {"sha256": "a" * 64}
    assert check_inherited_layout(design_system, production, color_only) == ["background artwork changed"]
    del production["families"]["main"]["backdrop"]
    verify_inherited_layout(path, production, [page], boxes={"cover": {"title": binding["box"]}})
    with pytest.raises(ValueError, match="cover/highlight: edited box"):
        verify_inherited_layout(path, production, [page], boxes={"cover": {"highlight": [10, 10, 90, 10]}})
    for title in ("开放小站", "开放小站 Open Desk", "开放小站\n "):
        with pytest.raises(ValueError, match="cover/title: expected 2 explicit non-empty text lines"):
            verify_inherited_layout(path, production, [{**page, "slots": {"title": title}}])
    revised[0]["fill"] = "ink"
    with pytest.raises(ValueError, match="highlight → highlight: fill"):
        verify_inherited_layout(path, production, [page])
    revised.reverse()
    with pytest.raises(ValueError, match="Relative layer order changed"):
        verify_inherited_layout(path, production, [page])
    del binding["reason"]
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="reviewed change requires a reason"):
        verify_inherited_layout(path, production, [page])


def test_required_visual_family_needs_an_actual_page_use(design_system, tmp_path):
    # Synthetic mark only: this tests binding, not whether the artwork matches a brand.
    design_system["motifs"]["identity-mark"] = [
        {"kind": "box", "id": "shape", "box": [0, 0, 100, 100], "fill": "ink"}]
    design_system["patterns"]["editorial"]["layers"].append(
        {"kind": "motif", "id": "mark", "motif": "identity-mark", "box": [80, 70, 10, 20], "bindings": {}})
    (tmp_path / "source.json").write_text(json.dumps(design_system))
    requirement = {"evidence": ["main-page"], "reason": "Identity mark must survive reuse", "decision": "pending", "uses": []}
    record = {"source_system": "source.json", "reviews": {"editorial": {
        "source_pattern": "editorial", "layers": {"title": {}}}}, "visual_requirements": {"identity-mark": requirement}}
    path = tmp_path / "review.json"
    pages = [{"id": "page", "pattern": "editorial", "slots": {"title": "Same copy"}}]
    def check():
        path.write_text(json.dumps(record))
        return verify_inherited_layout(path, design_system, pages)
    with pytest.raises(ValueError, match="unresolved pending"): check()
    requirement["decision"] = "extend"
    with pytest.raises(ValueError, match="recognized but no page use"): check()
    requirement["uses"] = [{"pattern": "editorial", "layer": "title"}]
    with pytest.raises(ValueError, match="not a generic text/box"): check()
    requirement["uses"] = [{"pattern": "editorial", "layer": "mark"}]
    result = check()
    assert result["editorial"]["required_visuals"][0]["layer"] == "mark"
    design_system["patterns"]["unused"] = deepcopy(design_system["patterns"]["editorial"])
    requirement["uses"][0]["pattern"] = "unused"
    with pytest.raises(ValueError, match="no use in the actual deck"): check()


def test_inherited_image_backing_checks_crop_and_fixed_asset(design_system):
    original = design_system
    original["fixed_assets"] = {"paper": {"sha256": "a" * 64}, "replacement": {"sha256": "b" * 64}}
    original["patterns"]["editorial"]["layers"].insert(0, {
        "kind": "image", "id": "paper", "box": [10, 10, 80, 10],
        "asset": "paper", "fit": "cover", "position": [50, 50],
    })
    production = deepcopy(original)
    review = {"source_pattern": "editorial", "production_pattern": "editorial", "layers": {"paper": {}}}
    assert not check_inherited_layout(original, production, review)
    production["patterns"]["editorial"]["layers"][0].update(
        asset="replacement", fit="contain", position=[20, 50],
    )
    assert check_inherited_layout(original, production, review) == [
        "paper → paper: fit cover → contain",
        "paper → paper: position [50, 50] → [20, 50]",
        "paper → paper: fixed artwork changed",
    ]


def test_structural_variant_review_preserves_chapter_and_blocks_failed_selection(design_system):
    design_system["tokens"]["radii"]["dot"] = 8
    design_system["tokens"]["strokes"]["edge"] = 4
    styles = {
        "colors": dict.fromkeys(("first-marker", "second-marker", "third-marker", "edge", "text"), "ink"),
        "type": {"node": "body"}, "radii": {"corner": "dot"}, "strokes": {"connector": "edge"},
    }
    for relation, curves in (("linear-flow", [0, 2]), ("three-step-cycle", [1, 3])):
        for variant, expected in zip(variant_options(relation), curves, strict=True):
            layers = standard_motif(relation, design_system, styles, variant=variant)
            assert [layer["slot"] for layer in layers if layer["kind"] == "text"] == ["first", "second", "third"]
            assert sum(layer["kind"] == "curve" for layer in layers) == expected
    with pytest.raises(ValueError, match="Unsupported drawing variant"):
        standard_motif("linear-flow", design_system, styles, variant="ring-cycle")

    chapter = {"id": "intro", "relation": "linear-flow", "intent": "Explain the sequence",
               "fields": {"first": "Check", "second": "Record", "third": "Release"}, "items": []}
    manuscript = {"version": 1, "chapters": [chapter]}
    review = {"intro": {
        "selected": "milestone-path", "evidence": ["main-page"], "reason": "The reference uses a continuous path.",
        "candidates": {variant: {"render": variant + ".png", "observation": "Labels remain legible",
                                 "checks": {"relation": True, "readability": True, "editable": True}}
                       for variant in variant_options("linear-flow")},
    }}
    assert apply_review(manuscript, design_system, review)["chapters"] == [{**chapter, "variant": "milestone-path"}]
    assert "variant" not in manuscript["chapters"][0]
    review["intro"]["candidates"]["milestone-path"]["checks"]["editable"] = False
    with pytest.raises(ValueError, match="Selected variant has a failed check"):
        apply_review(manuscript, design_system, review)


def test_standard_structures_keep_slots_and_directed_connections_when_styled(design_system):
    design_system["tokens"]["radii"]["card"] = 6
    design_system["tokens"]["strokes"]["solid"] = 2
    styles = {
        "colors": {"strong": "ink", "inverse": "paper", "panel": "paper",
                   "text": "ink", "edge": "ink"},
        "type": {"node": "body"},
        "radii": {"corner": "card"},
        "strokes": {"outline": "solid", "connector": "solid"},
    }
    chain = ["first-to-second", "second-to-third"]
    cases = [
        ("linear-flow", ["first", "second", "third"], chain, 2),
        ("hierarchy-tree", ["parent", "left", "middle", "right"], [], 5),
        ("three-step-cycle", ["first", "second", "third"], chain + ["third-to-first"], 3),
    ]
    for name, slots, arrows, connector_count in cases:
        layers = standard_motif(name, design_system, styles)
        assert [layer["slot"] for layer in layers if layer["kind"] == "text"] == slots
        assert [layer["id"] for layer in layers if layer.get("arrow")] == arrows
        assert sum(layer["kind"] == "line" for layer in layers) == connector_count
        assert [layer["fill"] for layer in layers if layer["kind"] == "box"] == (
            ["ink"] + ["paper"] * (len(slots) - 1)
        )
    with pytest.raises(ValueError, match="Style roles do not match"):
        standard_motif("linear-flow", design_system, {**styles, "strokes": {}})
    with pytest.raises(ValueError, match="Unknown radius token"):
        standard_motif("linear-flow", design_system, {**styles, "radii": {"corner": "missing"}})


def test_consulting_structures_preserve_columns_and_axes(design_system):
    design_system["tokens"]["strokes"]["guide"] = 2
    typography = {"heading": "body", "body": "body"}
    base = {"type": typography, "strokes": {"rule": "guide"}}
    paired = standard_motif("paired-state-comparison", design_system, {
        **base, "colors": {"text": "ink", "edge": "ink", "left-field": "paper", "right-field": "paper",
                           "left-ink": "ink", "right-ink": "ink"},
    })
    slots = {layer["slot"]: layer for layer in paired if "slot" in layer}
    assert len(slots) == 11
    for row in range(1, 4):
        left, right = slots[f"left-{row}"]["box"], slots[f"right-{row}"]["box"]
        assert left[0] + left[2] < right[0] and left[1] == right[1]

    corners = ("top-left", "top-right", "bottom-left", "bottom-right")
    matrix = standard_motif("qualitative-matrix", design_system, {
        **base, "type": {**typography, "label": "body"},
        "colors": {"text": "ink", "edge": "ink", **dict.fromkeys((f"{corner}-field" for corner in corners), "paper"),
                   **dict.fromkeys((f"{corner}-ink" for corner in corners), "ink")},
    })
    slots = {layer["slot"]: layer for layer in matrix if "slot" in layer}
    assert len(slots) == 14
    assert slots["x-low"]["box"][0] < slots["x-high"]["box"][0]
    assert slots["y-high"]["box"][1] < slots["y-low"]["box"][1]
    assert all(not layer.get("arrow") for layer in (*paired, *matrix))


def test_ownership_and_swimlane_keep_membership_and_handoff_direction(design_system):
    design_system["tokens"]["radii"]["corner"] = 0.4
    design_system["tokens"]["strokes"]["rule"] = 2
    styles = {
        "colors": {"panel": "paper", "surface": "paper", "ink": "ink", "line": "ink"},
        "type": {"label": "body", "body": "body"},
        "radii": {"corner": "corner"},
        "strokes": {"rule": "rule"},
    }
    nested = standard_motif("nested-ownership", design_system,
                            {**styles, "colors": {**styles["colors"], "accent": "ink"}})
    boxes = {layer["id"]: layer["box"] for layer in nested if "box" in layer}
    for group in range(1, 4):
        x, y, width, height = boxes[f"group-bg-{group}"]
        for j in (1, 2):
            mx, my, mw, mh = boxes[f"role-{group}-{j}"]
            assert x <= mx and mx + mw <= x + width
            assert y <= my and my + mh <= y + height

    def lane(handoffs):
        return handoff_swimlane(design_system, styles, handoffs, ink="ink",
                                stroke="rule", label_type="body")

    for start, end in ((9, 3), (3, 9)):
        layers = {layer["id"]: layer for layer in lane([(f"action-{start}", f"action-{end}", "receipt")])}
        for action, edge, index in ((start, "receipt-edge-0", 0), (end, "receipt-edge-2", 1)):
            x, y, width, height = layers[f"action-bg-{action}"]["box"]
            assert layers[edge]["points"][index] == [x + width, y + height / 2]
        assert [layer["id"] for layer in layers.values() if layer.get("arrow")] == ["receipt-edge-2"]
        assert layers["receipt"]["slot"] == "receipt"
    with pytest.raises(ValueError, match="one same-stage handoff"):
        lane([("action-0", "action-1", "receipt")])
    with pytest.raises(ValueError, match="one same-stage handoff"):
        lane([("action-0", "action-3", "first"), ("action-3", "action-6", "second")])


def test_sequence_blocks_wrong_focus_or_strength(design_system):
    step = {"patterns": ["editorial"], "focus": "title", "weight": "high", "density": "low"}
    design_system["sequences"] = {"review": [step, step]}
    contracts = check_system(design_system)
    page = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "title",
            "weight": "high", "density": "low", "slots": {"title": "Sample"}}
    plan = {"version": 1, "sequence": "review", "pages": [page, {**page, "id": "second", "weight": "medium"}]}
    with pytest.raises(ValueError, match="Sequence drift on second"):
        check_plan(plan, design_system, contracts)
    del plan["sequence"]
    with pytest.raises(ValueError, match="requires an approved sequence"):
        check_plan(plan, design_system, contracts)


def test_replay_keeps_content_as_text(design_system):
    draw, asset, _ = make_renderer(design_system, None, set())
    page = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "title",
            "weight": "high", "density": "low", "slots": {"title": '<img src="external">'}}
    pages = check_plan({"version": 1, "pages": [page]}, design_system, check_system(design_system))
    html = render(design_system, pages, draw, asset)
    assert '&lt;img src=&quot;external&quot;&gt;' in html
    assert '<img src="external">' not in html


def test_replay_can_fit_a_source_paper_to_the_full_box(design_system, tmp_path):
    Image.new("RGBA", (8, 16), "white").save(tmp_path / "paper.png")
    design_system["patterns"]["editorial"]["layers"].append({
        "kind": "image", "id": "paper-stock", "slot": "paper-stock",
        "box": [12, 24, 72, 38], "fit": "fill", "position": [50, 50],
    })
    page = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "title",
            "weight": "high", "density": "low", "slots": {"title": "Sample", "paper-stock": "paper.png"}}
    plan = {"version": 1, "pages": [page]}
    pages = check_plan(plan, design_system, check_system(design_system))
    draw, asset, hashes = make_renderer(design_system, tmp_path, set())
    html = render(design_system, pages, draw, asset)
    assert "width:72%;height:38%;object-fit:fill" in html
    assert hashes["paper.png"] == sha256((tmp_path / "paper.png").read_bytes()).hexdigest()


def test_required_fixed_asset_rejects_a_missing_or_replaced_layer(design_system):
    design_system["source"]["kind"] = "pptx"
    design_system["evidence"]["main-page"]["objects"] = [10]
    design_system["fixed_assets"] = {
        "paper-stock": {"file": "paper.png", "sha256": "1" * 64, "evidence": "main-page"},
        "paperclip": {"file": "clip.png", "sha256": "2" * 64, "evidence": "main-page"},
    }
    pattern = design_system["patterns"]["editorial"]
    layer = {"kind": "image", "id": "note", "asset": "paper-stock", "box": [12, 30, 72, 38],
             "fit": "fill", "position": [50, 50]}
    pattern["layers"].append(layer)
    pattern["required_fixed_assets"] = {"note": {"asset": "paper-stock", "purpose": "Carries the first section"}}
    check_system(design_system)

    pattern["layers"].pop()
    with pytest.raises(ValueError, match=r"editorial/note \(paper-stock\).*Carries the first section"):
        check_system(design_system)
    pattern["layers"].append({**layer, "asset": "paperclip"})
    with pytest.raises(ValueError, match="Required fixed asset missing or replaced"):
        check_system(design_system)
    pattern["layers"][-1] = {"kind": "box", "id": "note", "box": layer["box"], "fill": "paper"}
    with pytest.raises(ValueError, match="Required fixed asset missing or replaced"):
        check_system(design_system)
    del pattern["required_fixed_assets"]
    assert check_system(design_system)["editorial"][1] == {"title": "text"}


def test_replay_binds_one_motif_in_two_layouts(design_system):
    overview = design_system["patterns"]["editorial"]
    design_system["motifs"]["summary"] = overview["layers"]
    instance = {"kind": "motif", "id": "summary", "motif": "summary",
                "box": [5, 20, 90, 60], "bindings": {"title": "headline"}}
    overview["layers"] = [instance]
    design_system["patterns"]["sidebar"] = {
        **overview,
        "layers": [{**instance, "box": [35, 15, 60, 70], "bindings": {"title": "aside"}}],
    }
    first = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "summary",
             "weight": "high", "density": "low", "slots": {"headline": "Overview <sample>"}}
    second = {**first, "id": "second", "pattern": "sidebar", "slots": {"aside": "Sidebar sample"}}
    plan = {"version": 1, "pages": [first, second]}
    contracts = check_system(design_system)
    assert contracts["editorial"] == ({"summary"}, {"headline": "text"})
    assert contracts["sidebar"] == ({"summary"}, {"aside": "text"})
    draw, asset, _ = make_renderer(design_system, None, set())
    html = render(design_system, check_plan(plan, design_system, contracts), draw, asset)
    assert html.count('data-motif="summary"') == 2
    assert "left:5%;top:20%;width:90%;height:60%" in html
    assert "left:35%;top:15%;width:60%;height:70%" in html
    assert "<span>Overview &lt;sample&gt;</span>" in html
    assert "<span>Sidebar sample</span>" in html
    second["slots"] = {"headline": "Wrong layout slot"}
    with pytest.raises(ValueError, match="Slot mismatch on second"):
        check_plan(plan, design_system, contracts)


def test_replay_rejects_missing_unknown_or_colliding_motif_bindings(design_system):
    layers = design_system["patterns"]["editorial"]["layers"]
    design_system["motifs"]["summary"] = [{**layers[0], "slot": "inner-title"}]
    motif = {"kind": "motif", "id": "summary", "motif": "summary", "box": [5, 20, 90, 60]}
    layers.append(motif)
    with pytest.raises(ValueError, match="Motif slot bindings do not match"):
        check_system(design_system)
    motif["bindings"] = {"unknown": "caption"}
    with pytest.raises(ValueError, match="Motif slot bindings do not match"):
        check_system(design_system)
    motif["bindings"] = {"inner-title": "title"}
    with pytest.raises(ValueError, match="Repeated page slot"):
        check_system(design_system)


def test_replay_underlines_only_the_exact_phrase(design_system):
    design_system["patterns"]["editorial"]["layers"][0]["underline_slot"] = "emphasis"
    contracts = check_system(design_system)
    page = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "title",
            "weight": "high", "density": "low", "slots": {"title": "Read <key> terms", "emphasis": "<key>"}}
    plan = {"version": 1, "pages": [page]}
    pages = check_plan(plan, design_system, contracts)
    draw, asset, _ = make_renderer(design_system, None, set())
    html = render(design_system, pages, draw, asset)
    assert '<span>Read <u ' in html
    assert '>&lt;key&gt;</u> terms</span>' in html
    page["slots"]["emphasis"] = ""
    pages = check_plan(plan, design_system, contracts)
    assert '<u ' not in render(design_system, pages, draw, asset)
    page["slots"]["title"] = ""
    assert 'data-layer="title"' not in render(design_system, check_plan(plan, design_system, contracts), draw, asset)
    page["slots"]["title"] = "   "
    with pytest.raises(ValueError, match="Invalid slot title"):
        check_plan(plan, design_system, contracts)
    for title, emphasis in [("Read terms", "<key>"), ("terms and terms", "terms"), ("aaa", "aa")]:
        page["slots"] = {"title": title, "emphasis": emphasis}
        with pytest.raises(ValueError, match="Underline must match one exact phrase"):
            check_plan(plan, design_system, contracts)


def test_source_background_is_fixed_beneath_content(design_system, tmp_path):
    image = tmp_path / "background.png"
    Image.new("RGB", (16, 9), "white").save(image)
    fingerprint = sha256(image.read_bytes()).hexdigest()
    backdrop = {"file": image.name, "sha256": fingerprint, "evidence": "main-page"}
    design_system["families"]["main"]["backdrop"] = backdrop
    page = {"id": "first", "role": "comparison", "pattern": "editorial", "focus": "title",
            "weight": "high", "density": "low", "slots": {"title": "Sample"}}
    pages = check_plan({"version": 1, "pages": [page]}, design_system, check_system(design_system))
    draw, asset, hashes = make_renderer(design_system, tmp_path, {fingerprint})
    html = render(design_system, pages, draw, asset)
    assert html.index('<img class="backdrop"') < html.index('data-layer="title"')
    assert hashes == {image.name: fingerprint}
    with pytest.raises(ValueError, match="Original source media"):
        asset(image.name)
    backdrop["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Approved background SHA-256"):
        render(design_system, pages, draw, asset)
    backdrop["evidence"] = "guest-page"
    with pytest.raises(ValueError, match="Background must cite its own approved family"):
        check_system(design_system)


def test_review_records_source_regions_and_rendered_capacity(design_system, tmp_path):
    from check_inherited_layout import verify_inherited_layout
    source = tmp_path / 'source.json'; source.write_text(json.dumps(design_system))
    pattern = next(iter(design_system['patterns']))
    title = next(l['id'] for l in design_system['patterns'][pattern]['layers'] if l['kind'] == 'text')
    record = {'source_system': 'source.json', 'reviews': {pattern: {
        'source_pattern': pattern, 'background': True, 'layers': {title: {}}, 'text_capacity': {title: 2},
        'protected_regions': [{'id': 'logo', 'box': [82, 2, 15, 16],
                               'reason': 'Keep foreground clear of the source logo', 'evidence': 'source page 2 upper-right'}]}}}
    path = tmp_path / 'review.json'
    def verify():
        path.write_text(json.dumps(record))
        return verify_inherited_layout(path, design_system, [{'id': 'cover', 'pattern': pattern, 'slots': {}}])
    assert verify()[pattern]['protected_regions'][0]['id'] == 'logo'
    record['reviews'][pattern]['protected_regions'][0]['box'] = [99, 0, 2, 2]
    with pytest.raises(ValueError, match='invalid protected region box'): verify()
    record['reviews'][pattern]['protected_regions'] = []
    record['reviews'][pattern]['text_capacity'][title] = True
    with pytest.raises(ValueError, match='text_capacity needs known text layers'): verify()


def test_inherited_motif_guards_the_fixed_image_hash(design_system):
    design_system["patterns"]["editorial"]["layers"].append(
        {"kind": "motif", "id": "badge", "motif": "artwork", "box": [70, 65, 20, 20]})
    design_system["motifs"]["artwork"] = [{"kind": "image", "id": "mark", "asset": "brand",
                                           "box": [0, 0, 100, 100], "fit": "contain", "position": [50, 50]}]
    design_system["fixed_assets"] = {"brand": {"file": "mark.png", "sha256": "a" * 64, "evidence": "main-page"}}
    review = {"source_pattern": "editorial", "production_pattern": "editorial", "layers": {"badge": {}}}
    production = deepcopy(design_system)
    assert not check_inherited_layout(design_system, production, review)
    production["fixed_assets"]["brand"]["sha256"] = "b" * 64
    assert any("badge/mark" in issue and "fixed artwork changed" in issue
               for issue in check_inherited_layout(design_system, production, review))
