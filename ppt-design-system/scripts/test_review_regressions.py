"""Exercise review regressions through the delivery entry points."""

from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pdfplumber
from pptx import Presentation
import pytest

from check_manuscript_copy import pack_model, report_copy
from data_layers import config
from design_replay import digest, load
from make_deck import save_json
from test_data_layers import data_pack  # noqa: F401
from test_design_replay import design_system  # noqa: F401
from test_fidelity import EXAMPLE, HERE, browser, produce, request  # noqa: F401


def fixture_pack(tmp_path, name="pack"):
    return shutil.copytree(EXAMPLE / "minimal-pack", tmp_path / name)


def copy_cli(args, out, *extra):
    return subprocess.run([sys.executable, HERE / "check_manuscript_copy.py", args.manuscript,
                           "--pack", args.pack, "--original", args.original, "--copy-map", args.copy_map,
                           "--out", out, *extra], capture_output=True, text=True, timeout=30)


def add_layer(pack, layer):
    system_path = pack / "design-system.json"
    system = load(system_path)
    system["patterns"]["cover"]["layers"].append(layer)
    save_json(system_path, system)
    grammar_path = pack / "style-grammar.json"
    grammar = load(grammar_path)
    grammar["recipes"]["opening"]["use_elements"]["title-and-note"].append(layer["id"])
    save_json(grammar_path, grammar)


@contextmanager
def running_editor(args):
    command = [sys.executable, HERE / "serve_deck.py", args.pack, args.manuscript, "--port", "0"]
    for name in ("original", "copy_map", "approval", "inheritance_review", "edits", "legacy_review_sha256"):
        if value := getattr(args, name, None):
            command.extend(("--" + name.replace("_", "-"), value))
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as process:
        try:
            address = re.search(r"http://127\.0\.0\.1:\d+", process.stdout.readline())
            assert address, "Editor did not publish a local address"
            host = address[0]
            with urlopen(host, timeout=15) as response:
                html = response.read().decode()
            token = json.loads(re.search(r'<script type="application/json" id="deck-export">([^<]+)</script>', html)[1])
            edits = json.loads(re.search(r'<script type="application/json" id="deck-edits">([^<]+)</script>', html)[1])

            def export(value, format="pptx"):
                post = Request(host + "/export/" + format, data=value.encode("utf-8"), headers={
                    "Content-Type": "application/json", "Origin": host, "X-Deck-Session": token,
                })
                try:
                    with urlopen(post, timeout=45) as result:
                        return result.status, result.headers, result.read()
                except HTTPError as error:
                    return error.code, error.headers, error.read()

            yield host, export, edits
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.mark.parametrize(("style", "diagnostic"), [
    (".text{text-transform:uppercase}", "text-transform"),
    (".text span{clip-path:inset(100%)}", "clipPath"),
    (".text span{color:transparent}", "rendered_mismatch"),
    (".text span{-webkit-text-fill-color:transparent}", "rendered_mismatch"),
    (".text span{transform:scaleX(-1);display:inline-block}", "transform"),
])
def test_copy_gate_rejects_transformed_clipped_and_unpainted_text(tmp_path, browser, style, diagnostic):
    args = request(tmp_path, verify_html=False)
    success, folder, _ = produce(tmp_path, args, "copied")
    assert success
    report, original, altered = tmp_path / "report.json", folder / "replay.html", tmp_path / "altered.html"
    altered.write_text(original.read_text().replace("</style>", style + "</style>", 1))
    assert copy_cli(args, report, "--html", original).returncode == 0
    assert copy_cli(args, report, "--html", altered).returncode == 2
    assert diagnostic in report.read_text()


