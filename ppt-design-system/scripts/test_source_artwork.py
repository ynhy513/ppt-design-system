from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile
import zlib

from PIL import Image
from pptx import Presentation
from pptx.util import Inches
import pytest

from test_design_replay import design_system


SCRIPTS = Path(__file__).resolve().parent


def cli(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True)


def load(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def image_deck(tmp_path):
    source = tmp_path / "source.pptx"
    deck = Presentation()
    for index, color in enumerate(["red", "blue", "green", "orange"]):
        path = tmp_path / f"sample-{index}.{'tiff' if index == 3 else 'png'}"
        Image.new("RGB", (40, 25), color).save(path)
    for number in range(5):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(str(tmp_path / "sample-0.png"), Inches(-.5), Inches(1), Inches(1), Inches(1))
        if number < 2:
            slide.shapes.add_picture(str(tmp_path / "sample-0.png"), Inches(1), Inches(1), Inches(1), Inches(1))
            slide.shapes.add_picture(str(tmp_path / "sample-1.png"), Inches(2), Inches(1), Inches(6), Inches(4))
            slide.shapes.add_picture(str(tmp_path / "sample-2.png"), Inches(7), Inches(2), Inches(1), Inches(1))
            slide.shapes.add_picture(str(tmp_path / "sample-3.tiff"), Inches(7), Inches(2), Inches(1), Inches(1))
        slide.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(1)).text = "Unpublished fixture text"
    deck.save(source)
    scan = tmp_path / "scan"
    result = cli("extract_review.py", "scan", source, "--out", scan)
    assert result.returncode == 0, result.stderr
    return source, scan


def test_scaffold_cli_retains_real_assets_and_text_geometry(image_deck, tmp_path):
    source, scan = image_deck
    sheets = load(scan / "asset-contact-sheets/index.json")
    inventory = (scan / "asset-inventory.md").read_text()
    assert len(sheets) == 3 and len({e["id"] for e in sheets}) == 3
    assert all(e["number"] in inventory and e["file"] in inventory for e in sheets)
    assert [p.name for p in sorted((scan / "source-pages").glob("page-*.png"))] == [
        f"page-{n:02}.png" for n in range(1, 6)]
    for directory in ("source-pages", "asset-contact-sheets"):
        for file in (scan / directory).glob("*.png"):
            with Image.open(file) as image:
                image.load()
                assert image.width > 100 and image.height > 100
    draft = tmp_path / "draft"
    again = tmp_path / "again"
    for output in (draft, again):
        result = cli("extract_review.py", "scaffold", scan, "--out", output)
        assert result.returncode == 0, result.stderr
    files = {file.relative_to(draft): file.read_bytes() for file in draft.rglob("*") if file.is_file()}
    assert files == {file.relative_to(again): file.read_bytes() for file in again.rglob("*") if file.is_file()}
    system = load(draft / "design-system.draft.json")
    report = load(draft / "scaffold-report.json")
    assert report["status"] == "draft"
    assert report["source_sha256"] == sha256(source.read_bytes()).hexdigest()
    assert report["asset_selection"]["eligible_count"] == 3
    assert sorted(row["page_count"] for row in report["asset_selection"]["selected"]) == [2, 2, 5]
    assert any(row["reason"] == "unsupported-format" for row in report["asset_selection"]["skipped"])
    assert len(system["fixed_assets"]) == 3
    assert [row["page"] for row in report["representative_pages"]] == [1, 2, 3, 4]
    for record in system["fixed_assets"].values():
        assert sha256((draft / "assets" / record["file"]).read_bytes()).hexdigest() == record["sha256"]
    cover = system["patterns"]["source-page-1"]["layers"]
    assert cover[0]["box"] == [0, 13.33, 5, 13.33]
    assert cover[0]["kind"] == "image" and cover[0]["position"] and cover[0]["fit"]
    assert cover[-1]["slot"] == "draft-slot-p1-o7"
    result = cli("design_replay.py", draft, "--out", tmp_path / "replay")
    assert result.returncode == 0, result.stderr
    receipt = load(tmp_path / "replay/receipt.json")
    assert receipt["status"] == "draft"
    assert len(receipt["html_layout_verification"]["previews"]["slides"]) == 4
    archive = tmp_path / "draft.zip"
    rejected = cli("package_design.py", draft, "--out", archive)
    assert rejected.returncode == 2 and not archive.exists()
    for marker in ("status=draft", "draft-primary", "draft-page-1", "draft-slot-", "draft-body"):
        assert marker in rejected.stderr
    assert b"Unpublished fixture text" not in files[Path("design-system.draft.json")]


