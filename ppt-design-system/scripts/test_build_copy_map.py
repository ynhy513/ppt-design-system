from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

from build_copy_map import build_map
from check_manuscript_copy import changes, normalize
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
import pytest

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"


def run(script, *args):
    return subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                          text=True, capture_output=True)


def read(path):
    return json.loads(path.read_text())


def test_longest_first_matching_keeps_duplicate_and_unicode_offsets():
    original = "甲😀\u00a0\r\n乙\n12 12 ＡＢＣ\u2003AB\nｶﾞ"
    raw = original.encode()
    fields = {"short": "AB", "long": "ABC", "first": "12", "second": "12",
              "nonbmp": "甲😀 乙", "kana": "ガ", "blank": "\u2003"}
    copy = {("path", f"/{key}"): value for key, value in fields.items()}
    mapping = build_map(raw, copy)
    assert mapping == build_map(raw, copy)
    assert mapping["original_sha256"] == sha256(raw).hexdigest()
    assert changes(original, mapping, copy, has_pack=True) == []
    pieces = {f["id"]: original[f["start"]:f["end"]] for f in mapping["fragments"]}
    assert {t["path"]: pieces[t["fragments"][0]] for t in mapping["targets"]} == {
        "/short": "AB", "/long": "ＡＢＣ", "/first": "12", "/second": "12",
        "/nonbmp": "甲😀\u00a0\r\n乙", "/kana": "ｶﾞ",
    }
    assert build_map(b"ABC", {("path", "/a"): "AB", ("path", "/b"): "BC"})["targets"][-1] == {
        "path": "/b", "origin": "added",
    }
    assert len(build_map(b"ABCD", {("path", "/a"): "AB", ("path", "/b"): "CD"})["fragments"]) == 2