def test_copy_gate_checks_each_slides_display_and_generated_text(tmp_path, browser):
    args = request(tmp_path, verify_html=False)
    success, deck, _ = produce(tmp_path, args, "base")
    assert success
    report = tmp_path / "check.json"
    for filename in ("replay.html", "deck.html"):
        original = (deck / filename).read_text()
        for css, expected, diagnostic in [
            ("", 0, None),
            ("main{height:10px;overflow:hidden}", 2, "overflow clipping at main"),
            ("article{height:10px!important;overflow:hidden}", 2, "overflow clipping at article"),
            ("article{counter-reset:folio 41}.text span::after{counter-increment:folio;content:counter(folio)}",
             2, "CSS generated content ::after: counter(folio)"),
            ('.text span::after{content:" ADD 42"}', 2, "CSS generated content ::after"),
            ('.text span::after{display:none;content:" ADD 42"}', 0, None),
        ]:
            altered = tmp_path / filename
            altered.write_text(original.replace("<main>", f"<style>{css}</style><main>", 1))
            result = copy_cli(args, report, "--html", altered)
            assert result.returncode == expected, (filename, css, result.stderr, load(report))
            if diagnostic:
                assert diagnostic in load(report)["error"]


def test_copy_fragments_preserve_source_boundaries_and_approval_null_is_explicit(tmp_path):
    original, manuscript, mapping, report = (tmp_path / name for name in
                                              ("original.txt", "manuscript.json", "copy-map.json", "result.json"))
    args = request(tmp_path, original=original, manuscript=manuscript, copy_map=mapping)
    content = load(EXAMPLE / "minimal-manuscript.json")
    target = {"path": "/chapters/0/fields/title", "origin": "source", "fragments": ["left", "right"]}
    for text, title, ranges, refs, status, diagnostic in [
        ("原始标题", "原始标题", [(0, 2), (2, 4)], ["left", "right"], 0, None),
        ("\n原始\t标题 ", "原始 标题", [(1, 3), (4, 6)], ["left", "right"], 0, None),
        ("原始X标题", "原始标题", [(0, 2), (3, 5)], ["left", "right"], 2, "omit original characters"),
        ("原始标题", "原始标题", [(0, 3), (2, 4)], ["left", "right"], 2, "overlap"),
        ("标题标题", "标题标题", [(0, 2), (2, 4)], ["right", "left"], 1, "rewritten"),
        ("原始标题", "原始 原始", [(0, 2), (2, 4)], ["left", "left"], 1, "omitted"),
    ]:
        original.write_text(text, encoding="utf-8")
        content["chapters"][0]["fields"]["title"] = title
        save_json(manuscript, content)
        save_json(mapping, {"version": 1, "original_sha256": digest(original),
                            "fragments": [{"id": key, "start": start, "end": end}
                                          for key, (start, end) in zip(("left", "right"), ranges)],
                            "targets": [{**target, "fragments": refs}]})
        assert copy_cli(args, report).returncode == status
        result = load(report)
        if status == 2:
            assert diagnostic in result["error"]
        elif status == 1:
            assert diagnostic in {entry["kind"] for entry in result["changes"]}
        else:
            assert result["changes"] == []
    args = request(tmp_path)
    for invalid in (None, [], "approved"):
        path = tmp_path / "invalid-approval.json"
        save_json(path, invalid)
        assert copy_cli(args, report, "--approval", path).returncode == 2
        assert load(report)["error"] == "Invalid approval record: expected an object"
    assert copy_cli(args, report).returncode == 0
    assert load(report)["approval"] == "not_required"


def motif_fixture(tmp_path):
    pack = fixture_pack(tmp_path)
    system_path = pack / "design-system.json"
    system = load(system_path)
    layers = system["patterns"]["cover"]["layers"]
    part = {**layers[1], "id": "inner-note", "slot": "inside", "box": [0, 0, 100, 42]}
    system["motifs"]["stacked-notes"] = [part, {**part, "id": "inner-footer", "slot": "foot", "box": [0, 55, 100, 42]}]
    layers[1] = {"id": "note", "kind": "motif", "motif": "stacked-notes", "box": [8, 51, 84, 22],
                 "bindings": {"inside": "note", "foot": "footnote"}}
    save_json(system_path, system)
    grammar_path = pack / "style-grammar.json"
    grammar = load(grammar_path)
    recipe = grammar["recipes"]["opening"]
    recipe["fields"]["footnote"], recipe["limits"]["footnote"] = "footnote", 40
    save_json(grammar_path, grammar)
    manuscript = tmp_path / "manuscript.json"
    content = load(EXAMPLE / "minimal-manuscript.json")
    content["chapters"][0]["fields"]["footnote"] = ""
    save_json(manuscript, content)
    review = tmp_path / "inheritance.json"
    save_json(review, {"source_system": "pack/design-system.json",
                       "reviews": {"cover": {"source_pattern": "cover", "layers": {"note": {}}}}})
    return request(tmp_path, pack=pack, manuscript=manuscript, inheritance_review=review, original=None)