def make_pack(path, scan, system):
    path.mkdir()
    catalog = load(scan / "element-catalog.json")
    system["source"] = {"kind": catalog["source_kind"], "sha256": catalog["source_sha256"],
                        "pages": catalog["pages"]}
    system["families"]["main"]["pages"] = list(range(1, catalog["pages"] + 1))
    for key, name in (("families", "guest"), ("evidence", "guest-page"), ("rules", "guest-rule")):
        del system[key][name]
    object_id = next(iter(catalog["objects"]))
    grammar = {"version": 1, "source_sha256": catalog["source_sha256"],
               "elements": {"a": {"kind": "type", "family": "main", "status": "inherited",
                                  "objects": [object_id], "tokens": catalog["objects"][object_id]["tokens"][:1],
                                  "relations": ["comparison"], "use": "Source evidence"}},
               "recipes": {"a": {"pattern": "editorial", "relation": "comparison", "focus": "title",
                                 "layout": "Title", "density": "medium", "weight": "medium",
                                 "fields": {"title": "title"}, "items": [], "limits": {"title": 50},
                                 "use_elements": {"a": ["title"]}}}}
    save(path / "style-grammar.json", grammar)
    save(path / "design-system.json", system)
    (path / "STYLE.md").write_text("# Synthetic identity\n")
    shutil.copyfile(scan / "element-catalog.json", path / "element-catalog.json")
    shutil.copytree(scan / "assets", path / "assets")
    return load(path / "assets" / "assets-manifest.json")


def test_package_cli_requires_real_layer_or_waiver(image_deck, design_system, tmp_path):
    source, scan = image_deck
    pack, output = tmp_path / "pack", tmp_path / "pack.zip"
    manifest = make_pack(pack, scan, design_system)
    result = cli("package_design.py", pack, "--out", output)
    assert result.returncode == 2 and not output.exists()
    assert "3 distinct Web" in result.stderr and "Top source assets" in result.stderr
    assert "extract_review.py scaffold" in result.stderr
    invalid_zip = tmp_path / "handmade-empty.zip"
    with ZipFile(invalid_zip, "w") as archive:
        for file in pack.rglob("*"):
            if file.is_file():
                archive.write(file, f"design-pack/{file.relative_to(pack).as_posix()}")
    assert "Source artwork reuse required" in cli("package_design.py", invalid_zip).stderr

    fixed = manifest["objects"][0]["media"][0]
    design_system["evidence"]["main-page"]["objects"] = [manifest["objects"][0]["object"]]
    design_system["fixed_assets"] = {"brand": {"file": fixed["file"], "sha256": fixed["sha256"],
                                              "evidence": "main-page"}}
    save(pack / "design-system.json", design_system)
    assert cli("package_design.py", pack).returncode == 2

    for reason in ("TODO", "…？！", "reference.pptx", "source deck.pptx"):
        design_system["source_asset_waiver"] = reason
        save(pack / "design-system.json", design_system)
        assert cli("package_design.py", pack).returncode == 2
    design_system["source_asset_waiver"] = "纯文字极简改编，故意舍弃全部品牌图片"
    save(pack / "design-system.json", design_system)
    result = cli("package_design.py", pack, "--out", output)
    assert result.returncode == 0, result.stderr
    assert design_system["source_asset_waiver"] in result.stdout
    assert cli("package_design.py", output).returncode == 0

    del design_system["source_asset_waiver"]
    layer = {"kind": "image", "id": "brand", "asset": "missing",
             "box": [70, 40, 20, 20], "fit": "contain", "position": [50, 50]}
    design_system["patterns"]["editorial"]["layers"].append(layer)
    save(pack / "design-system.json", design_system)
    assert "Unknown fixed image" in cli("package_design.py", pack).stderr
    layer["asset"] = "brand"
    grammar = load(pack / "style-grammar.json")
    grammar["recipes"]["a"]["use_elements"]["a"].append("brand")
    save(pack / "style-grammar.json", grammar)
    save(pack / "design-system.json", design_system)
    result = cli("package_design.py", pack, "--source", source)
    assert result.returncode == 0, result.stderr