def test_uncomposed_kana_only_omits_the_unmatched_mark(tmp_path):
    pack = EXAMPLES / "minimal-pack"
    manuscript, original, mapping, report = [tmp_path / name for name in
                                             ("manuscript.json", "original.txt", "map.json", "report.json")]
    data = read(EXAMPLES / "minimal-manuscript.json")
    data["chapters"][0]["fields"]["title"] = "ア"
    manuscript.write_text(json.dumps(data))
    original.write_bytes("ｱﾞ".encode())
    assert normalize("ｱﾞ") == "ア\u3099" and normalize("ｶﾞ") == "ガ"
    result = run("build_copy_map.py", manuscript, "--original", original, "--pack", pack, "--out", mapping)
    assert result.returncode == 0, result.stderr
    assert read(mapping)["fragments"] == [{"id": "f1", "start": 0, "end": 1}, {"id": "f2", "start": 1, "end": 2}]
    assert read(mapping)["targets"] == [{"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["f1"]}]
    result = run("check_manuscript_copy.py", manuscript, "--original", original, "--pack", pack,
                 "--copy-map", mapping, "--out", report)
    assert result.returncode == 1, result.stderr
    assert [(entry["kind"], entry["original"]) for entry in read(report)["changes"]] == [("omitted", "ﾞ")]


def test_builder_maps_fixed_copy_but_skips_image_paths(tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(EXAMPLES / "minimal-pack", pack)
    system_path, grammar_path = [pack / f"{name}.json" for name in ("design-system", "style-grammar")]
    system, grammar = map(read, (system_path, grammar_path))
    system["patterns"]["cover"]["layers"].extend([
        {"id": "template", "kind": "text", "value": "Fixed label", "box": [8, 58, 84, 7],
         "ink": "ink", "type": "note", "align": "left"},
        {"id": "picture", "kind": "image", "slot": "picture", "box": [8, 67, 28, 20],
         "position": [50, 50], "fit": "contain"},
    ])
    recipe = grammar["recipes"]["opening"]
    recipe["use_elements"]["title-and-note"].extend(["template", "picture"])
    recipe["fields"]["picture"] = "picture"
    recipe["limits"]["picture"] = 100
    system_path.write_text(json.dumps(system))
    grammar_path.write_text(json.dumps(grammar))
    manuscript = read(EXAMPLES / "minimal-manuscript.json")
    manuscript["chapters"][0]["fields"]["picture"] = "some-image.png"
    manuscript_path, original, output = [tmp_path / name for name in ("manuscript.json", "original.txt", "map.json")]
    manuscript_path.write_text(json.dumps(manuscript))
    original.write_text("Ready to review\nFixed label\n")
    result = run("build_copy_map.py", manuscript_path, "--original", original, "--pack", pack, "--out", output)
    assert result.returncode == 0, result.stderr
    assert read(output)["targets"] == [
        {"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["f1"]},
        {"page": "cover", "layers": ["template"], "origin": "source", "fragments": ["f2"]},
    ]


def assert_native_data(file):
    slides = Presentation(file).slides
    assert len(slides) == 3
    for slide, chart_type, categories, values in [
        (slides[0], XL_CHART_TYPE.BAR_CLUSTERED, ["West", "East", "North"], [24, 18, 12]),
        (slides[1], XL_CHART_TYPE.LINE_MARKERS, ["1", "2", "3"], [30, 42, 54]),
    ]:
        assert len(slide.shapes) == 2
        chart = slide.shapes[1].chart
        assert chart.chart_type == chart_type
        if chart_type == XL_CHART_TYPE.LINE_MARKERS:
            assert chart._chartSpace.xpath(".//c:lineChart")
        assert [item.label for item in chart.plots[0].categories] == categories
        assert len(chart.series) == 1 and chart.series[0].name == "Order count"
        assert list(chart.series[0].values) == values
        assert chart.chart_title.text_frame.text == "orders"
    assert len(slides[2].shapes) == 2
    table = slides[2].shapes[1].table
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Region", "Order count"], ["West", "24"], ["East", "18"], ["North", "12"],
    ]


def test_minimal_data_pack_checks_both_maps_and_native_artifacts(tmp_path):
    pack = EXAMPLES / "minimal-data-pack"
    manuscript, original, shipped, source = [EXAMPLES / f"minimal-data-{suffix}" for suffix in
                                              ("manuscript.json", "original.txt", "copy-map.json", "source.md")]
    archived = tmp_path / "pack.zip"
    built = tmp_path / "generated-map.json"
    result = run("package_design.py", pack, "--source", source, "--out", archived)
    assert result.returncode == 0, result.stderr

    for target, output in [(pack, built), (archived, tmp_path / "second-map.json")]:
        result = run("build_copy_map.py", manuscript, "--original", original, "--pack", target, "--out", output)
        assert result.returncode == 0, result.stderr
        assert output.read_bytes() == built.read_bytes()
        assert read(output) == read(shipped)
    result = run("build_copy_map.py", manuscript, "--original", original, "--pack", archived, "--out", built)
    assert result.returncode == 2 and built.read_bytes() == (tmp_path / "second-map.json").read_bytes()

    data_paths = {}
    for target in read(built)["targets"]:
        if "data_path" in target:
            data_paths.setdefault(target["path"], set()).add(target["data_path"])
    chart_paths = {"/series/0/name", "/unit", *(f"/categories/{i}" for i in range(3)),
                   *(f"/series/0/values/{i}" for i in range(3))}
    assert data_paths == {
        "/chapters/0/fields/data": chart_paths,
        "/chapters/1/fields/data": chart_paths,
        "/chapters/2/fields/data": {"/headers/0", "/headers/1", *(f"/rows/{i}/{j}" for i in range(3) for j in range(2))},
    }

    for name, target, mapping in [("shipped", pack, shipped), ("generated", archived, built)]:
        output = tmp_path / name
        result = run("make_deck.py", target, manuscript, "--original", original, "--copy-map", mapping,
                     "--verify-html", "--out", output)
        assert result.returncode == 0, result.stdout + result.stderr
        assert read(output / "make-report.json")["delivery_status"] == "layout_checked"
        assert read(output / "copy-report.json")["status"] == "passed"
        audit = read(output / "replay-audit.json")
        assert audit["passed"] and {item["width"] for item in audit["checks"]} == {1200, 390}
        assert_native_data(output / "deck.pptx")


def test_unmatched_text_and_unused_original_remain_unapproved(tmp_path):
    pack = EXAMPLES / "minimal-pack"
    manuscript = EXAMPLES / "minimal-manuscript.json"
    original, mapping, checker_report, deck = [tmp_path / name for name in
                                                 ("original.txt", "map.json", "copy-report.json", "deck")]
    original.write_text("A title the manuscript omitted.\n")
    result = run("build_copy_map.py", manuscript, "--original", original, "--pack", pack, "--out", mapping)
    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in tmp_path.iterdir()) == ["map.json", "original.txt"]
    result = run("check_manuscript_copy.py", manuscript, "--original", original, "--pack", pack,
                 "--copy-map", mapping, "--out", checker_report)
    assert result.returncode == 1, result.stderr
    report = read(checker_report)
    assert report["status"] == "draft" and report["approval"] == "missing_or_stale"
    assert {entry["kind"] for entry in report["changes"]} == {"added", "omitted"}
    assert all(entry["disclosed"] for entry in report["changes"])
    result = run("make_deck.py", pack, manuscript, "--original", original, "--copy-map", mapping,
                 "--verify-html", "--out", deck)
    assert result.returncode == 0, result.stdout + result.stderr
    assert read(deck / "make-report.json")["delivery_status"] == "draft"
    assert read(deck / "replay-audit.json")["passed"]