def test_copy_and_inheritance_check_motif_visibility(tmp_path, browser):
    args = motif_fixture(tmp_path)
    success, empty, r = produce(tmp_path, args, "empty")
    assert success and r["html_layout_verification"]["status"] == "passed"
    assert 'data-layer="note"' not in (empty / "replay.html").read_text()
    omissions = load(empty / "inheritance-report.json")["cover"]["empty_slot_reasons"]["cover"]
    assert omissions == {"note": {"reason": "all_slots_explicitly_empty", "slots": ["note", "footnote"]}}
    assert [shape.name for shape in Presentation(empty / "deck.pptx").slides[0].shapes] == ["title"]

    content = load(args.manuscript)
    content["chapters"][0]["fields"]["footnote"] = "Native motif text"
    save_json(args.manuscript, content)
    args.original = EXAMPLE / "minimal-original.txt"
    success, filled, _ = produce(tmp_path, args, "filled")
    assert success and "empty_slots" not in load(filled / "inheritance-report.json")["cover"]
    replay = filled / "replay.html"
    working = replay.read_text()
    replay.write_text(working.replace('class="motif" data-layer="note"', 'class="motif" data-layer="missing"'))
    checked = subprocess.run([browser, HERE / "audit_replay.cjs", replay], capture_output=True, text=True)
    assert checked.returncode == 2 and "reviewed layer is missing" in checked.stdout
    replay.write_text(working)
    for level in ("shape", "parent"):
        deck = Presentation(filled / "deck.pptx")
        group = deck.slides[0].shapes[1]
        shape = group.shapes[0] if level == "shape" else group
        shape._element.xpath("./*/p:cNvPr")[0].set("hidden", "1" if level == "shape" else "true")
        changed = tmp_path / f"hidden-{level}.pptx"
        deck.save(changed)
        report = tmp_path / f"hidden-{level}.json"
        assert copy_cli(args, report, "--pptx", changed).returncode == 2
        assert load(report)["rendered_changes"][0]["address"] == ["cover", "note", "inner-footer"]

    edits = load(empty / "edits.json")
    # The original bound geometry and required artwork are enforced separately from slot omission.
    content["chapters"][0]["fields"]["footnote"] = ""
    save_json(args.manuscript, content)
    args.edits = tmp_path / "wrong-geometry.json"
    edits["pages"]["cover"] = {"boxes": {"note": [9, 51, 84, 22]}}
    save_json(args.edits, edits)
    with pytest.raises(ValueError, match="changes reviewed geometry"):
        produce(tmp_path, args, "wrong-geometry")
    args.edits = None
    system_path = args.pack / "design-system.json"
    system = load(system_path)
    system["motifs"]["stacked-notes"].append({"id": "fixed", "kind": "box", "fill": "ink", "box": [1, 1, 2, 2]})
    save_json(system_path, system)
    success, mixed, _ = produce(tmp_path, args, "mixed-fixed")
    assert success and "empty_slots" not in load(mixed / "inheritance-report.json")["cover"]
    assert [shape.name for shape in Presentation(mixed / "deck.pptx").slides[0].shapes[1].shapes] == ["fixed"]