def test_pack_gate_counts_compact_catalog_without_files(image_deck, design_system, tmp_path):
    _, scan = image_deck
    pack = tmp_path / "compact-pack"
    manifest = make_pack(pack, scan, design_system)
    original_manifest = pack / "assets" / "assets-manifest.json"
    for file in (pack / "assets").iterdir():
        if file != original_manifest:
            file.unlink()
    manifest.update(selection="scaffold", objects=[])
    save(original_manifest, manifest)
    result = cli("package_design.py", pack)
    assert result.returncode == 2 and "3 distinct Web" in result.stderr
    inventory = load(pack / "element-catalog.json")
    inventory["embedded_media"] = []
    save(pack / "element-catalog.json", inventory)
    result = cli("package_design.py", pack)
    assert result.returncode == 2 and "indexed by catalog object" in result.stderr


def test_preselection_caps_include_byte_boundary_and_keep_cover(tmp_path):
    deck = Presentation()
    cover = deck.slides.add_slide(deck.slide_layouts[6])
    content = deck.slides.add_slide(deck.slide_layouts[6])
    limit = 8 * 1024**2
    for index in range(24):
        picture = tmp_path / f"picture-{index}.png"
        Image.new("RGB", (32, 20), (index, 77, 90)).save(picture)
        if index < 2:
            # An unknown ancillary chunk makes a genuine PNG reach the exact byte boundary.
            png = picture.read_bytes()
            chunk = b"npAd" + bytes(limit + index - len(png) - 12)
            picture.write_bytes(png[:-12] + (len(chunk) - 4).to_bytes(4, "big") + chunk
                                + zlib.crc32(chunk).to_bytes(4, "big") + png[-12:])
            cover.shapes.add_picture(str(picture), Inches(0), Inches(0), Inches(9), Inches(6))
        else:
            content.shapes.add_picture(str(picture), Inches(1), Inches(1), Inches(2), Inches(1))
    source, scan, draft = [tmp_path / name for name in ("volume.pptx", "scan", "draft")]
    for _ in range(10):
        cover.shapes.add_picture(str(tmp_path / "picture-2.png"), Inches(1), Inches(1), Inches(2), Inches(1))
    deck.save(source)
    result = cli("extract_review.py", "scan", source, "--out", scan)
    assert result.returncode == 0, result.stderr
    result = cli("extract_review.py", "scaffold", scan, "--out", draft)
    assert result.returncode == 0, result.stderr
    selection = load(draft / "scaffold-report.json")["asset_selection"]
    layers = load(draft / "design-system.draft.json")["patterns"]["source-page-1"]["layers"]
    assert len(layers) == 8
    assert selection["eligible_count"] == 24 and len(selection["selected"]) == 20
    assert selection["selected"][0]["bytes"] == limit and selection["selected"][0]["reason"] == "cover"
    assert len([row for row in selection["skipped"] if row["reason"] == "over-selection-limit"]) == 3
    assert [(row["bytes"], row["reason"]) for row in selection["skipped"] if row["bytes"] > limit] == [
        (limit + 1, "over-byte-limit")]


def pdf_fixture(path, count, *, raw=True, extra_page=False, masked=False):
    commands = b"BT /F1 14 Tf 30 180 Td (Fixture heading) Tj ET\n"
    resources, image_objects = [], []
    for index in range(count + raw):
        image = BytesIO()
        if index < count:
            Image.new("RGB", (24, 16), (index * 40, 90, 200)).save(image, format="JPEG")
            data, filter_name = image.getvalue(), "DCTDecode"
        else:
            data, filter_name = zlib.compress(bytes([255, 0, 0]) * 24 * 16), "FlateDecode"
        mask = f"/SMask {6 + count + raw} 0 R " if index == 0 and masked else ""
        image_objects.append((f"<< /Type /XObject /Subtype /Image /Width 24 /Height 16 {mask}"
                              f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /{filter_name} "
                              f"/Length {len(data)} >>\nstream\n").encode() + data + b"\nendstream")
        resources.append(f"/I{index} {index+6} 0 R")
        commands += f"q 60 0 0 40 {20 + index * 64} 80 cm /I{index} Do Q\n".encode()
    if masked:
        mask = zlib.compress(bytes([128]) * 24 * 16)
        image_objects.append((f"<< /Type /XObject /Subtype /Image /Width 24 /Height 16 "
                              f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode "
                              f"/Length {len(mask)} >>\nstream\n").encode() + mask + b"\nendstream")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 320 200] /Resources "
         f"<< /Font << /F1 4 0 R >> /XObject << {' '.join(resources)} >> >> /Contents 5 0 R >>").encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(commands)} >>\nstream\n".encode() + commands + b"endstream",
        *image_objects,
    ]
    if extra_page:
        objects[1] = f"<< /Type /Pages /Count 2 /Kids [3 0 R {len(objects) + 1} 0 R] >>".encode()
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 320 200] /Resources << >> >>")
    pdf, offsets = b"%PDF-1.4\n", [0]
    for number, value in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode() + value + b"\nendobj\n"
    start = len(pdf)
    pdf += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010} 00000 n \n".encode() for offset in offsets[1:])
    pdf += f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    path.write_bytes(pdf)


