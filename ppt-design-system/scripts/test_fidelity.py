"""Regression checks for the copy gate and the two actual renderers."""

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
import pytest

from check_manuscript_copy import data_items, normalize, report_copy
from check_inherited_layout import check_inherited_layout
from design_replay import check_system, digest, load, make_renderer, render
from make_deck import make, save_json
from native_deck import write_pptx
from test_data_layers import data_pack  # noqa: F401
from test_design_replay import design_system  # noqa: F401

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parents[1] / "examples"


@pytest.fixture
def browser():
    package = os.environ.get("REPLAY_PLAYWRIGHT_PACKAGE", "playwright")
    if not shutil.which("node") or subprocess.run(
        ["node", "-e", f"require.resolve({json.dumps(package)})"], cwd=HERE, capture_output=True,
    ).returncode:
        pytest.skip("Browser fixture requires Node and Playwright")
    return "node"


def request(tmp_path, **values):
    args = dict(pack=EXAMPLE / "minimal-pack", manuscript=EXAMPLE / "minimal-manuscript.json", assets=None,
                source=None, edits=None, html_only=False, inheritance_review=None, verify_html=True,
                original=EXAMPLE / "minimal-original.txt", copy_map=EXAMPLE / "minimal-copy-map.json")
    args.update(values)
    return SimpleNamespace(**args)


def produce(tmp_path, args, name):
    output = tmp_path / name
    output.mkdir()
    success = make(args, output)
    return success, output, load(output / "make-report.json")