def test_online_export_retains_approval_and_binds_actual_edits(tmp_path, browser):
    pack = fixture_pack(tmp_path)
    add_layer(pack, {"id": "footer", "kind": "text", "value": "Reviewed fixture footer",
                     "box": [8, 90, 84, 5], "ink": "ink", "type": "note", "align": "left"})
    args = request(tmp_path, pack=pack, copy_map=tmp_path / "map.json")
    mapping = load(EXAMPLE / "minimal-copy-map.json")
    mapping["targets"].append({"page": "cover", "layers": ["footer"], "origin": "added"})
    save_json(args.copy_map, mapping)
    manuscript = load(args.manuscript)
    model, _, _ = pack_model(pack, manuscript, None)
    default = report_copy(args, manuscript, model=model)
    approval = {"version": 1, "decision": "approved", "approved_by": "Synthetic pytest fixture",
                "approved_at": "2026-01-01T00:00:00Z", "evidence": "Test data only. No genuine user approval.",
                "inputs": default["inputs"], "diff_sha256": default["diff_sha256"],
                "approved_change_ids": [item["id"] for item in default["changes"]]}
    args.approval = tmp_path / "approval-TEST-FIXTURE.json"
    save_json(args.approval, {key: value for key, value in approval.items() if key != "approved_change_ids"})
    assert "missing fields approved_change_ids" in report_copy(args, manuscript, model=model)["error"]
    save_json(args.approval, {**approval, "approved_at": 4})
    assert "approval.approved_at" in report_copy(args, manuscript, model=model)["error"]
    save_json(args.approval, approval)
    assert report_copy(args, manuscript, model=model)["approval"] == "matched"

    with running_editor(args) as (_, export, edits):
        status, headers, data = export(json.dumps(edits))
        assert status == 200 and headers["X-Deck-Delivery-Status"] == "copy_checked"
        assert Presentation(BytesIO(data)).slides[0].shapes[0].text == "Ready to review"
        assert export(json.dumps({**edits, "base": "arbitrary"}))[0] == 422
        assert export(json.dumps({**edits, "pages": {"wrong-page": {}}}))[0] == 422
        edits["pages"] = {"cover": {"slots": {"title": "Ready to review"}}}
        assert export(json.dumps(edits))[1]["X-Deck-Delivery-Status"] == "copy_checked"
        edits["pages"]["cover"]["slots"]["title"] = "Changed in editor"
        rendered = export(json.dumps(edits))
        assert rendered[0] == 200 and rendered[1]["X-Deck-Delivery-Status"] == "draft"
        assert Presentation(BytesIO(rendered[2])).slides[0].shapes[0].text == "Changed in editor"
        edits_file, result = tmp_path / "edits.json", tmp_path / "recheck.json"
        edits_file.write_text(json.dumps(edits, indent=2))
        assert copy_cli(args, result, "--edits", edits_file, "--approval", args.approval).returncode == 1
        changed = load(result)
        approval.update(inputs=changed["inputs"], diff_sha256=changed["diff_sha256"],
                        approved_change_ids=[item["id"] for item in changed["changes"]])
        save_json(args.approval, approval)
        updated = export(json.dumps(edits, separators=(",", ":"), sort_keys=True))
        assert updated[0] == 200 and updated[1]["X-Deck-Delivery-Status"] == "copy_checked"
        artifact = tmp_path / "download.pptx"
        artifact.write_bytes(updated[2])
        assert copy_cli(args, result, "--edits", edits_file, "--approval", args.approval, "--pptx", artifact).returncode == 0
        assert load(result)["inputs"]["edits_sha256"] == changed["inputs"]["edits_sha256"]


def test_standalone_requires_original_base_including_inheritance(tmp_path, browser):
    args = motif_fixture(tmp_path)
    args.original = EXAMPLE / "minimal-original.txt"
    success, folder, _ = produce(tmp_path, args, "reviewed")
    assert success
    report, edits = tmp_path / "verified.json", folder / "edits.json"
    assert copy_cli(args, report, "--edits", edits, "--inheritance-review", args.inheritance_review,
                    "--pptx", folder / "deck.pptx").returncode == 0
    missing = copy_cli(args, report, "--edits", edits)
    assert missing.returncode == 2 and "same --inheritance-review" in missing.stderr
    wrong = tmp_path / "wrong-review.json"
    swapped = load(args.inheritance_review)
    swapped["reviews"]["cover"]["background"] = True
    save_json(wrong, swapped)
    assert copy_cli(args, report, "--edits", edits, "--inheritance-review", wrong).returncode == 2
    forged = tmp_path / "forged-edits.json"
    save_json(forged, {**load(edits), "base": "0" * 64})
    assert copy_cli(args, report, "--edits", forged, "--inheritance-review", args.inheritance_review).returncode == 2
    plain = request(tmp_path)
    success, folder, _ = produce(tmp_path, plain, "plain")
    assert success and copy_cli(plain, report, "--edits", folder / "edits.json").returncode == 0