@pytest.mark.parametrize(("count", "masked"), [(0, False), (2, False), (3, False), (3, True)])
def test_pdf_cli_uses_dct_objects_and_text_but_skips_undecoded_streams(tmp_path, design_system, count, masked):
    source, scan, draft, pack = (tmp_path / name for name in ("source.pdf", "scan", "draft", "pack"))
    pdf_fixture(source, count, masked=masked)
    result = cli("extract_review.py", "scan", source, "--out", scan)
    assert result.returncode == 0, result.stderr
    result = cli("extract_review.py", "scaffold", scan, "--out", draft)
    assert result.returncode == 0, result.stderr
    candidate = load(draft / "design-system.draft.json")
    report = load(draft / "scaffold-report.json")
    eligible = count - masked
    assert len(candidate["fixed_assets"]) == report["asset_selection"]["eligible_count"] == eligible
    layers = candidate["patterns"]["source-page-1"]["layers"]
    assert len(layers) == eligible + 1
    assert layers[-1]["slot"] == "draft-slot-p1-text-1" and layers[-1]["box"][2] > 0
    expected_skips = ["unsupported-format"]
    if masked:
        expected_skips += ["requires-source-context", "unsupported-format"]
    assert sorted(row["reason"] for row in report["asset_selection"]["skipped"]) == sorted(expected_skips)
    assert not list((draft / "assets").glob("*.bin"))
    make_pack(pack, draft, design_system)
    # The original PDF still owns the artwork count when the draft manifest ships only selected originals.
    result = cli("package_design.py", pack, "--source", source)
    if eligible < 3:
        assert result.returncode == 0, result.stderr
        return
    assert result.returncode == 2 and "3 distinct Web" in result.stderr
    token, asset = next(iter(candidate["fixed_assets"].items()))
    layer = next(layer for layer in layers if layer.get("asset") == token)
    design_system["fixed_assets"] = {token: asset}
    design_system["evidence"].update(candidate["evidence"])
    design_system["patterns"]["editorial"]["layers"].append(layer)
    grammar = load(pack / "style-grammar.json")
    grammar["recipes"]["a"]["use_elements"]["a"].append(layer["id"])
    save(pack / "style-grammar.json", grammar)
    save(pack / "design-system.json", design_system)
    result = cli("package_design.py", pack, "--source", source, "--out", tmp_path / "pdf-pack.zip")
    assert result.returncode == 0, result.stderr


def test_scaffold_rejects_external_asset_and_mismatched_hash(image_deck, tmp_path):
    _, scan = image_deck
    manifest = load(scan / "assets" / "assets-manifest.json")
    media = scan / "assets" / manifest["objects"][0]["media"][0]["file"]
    outside = tmp_path / "unrelated.png"
    outside.write_bytes(media.read_bytes())
    media.unlink()
    media.symlink_to(outside)
    draft = tmp_path / "draft"
    result = cli("extract_review.py", "scaffold", scan, "--out", draft)
    assert result.returncode == 2 and "outside scan assets" in result.stderr and not draft.exists()
    media.unlink()
    data = outside.read_bytes()
    media.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    result = cli("extract_review.py", "scaffold", scan, "--out", draft)
    assert result.returncode == 2 and "SHA-256 or size mismatch" in result.stderr and not draft.exists()