def test_copy_diff_and_limited_normalization(tmp_path):
    assert normalize("ＡＢＣ\r\n  ３０％　ｶﾞ") == "ABC 30% ガ"
    assert normalize("① ² ［甲］") == "① ² [甲]"
    original, manuscript, mapping = (tmp_path / name for name in ("original.txt", "manuscript.json", "map.json"))
    original.write_text("Original text\nOmitted", encoding="utf-8")
    content = {"version": 1, "chapters": [{"id": "cover", "relation": "opening", "intent": "A fixture",
               "fields": {"title": "Changed text", "note": "New claim"}, "items": []}]}
    save_json(manuscript, content)
    save_json(mapping, {"version": 1, "original_sha256": digest(original),
                       "fragments": [{"id": "title", "start": 0, "end": 13}, {"id": "omitted", "start": 14, "end": 21}],
                       "targets": [{"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["title"]},
                                   {"path": "/chapters/0/fields/note", "origin": "added"}]})
    result = report_copy(request(tmp_path, original=original, manuscript=manuscript, copy_map=mapping), content)
    assert result["status"] == "draft"
    assert {row["kind"] for row in result["changes"]} == {"rewritten", "omitted", "added"}
    assert all(row["disclosed"] for row in result["changes"])


@pytest.mark.parametrize(('chart_type', 'unit'), [
    pytest.param('bar', '%', id='bar-percent'),
    pytest.param('line', '', id='line-empty'),
    pytest.param('line', ' ', id='line-space'),
    pytest.param('line', '\u00a0', id='line-nbsp'),
    pytest.param('line', '\u3000', id='line-ideographic-space'),
    pytest.param('line', '\u2003', id='line-em-space'),
    pytest.param('line', '%', id='line-percent'),
])
def test_copy_gate_reads_chart_labels_values_and_table_cells(data_pack, tmp_path, browser, chart_type, unit):
    system, manuscript, _, input_args = data_pack
    system['patterns']['editorial']['layers'][-2]['chart_type'] = chart_type
    save_json(input_args.pack / 'design-system.json', system)
    chapter = manuscript["chapters"][0]
    chapter["variant"] = "wide"
    data = json.loads(chapter["fields"]["chart"])
    data["series"][0]["values"][0] = 20.1234567
    data['unit'] = unit
    chapter["fields"]["chart"] = json.dumps(data)
    save_json(input_args.manuscript, manuscript)
    mapping = {"version": 1, "fragments": [], "targets": []}
    original = tmp_path / "original-data.txt"
    offset, lines = 0, []
    for field, value in chapter["fields"].items():
        leaves = list(data_items(json.loads(value))) if field in {"chart", "table"} else [(None, value)]
        for path, leaf in leaves:
            if not leaf.strip():
                continue
            identifier = str(len(lines))
            mapping["fragments"].append({"id": identifier, "start": offset, "end": offset + len(leaf)})
            target = {"path": "/chapters/0/fields/" + field, "origin": "source", "fragments": [identifier]}
            if path:
                target["data_path"] = path
            mapping["targets"].append(target)
            lines.append(leaf)
            offset += len(leaf) + 1
    original.write_text("\n".join(lines), encoding="utf-8")
    mapping["original_sha256"] = digest(original)
    file = tmp_path / "data-map.json"
    save_json(file, mapping)
    args = request(tmp_path, pack=input_args.pack, manuscript=input_args.manuscript,
                   original=original, copy_map=file, verify_html=False)
    success, folder, report = produce(tmp_path, args, "data-copy")
    assert success, load(folder / "copy-report.json")
    assert report["copy_verification"]["status"] == "passed"


def test_copy_gate_reads_both_artifacts_and_invalidates_test_approval(tmp_path, browser):
    from check_manuscript_copy import pack_model

    pack = shutil.copytree(EXAMPLE / "minimal-pack", tmp_path / "pack")
    system_path = pack / "design-system.json"
    system = load(system_path)
    footer = {"id": "footer", "kind": "text", "value": "TEMPLATE LABEL", "box": [8, 88, 84, 8],
              "ink": "ink", "type": "note", "align": "left"}
    system["patterns"]["cover"]["layers"].append(footer)
    save_json(system_path, system)
    grammar_path = pack / "style-grammar.json"
    grammar = load(grammar_path)
    grammar["recipes"]["opening"]["use_elements"]["title-and-note"].append("footer")
    save_json(grammar_path, grammar)
    mapping = tmp_path / "map.json"
    raw_map = load(EXAMPLE / "minimal-copy-map.json")
    args = request(tmp_path, pack=pack, copy_map=mapping)
    save_json(mapping, raw_map)
    success, out, report = produce(tmp_path, args, "undisclosed")
    assert success and report["delivery_status"] == "draft"
    finding = load(out / "copy-report.json")
    assert [row["kind"] for row in finding["changes"]] == ["template_text"]
    assert finding["changes"][0]["disclosed"] is False
    assert {item["text_layers"] for item in finding["artifacts"]} == {2}

    raw_map["targets"].append({"page": "cover", "layers": ["footer"], "origin": "added"})
    save_json(mapping, raw_map)
    _, out, report = produce(tmp_path, args, "disclosed")
    finding = load(out / "copy-report.json")
    assert report["delivery_status"] == "draft" and finding["changes"][0]["disclosed"]
    approval = tmp_path / "approval-TEST-FIXTURE.json"
    save_json(approval, {"version": 1, "decision": "approved", "approved_by": "Synthetic test fixture",
                        "approved_at": "2026-01-01T00:00:00Z", "evidence": "pytest fixture, not user approval",
                        "inputs": finding["inputs"], "diff_sha256": finding["diff_sha256"],
                        "approved_change_ids": [row["id"] for row in finding["changes"]]})
    args.approval = approval
    success, out, report = produce(tmp_path, args, "approved-test-fixture")
    assert success and report["delivery_status"] == "layout_checked"
    assert [shape.name for shape in Presentation(out / "deck.pptx").slides[0].shapes] == ["title", "footer"]
    assert 'data-layer="note"' not in (out / "replay.html").read_text()

    # A template mutation in either serialized file is independent of manuscript approval.
    changed_html = tmp_path / "changed.html"
    changed_html.write_text((out / "replay.html").read_text().replace("TEMPLATE LABEL", "FORGED FOOTER"))
    changed_pptx = tmp_path / "changed.pptx"
    deck = Presentation(out / "deck.pptx")
    deck.slides[0].shapes[1].text_frame.text = "FORGED FOOTER"
    deck.save(changed_pptx)
    manuscript = load(args.manuscript)
    model, _, _ = pack_model(pack, manuscript, None)
    result = report_copy(args, manuscript, model=model,
                         html=[changed_html], pptx=changed_pptx)
    assert result["status"] == "rejected"
    assert {row["file"] for row in result["rendered_changes"]} == {changed_html.name, changed_pptx.name}

    edits = load(out / "edits.json")
    edits["pages"]["cover"] = {"slots": {"title": "Edited title"}}
    args.edits = tmp_path / "edits.json"
    save_json(args.edits, edits)
    success, out, report = produce(tmp_path, args, "edited")
    assert success and report["delivery_status"] == "draft"
    assert load(out / "copy-report.json")["approval"] == "missing_or_stale"
    _, _, report = produce(tmp_path, request(tmp_path, original=None), "no-original")
    assert report["html_layout_verification"]["status"] == "passed" and report["delivery_status"] == "draft"


def test_substituted_font_reaches_browser_and_native_run(tmp_path, browser):
    installed = os.getenv("REPLAY_TEST_FAMILY", "Arial" if os.sys.platform == "darwin" else "Liberation Sans")
    pack = shutil.copytree(EXAMPLE / "minimal-pack", tmp_path / "pack")
    path = pack / "design-system.json"
    system = load(path)
    system["tokens"]["type"]["headline"]["font"] = "DefinitelyMissingTrialFont, sans-serif"
    save_json(path, system)
    args = request(tmp_path, pack=pack)
    success, _, report = produce(tmp_path, args, "undeclared")
    assert not success and report["html_layout_verification"]["status"] == "failed"

    review = tmp_path / "review.json"
    record = {"source_system": "pack/design-system.json",
              "reviews": {"cover": {"source_pattern": "cover", "layers": {"title": {}}}},
              "font_substitution": {"DefinitelyMissingTrialFont": {"to": installed, "reason": "Testing a local replacement"}}}
    save_json(review, record)
    args.inheritance_review = review
    success, out, report = produce(tmp_path, args, "substituted")
    assert success and report["delivery_status"] == "layout_checked"
    actual = report["font_substitutions"][0]
    assert {row["status"] for row in actual["html"]} == {"rendered"}
    assert actual["pptx"]["status"] == "declared" and actual["pptx"]["host_glyphs"] == "unverified"
    assert Presentation(out / "deck.pptx").slides[0].shapes[0].text_frame.paragraphs[0].runs[0].font.name == installed
    assert load(path) == system

    revised = deepcopy(system)
    revised["tokens"]["type"]["headline"].update(font=f"{installed}, sans-serif", size=0.6)
    changes = check_inherited_layout(system, revised, {**record["reviews"]["cover"], "production_pattern": "cover",
                                     "font_substitution": record["font_substitution"]})
    assert len(changes) == 1 and ": size " in changes[0]
    system["patterns"]["cover"]["layers"][0]["box"] = [8, 32, 10, 2]
    save_json(path, system)
    success, out, _ = produce(tmp_path, args, "substitution-overflow")
    audit = load(out / "replay-audit.json")
    desktop, phone = audit["checks"]
    png = out / "previews/slide-01.png"
    assert digest(png) == desktop["screenshots"]["cover"] and not phone["screenshots"]
    verification = load(out / "make-report.json")["html_layout_verification"]
    with Image.open(out / verification["previews"]["overview"]) as overview:
        overview.load()
    assert verification["previews"]["slides"] == ["previews/slide-01.png"]
    assert not success and any("text exceeds its slot" in issue for check in load(out / "replay-audit.json")["checks"]
                               for issue in check["issues"])


def test_designers_decoration_examples_in_browser_and_pptx(design_system, tmp_path, browser):
    system = design_system
    tokens = system["tokens"]
    rules = system["token_rules"]
    tokens["colors"]["cyan"] = "#20D8FF47"
    tokens["colors"]["edge"] = "#0088FF8C"
    tokens["radii"]["orb"] = 20
    tokens["strokes"].update(accent=2, thin=.4)
    # A generic family keeps this decoration fixture independent of installed fonts.
    tokens["type"]["body"].update(font="sans-serif", size=.6)
    for token in ("colors.cyan", "colors.edge", "radii.orb", "strokes.accent", "strokes.thin"):
        rules[token] = "main-rule"
    arrow = {"kind": "line", "id": "first-to-second", "points": [[16, 50], [46, 50]],
             "stroke": "edge", "weight": "accent", "arrow": True}
    ring = {"kind": "box", "id": "ring-1", "box": [0, 0, 100, 100], "fill": "cyan", "radius": "orb"}
    dot = {**ring, "id": "first-node", "box": [12, 26, 3.2, 48]}
    system["motifs"].update(arrow=[arrow], orb=[ring], dots=[dot])
    system["patterns"]["editorial"]["layers"] += [
        {"kind": "motif", "id": "rail", "motif": "arrow", "box": [5.25, 33, 87.38, 6.5]},
        {"kind": "motif", "id": "orb", "motif": "orb", "box": [58, 12, 34, 60.44]},
        {"kind": "motif", "id": "dots", "motif": "dots", "box": [5.25, 43, 87.38, 6.5]},
        {"kind": "box", "shape": "ellipse", "id": "flat-oval", "box": [10, 72, 20, 19.75], "fill": "cyan"},
    ]
    page = {"id": "p04", "pattern": "editorial", "focus": "title", "slots": {"title": "Folio"}}
    file = tmp_path / "replay.html"

    def audit(expected_code, tweak=lambda text: text):
        check_system(system)
        draw, asset, _ = make_renderer(system, None, set())
        file.write_text(tweak(render(system, [page], draw, asset)), encoding="utf-8")
        result = subprocess.run([browser, str(HERE / "audit_replay.cjs"), str(file)], capture_output=True, text=True)
        assert result.returncode == expected_code, f"Audit stdout:\n{result.stdout}\nAudit stderr:\n{result.stderr}"
        return json.loads(result.stdout)

    report = audit(2)
    issues = " ".join(issue for check in report["checks"] for issue in check["issues"])
    assert "[rounded_rect_deformed]" in issues and "[dot_stretched]" in issues, issues
    output = tmp_path / "deck.pptx"
    with pytest.raises(ValueError, match=r"\[rounded_rect_deformed\].*orb/ring-1"):
        write_pptx(system, [page], {}, None, output)
    ring["shape"] = "ellipse"
    with pytest.raises(ValueError, match=r"\[dot_stretched\].*dots/first-node"):
        write_pptx(system, [page], {}, None, output)
    dot["shape"] = "ellipse"

    report = audit(2, lambda text: text.replace(
        'data-layer="first-to-second" aria-hidden=',
        'data-layer="first-to-second" viewBox="0 0 1600 900" preserveAspectRatio="none" aria-hidden=',
    ).replace('vector-effect="non-scaling-stroke"', ""))
    assert any("[stroke_too_thin] p04/rail/first-to-second" in issue
               for check in report["checks"] for issue in check["issues"]), report
    arrow["weight"] = "thin"
    with pytest.raises(ValueError, match=r"\[stroke_too_thin\].*rail/first-to-second"):
        write_pptx(system, [page], {}, None, output)
    arrow["weight"] = "accent"
    audit(0)
    write_pptx(system, [page], {}, None, output)
    deck = Presentation(output)
    title, rail, orb, dots, flat = deck.slides[0].shapes
    assert rail.shapes[0].line.width >= 9525
    assert rail.shapes[0].begin_y == rail.shapes[0].end_y == round(Inches(7.5) * .3625)
    assert rail.shapes[0]._element.xpath(".//a:tailEnd")[0].get("type") == "triangle"
    assert all(shape.auto_shape_type == MSO_SHAPE.OVAL for shape in (orb.shapes[0], dots.shapes[0], flat))
    assert flat._element.xpath(".//a:alpha")[0].get("val") == "27843"
    assert title.text_frame.paragraphs[0].runs[0].font.size.pt == pytest.approx(5.76)


def test_scaffold_populates_only_scan_metadata(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (16, 9), "white").save(source)
    import sys
    script = HERE / "extract_review.py"
    scan, skeleton = tmp_path / "scan", tmp_path / "skeleton"
    subprocess.run([sys.executable, script, "scan", source, "--out", scan], check=True)
    subprocess.run([sys.executable, script, "scaffold", scan, "--out", skeleton], check=True)
    system = load(skeleton / "design-system.draft.json")
    assert system["source"] == {"kind": "image", "sha256": digest(source), "pages": 1}
    assert system["patterns"] == load(skeleton / "style-grammar.draft.json")["recipes"] == {}
    assert "primary_family" in load(skeleton / "scaffold-report.json")["pending"]