def test_legacy_inherited_edits_replay_raw_approval_and_reject_wrong_provenance(tmp_path, browser):
    # Files replayed with the archived 5493abc implementation. The saved raw approval is test data only.
    fixtures = shutil.copytree(HERE / "test_fixtures" / "legacy_5493abc", tmp_path / "legacy")
    shutil.copyfile(EXAMPLE / "minimal-pack" / "design-system.json", fixtures / "source-system.json")
    historical_sha = "482716361f131c1be8720c32013a39c381d2fe93a7efdb9c36e47bea0772acc8"
    args = request(tmp_path, inheritance_review=fixtures / "inheritance.json", copy_map=fixtures / "copy-map.json")
    empty, edited = fixtures / "empty-edits.json", fixtures / "edited-input.json"
    approval, report = fixtures / "approval-TEST-FIXTURE.json", tmp_path / "report.json"
    review = ("--inheritance-review", args.inheritance_review)
    provenance = (*review, "--legacy-review-sha256", historical_sha)
    for patch in (empty, edited):
        absent = copy_cli(args, report, "--edits", patch, *review)
        assert absent.returncode == 2 and "--legacy-review-sha256" in absent.stderr
    absent = copy_cli(args, report, "--edits", empty, "--legacy-review-sha256", historical_sha)
    assert absent.returncode == 2 and "requires the original --inheritance-review" in absent.stderr
    wrong = fixtures / "reformatted-review.json"
    save_json(wrong, load(args.inheritance_review))  # Same derived receipt, different review bytes.
    for wrong_review, wrong_hash in ((wrong, historical_sha), (args.inheritance_review, "f" * 64)):
        result = copy_cli(args, report, "--edits", edited, "--inheritance-review", wrong_review,
                          "--legacy-review-sha256", wrong_hash)
        assert result.returncode == 2 and "independently recorded" in result.stderr
    forged = fixtures / "forged-edits.json"
    save_json(forged, {**load(empty), "base": "0" * 64})
    result = copy_cli(args, report, "--edits", forged, *provenance)
    assert result.returncode == 2 and "Legacy edit base does not match" in result.stderr
    original_manuscript = args.manuscript
    args.manuscript = fixtures / "changed-manuscript.json"
    manuscript = load(original_manuscript)
    manuscript["chapters"][0]["fields"]["title"] = "Different base text"
    save_json(args.manuscript, manuscript)
    assert "Legacy edit base does not match" in copy_cli(args, report, "--edits", empty, *provenance).stderr
    args.manuscript = original_manuscript
    assert copy_cli(args, report, "--edits", empty, *provenance).returncode == 0
    assert load(report)["inputs"]["edits_sha256"] is None
    assert copy_cli(args, report, "--edits", edited, *provenance, "--approval", approval).returncode == 0
    assert load(report)["approval"] == "matched"
    reformatted = fixtures / "edited-reserialized.json"
    save_json(reformatted, load(edited))
    assert copy_cli(args, report, "--edits", reformatted, *provenance, "--approval", approval).returncode == 1

    success, current, _ = produce(tmp_path, args, "current")
    assert success
    current_patch = current / "edits.json"
    assert copy_cli(args, report, "--edits", current_patch, *review).returncode == 0
    assert copy_cli(args, report, "--edits", current_patch, *provenance).returncode == 2
    modern_edit = {**load(edited), "base": load(current_patch)["base"]}
    save_json(current_patch, modern_edit)
    assert copy_cli(args, report, "--edits", current_patch, *review, "--approval", approval).returncode == 1
    draft = load(report)
    modern_approval = tmp_path / "approved-effective-TEST-FIXTURE.json"
    save_json(modern_approval, {**load(approval), "inputs": draft["inputs"],
                                "diff_sha256": draft["diff_sha256"]})
    assert copy_cli(args, report, "--edits", current_patch, *review, "--approval", modern_approval).returncode == 0
    assert copy_cli(args, report, "--edits", edited, *provenance, "--approval", modern_approval).returncode == 0

    args.edits, args.approval, args.legacy_review_sha256 = edited, approval, historical_sha
    success, deck, receipt = produce(tmp_path, args, "legacy-output")
    assert success and receipt["delivery_status"] == "layout_checked"
    assert (deck / "edits.json").read_bytes() == edited.read_bytes()
    assert copy_cli(args, report, "--edits", deck / "edits.json", *provenance, "--approval", approval,
                    "--html", deck / "deck.html", "--pptx", deck / "deck.pptx").returncode == 0
    with running_editor(args) as (_, export, saved):
        for note, status in (("Approved synthetic test text", "copy_checked"), ("New draft text", "draft"),
                             ("Approved synthetic test text", "copy_checked")):
            saved["pages"]["cover"]["slots"]["note"] = note
            code, headers, artifact = export(json.dumps(saved, ensure_ascii=False))
            assert code == 200, artifact
            assert headers["X-Deck-Delivery-Status"] == status
            assert note in [shape.text for shape in Presentation(BytesIO(artifact)).slides[0].shapes
                            if shape.has_text_frame]