@pytest.fixture
def three_image_pdf(tmp_path):
    source, scan, draft = (tmp_path / name for name in ("source.pdf", "scan", "draft"))
    pdf_fixture(source, 3, extra_page=True)
    for command, path, output in (("scan", source, scan), ("scaffold", scan, draft)):
        result = cli("extract_review.py", command, path, "--out", output)
        assert result.returncode == 0, result.stderr
    return source, scan, draft


def test_partial_pdf_inventory_is_required_in_directory_and_zip(three_image_pdf, design_system, tmp_path):
    source, _, draft = three_image_pdf
    pack = tmp_path / "pack"
    manifest = make_pack(pack, draft, design_system)
    manifest_path = pack / "assets/assets-manifest.json"
    for asset in (pack / "assets").iterdir():
        if asset != manifest_path:
            asset.unlink()
    manifest["objects"] = []
    save(manifest_path, manifest)
    catalog_path = pack / "element-catalog.json"
    complete = load(catalog_path)
    missing_object = deepcopy(complete["embedded_media"])
    del missing_object["p1-image-1"]
    inconsistent_record = deepcopy(complete["embedded_media"])
    del inconsistent_record["p1-image-1"][0]["file"]
    wrong_suffix = deepcopy(complete["embedded_media"])
    wrong_suffix["p1-image-1"][0]["file"] = str(Path(wrong_suffix["p1-image-1"][0]["file"]).with_suffix(".bin"))
    wrong_context = deepcopy(complete["embedded_media"])
    wrong_context["p1-image-1"][0]["needs_context"] = True
    wrong_type = deepcopy(complete["embedded_media"])
    wrong_type["p1-image-1"][0]["mime"] = "application/octet-stream"
    for variant, inventory in (
        ("missing", None), ("null", None), ("bad-shape", []), ("missing-object", missing_object),
        ("missing-file", inconsistent_record), ("complete", complete["embedded_media"]),
        ("wrong-suffix", wrong_suffix), ("wrong-context", wrong_context), ("wrong-type", wrong_type),
    ):
        catalog = dict(complete, embedded_media=inventory)
        if variant == "missing":
            del catalog["embedded_media"]
        save(catalog_path, catalog)
        out = tmp_path / f"{variant}-out.zip"
        archive_path = tmp_path / f"{variant}-handmade.zip"
        with ZipFile(archive_path, "w") as archive:
            for file in pack.rglob("*"):
                if file.is_file():
                    archive.write(file, f"design-pack/{file.relative_to(pack).as_posix()}")
        for source_options in ((), ("--source", source)):
            result = cli("package_design.py", pack, "--out", out, *source_options)
            assert result.returncode == 2 and not out.exists(), (variant, result.stdout, result.stderr)
            expected = "3 distinct Web" if variant == "complete" else "extract_review.py scan"
            assert expected in result.stderr, result.stderr
            result = cli("package_design.py", archive_path, *source_options)
            assert result.returncode == 2 and expected in result.stderr, result.stderr