def test_pack_checks_required_recipe_fields_and_equivalent_table_colors(tmp_path, data_pack):
    pack = fixture_pack(tmp_path, "schema-pack")
    path = pack / "style-grammar.json"
    grammar = load(path)
    check = [sys.executable, HERE / "package_design.py", pack]
    assert subprocess.run(check, capture_output=True).returncode == 0
    for key in ("density", "layout", "weight"):
        changed = deepcopy(grammar)
        del changed["recipes"]["opening"][key]
        save_json(path, changed)
        failed = subprocess.run(check, capture_output=True, text=True)
        assert failed.returncode == 2 and f"'{key}' is a required property" in failed.stderr
    altered = deepcopy(grammar)
    altered["elements"]["title-and-note"]["tokens"] += ["unknown-z", "unknown-a"]
    save_json(path, altered)
    failed = subprocess.run(check, capture_output=True, text=True)
    assert failed.returncode == 2
    assert "Unresolved visual tokens on: title-and-note (elements/title-and-note/tokens): unknown-a, unknown-z" in failed.stderr
    altered = deepcopy(grammar)
    altered["recipes"]["opening"]["use_elements"]["title-and-note"] = ["title"]
    save_json(path, altered)
    failed = subprocess.run(check, capture_output=True, text=True)
    assert failed.returncode == 2 and "Unbound layout layers on recipe: opening: unbound layers note" in failed.stderr
    altered = deepcopy(grammar)
    limits = altered["recipes"]["opening"]["limits"]
    limits["wrong-slot"] = limits.pop("note")
    save_json(path, altered)
    failed = subprocess.run(check, capture_output=True, text=True)
    assert failed.returncode == 2 and "Invalid capacity limits: opening (recipes/opening/limits)" in failed.stderr
    assert "missing slots note; unknown slots wrong-slot" in failed.stderr
    altered["recipes"]["opening"]["limits"]["title"] = 0
    save_json(path, altered)
    failed = subprocess.run(check, capture_output=True, text=True)
    assert failed.returncode == 2 and "Invalid capacity limits at recipes/opening/limits/title" in failed.stderr
    system, _, _, _ = data_pack
    layer = system["patterns"]["editorial"]["layers"][-1]
    system["tokens"]["colors"].update(paper="#20182cFF")
    with pytest.raises(ValueError, match="same color"):
        config(layer, system)
    system["tokens"]["colors"].update(paper="#20182c80")
    assert config(layer, system)["fill"] == "#20182c80"


def test_manual_folios_and_real_source_numbers_follow_same_copy_rules(tmp_path):
    texts = ["2026 年度复盘", "平均节省 30%", "只有 1 个团队", "扩到 10 个团队"]
    folios = ["01", "02", "03", "04"]
    args = request(tmp_path, original=tmp_path / "original.txt", copy_map=tmp_path / "map.json",
                   manuscript=tmp_path / "manuscript.json")
    manuscript = {"version": 1, "chapters": [{"id": f"p{i}", "relation": "opening", "intent": "Fixture",
                    "fields": {"title": text, "folio": folio}, "items": []}
                   for i, (text, folio) in enumerate(zip(texts, folios))]}
    save_json(args.manuscript, manuscript)
    for source_folios in (False, True):
        source = " \n"
        fragments, targets = [], []
        for index, fields in enumerate(manuscript["chapters"]):
            for slot, value in fields["fields"].items():
                target = {"path": f"/chapters/{index}/fields/{slot}"}
                if slot == "folio" and not source_folios:
                    targets.append({**target, "origin": "added"})
                    continue
                fid = f"{index}-{slot}"
                fragments.append({"id": fid, "start": len(source), "end": len(source) + len(value)})
                targets.append({**target, "origin": "source", "fragments": [fid]})
                source += value + "\n"
        args.original.write_text(source, encoding="utf-8")
        save_json(args.copy_map, {"version": 1, "original_sha256": digest(args.original),
                                 "fragments": fragments, "targets": targets})
        report = report_copy(args, manuscript)
        if source_folios:
            assert report["status"] == "passed" and report["changes"] == []
        else:
            assert report["status"] == "draft"
            assert [entry["current"] for entry in report["changes"]] == folios
            assert all(entry["kind"] == "added" and entry["disclosed"] for entry in report["changes"])


def test_service_pdf_rejects_thin_stroke_and_prints_legal_alpha(tmp_path, browser):
    pack = fixture_pack(tmp_path)
    add_layer(pack, {"kind": "line", "id": "probe", "stroke": "probe-ink", "weight": "hairline",
                     "points": [[10, 75], [72, 75]]})
    system_path = pack / "design-system.json"
    system = load(system_path)
    system["tokens"]["colors"]["probe-ink"] = "#FF0000"
    system["tokens"]["strokes"]["hairline"] = .3
    system["token_rules"].update({"colors.probe-ink": "open-canvas", "strokes.hairline": "open-canvas"})
    save_json(system_path, system)
    args = request(tmp_path, pack=pack)
    with running_editor(args) as (_, export, edits):
        code, _, payload = export(json.dumps(edits), "pdf")
        assert code == 422 and "[stroke_too_thin]" in json.loads(payload)["error"]
        system["tokens"]["colors"]["probe-ink"] = "#FF000000"
        save_json(system_path, system)
        # Changing the pack changes the edit base, so start a new editor for the legal control.
    with running_editor(args) as (_, export, edits):
        code, _, payload = export(json.dumps(edits), "pdf")
        assert code == 200
        with pdfplumber.open(BytesIO(payload)) as pdf:
            assert [(page.width, page.height) for page in pdf.pages] == [(960, 540)]


def test_editor_can_move_and_restore_empty_chart_and_table(tmp_path, browser, data_pack):
    _, manuscript, _, source = data_pack
    manuscript["chapters"][0]["variant"] = "wide"
    manuscript["chapters"][0]["fields"].update(chart="", table="")
    save_json(source.manuscript, manuscript)
    args = request(tmp_path, pack=source.pack, manuscript=source.manuscript, original=None, verify_html=False)
    success, folder, _ = produce(tmp_path, args, "empty-data")
    assert success
    assert len(Presentation(folder / "deck.pptx").slides[0].shapes) == 1
    assert 'data-layer="plot"' not in (folder / "replay.html").read_text()
    assert 'data-layer="grid"' not in (folder / "replay.html").read_text()
    script = r"""
const assert = require('node:assert/strict');
const {chromium} = require(process.env.REPLAY_PLAYWRIGHT_PACKAGE || 'playwright');
(async () => {
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(process.argv[1]);
    await page.locator('#edit-mode').click();
    for (const [slot, layer, left, values] of [
      ['chart', 'plot', '6', ['%', 'Series A', 'Q1', '25']],
      ['table', 'grid', '64', ['Metric', 'Value', 'Usage', '25%']],
    ]) {
      const node = page.locator(`[data-layer="${layer}"]`);
      assert.equal(await node.isVisible(), false);
      await page.locator('#slot-select').selectOption(slot);
      await page.locator('#left').fill(left);
      await page.locator('#left').press('Tab');
      assert.equal(await node.evaluate(element => element.style.left), left + '%');
      const fields = page.locator('#data-grid input');
      for (let i = 0; i < values.length; i++) {
        await fields.nth(i).fill(values[i]);
        await fields.nth(i).press('Tab');
      }
      await page.locator('#data-grid button').click();
      assert.equal(await node.isVisible(), true);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
"""
    result = subprocess.run([browser, "-e", script, (folder / "deck.html").as_uri()], cwd=HERE,
                            capture_output=True, text=True, timeout=35)
    assert result.returncode == 0, result.stderr