def test_pdf_image_in_used_motif_packages_with_the_same_source_checks(three_image_pdf, design_system, tmp_path):
    source, scan, draft = three_image_pdf
    pack = tmp_path / "pack"
    make_pack(pack, draft, design_system)
    candidate = load(draft / "design-system.draft.json")
    layer = next(layer for layer in candidate["patterns"]["source-page-1"]["layers"] if layer["kind"] == "image")
    asset = candidate["fixed_assets"][layer["asset"]]
    design_system["fixed_assets"] = {layer["asset"]: asset}
    design_system["evidence"][asset["evidence"]] = candidate["evidence"][asset["evidence"]]
    layers = design_system["patterns"]["editorial"]["layers"]
    grammar_path = pack / "style-grammar.json"
    grammar = load(grammar_path)
    use = grammar["recipes"]["a"]["use_elements"]["a"]
    system_path = pack / "design-system.json"
    layers.append(layer)
    use.append(layer["id"])
    save(system_path, design_system)
    save(grammar_path, grammar)
    result = cli("package_design.py", pack, "--source", source)
    assert result.returncode == 0, result.stderr

    design_system["motifs"]["artwork"] = [layers.pop()]
    layers.append({"kind": "motif", "id": "art", "motif": "artwork", "box": [0, 0, 100, 100]})
    use[-1] = "art"
    save(system_path, design_system)
    save(grammar_path, grammar)
    out = tmp_path / "motif.zip"
    result = cli("package_design.py", pack, "--source", source, "--out", out)
    assert result.returncode == 0, result.stderr
    assert cli("package_design.py", out, "--source", source).returncode == 0

    unused = deepcopy(design_system)
    unused["patterns"]["editorial"]["layers"].pop()
    use.pop()
    save(grammar_path, grammar)
    save(system_path, unused)
    result = cli("package_design.py", pack)
    assert result.returncode == 2 and "no pattern image uses" in result.stderr
    use.append("art")
    save(grammar_path, grammar)

    for variant, expected in (
        ("family", "different source family: art/"), ("source", "no catalog source link"),
        ("unknown", "Unknown fixed image"), ("hash", "no matching manifest entry"),
        ("slot", "Fixed asset required for image in motif"),
    ):
        bad = deepcopy(design_system)
        image = bad["motifs"]["artwork"][0]
        if variant == "family":
            bad["families"]["main"]["pages"] = [2]
            bad["families"]["source"] = {"scope": "support", "pages": [1], "reason": "Different visual family"}
            bad["evidence"]["main-page"]["page"] = 2
        elif variant == "source":
            bad["evidence"][asset["evidence"]]["catalog_refs"] = ["p1-image-4"]
        elif variant == "unknown":
            image["asset"] = "unregistered-art"
        elif variant == "hash":
            bad["fixed_assets"][layer["asset"]]["sha256"] = "0" * 64
        else:
            image.pop("asset")
            image["slot"] = "external"
        save(system_path, bad)
        result = cli("package_design.py", pack, "--source", source)
        assert result.returncode == 2 and expected in result.stderr, (variant, result.stderr)

    # A true legacy pack has the complete manifest and omits the new catalog field.
    save(system_path, design_system)
    shutil.copytree(scan / "assets", pack / "assets", dirs_exist_ok=True)
    catalog = load(scan / "element-catalog.json")
    del catalog["embedded_media"]
    for token in catalog["tokens"].values():
        if token["kind"] == "asset":
            token["value"].pop("needs_context", None)
    save(pack / "element-catalog.json", catalog)
    result = cli("package_design.py", pack, "--source", source)
    assert result.returncode == 0, result.stderr
    catalog["embedded_media"] = None
    save(pack / "element-catalog.json", catalog)
    result = cli("package_design.py", pack, "--source", source)
    assert result.returncode == 2 and "extract_review.py scan" in result.stderr

def test_source_preview_dependency_and_explicit_skip(tmp_path, monkeypatch):
    source = tmp_path / "source.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(source)
    monkeypatch.setenv("SOFFICE_BIN", str(tmp_path / "missing"))
    out = tmp_path / "scan"
    failed = cli("extract_review.py", "scan", source, "--out", out)
    assert failed.returncode == 2 and not out.exists()
    assert "brew install --cask libreoffice" in failed.stderr and "apt-get install" in failed.stderr
    result = cli("extract_review.py", "scan", source, "--out", out, "--no-source-preview")
    assert result.returncode == 0, result.stderr
    assert load(out / "component-coverage.json")["source_preview"]["status"] == "skipped"
    assert not (out / "source-pages").exists()


def test_reserved_identifiers_in_formal_named_files(tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(SCRIPTS.parents[1] / "examples/minimal-pack", pack)
    path = pack / "style-grammar.json"
    grammar = load(path)
    grammar["recipes"]["draft-opening"] = grammar["recipes"].pop("opening")
    save(path, grammar)
    archive = tmp_path / "formal.zip"
    result = cli("package_design.py", pack, "--out", archive)
    assert result.returncode == 2 and "recipes/draft-opening" in result.stderr and not archive.exists()
    grammar["recipes"]["opening"] = grammar["recipes"].pop("draft-opening")
    save(path, grammar)
    assert cli("package_design.py", pack, "--out", archive).returncode == 0 and archive.is_file()


def test_pdf_render_rejects_missing_page_or_renderer(tmp_path, monkeypatch):
    from visual_previews import source_pages
    source = tmp_path / "two-pages.pdf"
    pdf_fixture(source, 1, extra_page=True)
    with pytest.raises(ValueError, match="Rendered 2 pages, expected 3"):
        source_pages(source, tmp_path, 3)
    missing = tmp_path / "no-poppler"
    missing.mkdir()
    monkeypatch.setenv("PATH", "")
    with pytest.raises(ValueError, match="Missing pdftoppm"):
        source_pages(source, missing, 2)
