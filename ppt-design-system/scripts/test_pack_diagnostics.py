"""Exercise pack failures through the command model with a valid control for each."""

import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"


def read(path):
    return json.loads(path.read_text())


def write(path, record):
    path.write_text(json.dumps(record))


def package(pack, *args):
    return subprocess.run([sys.executable, str(HERE / "package_design.py"), str(pack), *args],
                          text=True, capture_output=True)


@pytest.mark.parametrize(("case", "messages"), [
    ("region-overflow", ("evidence/specification/region", "[99, 0, 10, 100]", "0–100")),
    ("region-negative", ("evidence/specification/region", "[-1, 0, 10, 100]", "0–100")),
    ("cross-page", ("Unresolved scoped source objects", "evidence/specification/catalog_refs/0", "p1-o1",
                    "page 2", "page 1", "same page")),
    ("relation", ("Incompatible element", "elements/title-and-note/relations", "recipes/opening/relation",
                  "['comparison']", "'opening'", "cover", "title", "note")),
    ("extension", ("Explain the extension", "elements/title-and-note/change", "missing", "cover/title")),
    ("image", ("Invalid fields", "patterns/cover/layers/1/position", "patterns/cover/layers/1/fit",
               "missing", "cover", "contain", "note")),
    ("chart-stroke", ("Unknown stroke token", "patterns/cover/layers/1/stroke", "note", "'#FFFFFF'",
                      "tokens/colors", "weight")),
    ("table-stroke", ("Unknown stroke token", "patterns/cover/layers/1/stroke", "note", "'edge'",
                      "tokens/colors", "weight")),
    ("token-rules", ("Every token needs exactly one provenance rule",
                     "missing token_rules keys=['colors.paper', 'type.note']",
                     "extra keys=['colors.spare', 'type.unused']")),
    ("empty-rules", ("Every token needs exactly one provenance rule",
                     "missing token_rules keys=['colors.ink', 'colors.paper', 'type.headline', 'type.note']",
                     "extra keys=[]")),
    ("backdrop", ("Design asset has no matching manifest entry: canvas.png", "families/alternate/backdrop",
                  "evidence/canvas", "object_id=missing")),
])
def test_pack_points_to_invalid_fields(tmp_path, case, messages):
    pack = tmp_path / "pack"
    shutil.copytree(EXAMPLES / "minimal-pack", pack)
    system_path, grammar_path, catalog_path = [pack / f"{name}.json" for name in
                                               ("design-system", "style-grammar", "element-catalog")]
    system, grammar, catalog = map(read, (system_path, grammar_path, catalog_path))
    evidence = system["evidence"]["specification"]
    element = grammar["elements"]["title-and-note"]
    layer = system["patterns"]["cover"]["layers"][1]
    if case == "extension":
        element.update(status="extended", change="Move the note beneath the headline for shorter copy.")
    if case == "image":
        for key in ("type", "ink", "align"):
            del layer[key]
        layer.update(kind="image", position=[50, 50], fit="fill")
    if case.endswith("-stroke"):
        del layer["align"]
        layer.update(kind=case.split("-")[0], fill="paper", stroke="ink", weight="edge")
        system["tokens"]["strokes"]["edge"] = 1
        system["token_rules"]["strokes.edge"] = "open-canvas"
        if case == "chart-stroke":
            layer.update(palette=["ink"], chart_type="bar")
        else:
            layer["header_fill"] = "paper"

    def invoke(*args):
        for path, record in ((system_path, system), (grammar_path, grammar), (catalog_path, catalog)):
            write(path, record)
        return package(pack, *args)

    result = invoke()
    assert result.returncode == 0, result.stderr
    if case.startswith("region"):
        evidence["region"] = [-1 if case == "region-negative" else 99, 0, 10, 100]
    elif case == "cross-page":
        catalog["objects"]["p1-o1"]["page"] = 2
    elif case == "relation":
        element["relations"] = ["comparison"]
    elif case == "extension":
        del element["change"]
    elif case == "image":
        del layer["position"]
        del layer["fit"]
    elif case.endswith("-stroke"):
        layer["stroke"] = "#FFFFFF" if case == "chart-stroke" else "edge"
    elif case == "token-rules":
        del system["token_rules"]["type.note"], system["token_rules"]["colors.paper"]
        system["token_rules"].update({"type.unused": "open-canvas", "colors.spare": "open-canvas"})
    elif case == "empty-rules":
        system["token_rules"].clear()
    elif case == "backdrop":
        system["source"]["pages"] = catalog["pages"] = 2
        system["evidence"]["canvas"] = {"page": 2, "region": [0, 0, 100, 100], "finding": "Canvas."}
        system["families"]["alternate"] = {"scope": "support", "pages": [2], "reason": "Alternate canvas.",
                                            "backdrop": {"file": "canvas.png", "sha256": "0" * 64, "evidence": "canvas"}}
    output = tmp_path / "invalid.zip"
    result = invoke("--out", output)
    assert result.returncode == 2, result.stdout
    assert not output.exists()
    assert all(message in result.stderr for message in messages), result.stderr


@pytest.fixture
def fixed_image_pack(tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(EXAMPLES / "minimal-pack", pack)
    image = pack / "assets/tape.png"
    Image.new("RGB", (4, 2), "blue").save(image)
    digest = sha256(image.read_bytes()).hexdigest()
    system = read(pack / "design-system.json")
    system["source"].update(kind="pptx", pages=4)
    system["families"]["main"]["pages"].append(4)
    system["evidence"]["source-p4-o47"] = {"page": 4, "objects": [47], "catalog_refs": ["p4-o47"],
                                          "region": [0, 0, 10, 10], "finding": "Blue tape."}
    system["fixed_assets"] = {"header-tape": {"file": image.name, "sha256": digest, "evidence": "source-p4-o47"}}
    write(pack / "design-system.json", system)
    catalog = read(pack / "element-catalog.json")
    catalog.update(pages=4, source_kind="pptx")
    media = {"sha256": digest, "mime": "image/png", "crop": [0, 0, 0, 0]}
    catalog["tokens"]["tape"] = {"kind": "asset", "value": media}
    catalog["objects"]["p4-o47"] = {"page": 4, "object": 47, "kind": "PICTURE", "tokens": ["tape"]}
    catalog["objects"]["p4-o9"] = {"page": 4, "object": 9, "kind": "TEXT_BOX", "tokens": ["title-and-note"]}
    write(pack / "element-catalog.json", catalog)
    manifest_path = pack / "assets/assets-manifest.json"
    manifest = read(manifest_path)
    manifest["objects"].append({"id": "p4-o47", "page": 4, "object": 47, "status": "exported",
                                "media": [dict(media, file=image.name)]})
    write(manifest_path, manifest)
    control = package(pack, "--out", tmp_path / "valid.zip")
    assert control.returncode == 0, control.stderr
    return pack


@pytest.mark.parametrize(("fields", "expected"), [
    ({"objects": [47, 9], "catalog_refs": ["p4-o47", "p4-o9"]},
     ("objects=[47, 9]", "catalog_refs=['p4-o47', 'p4-o9']")),
    ({"objects": []}, ("objects=[]", "catalog_refs=missing")),
    ({"catalog_refs": ["p4-o47"]}, ("objects=missing", "catalog_refs=['p4-o47']")),
    (None, ("evidence/header-band (missing)", "objects=missing", "catalog_refs=missing")),
])
def test_fixed_image_evidence_diagnostic(fixed_image_pack, tmp_path, fields, expected):
    pack = fixed_image_pack
    system = read(pack / "design-system.json")
    system["fixed_assets"]["header-tape"]["evidence"] = "header-band"
    if fields is not None:
        system["evidence"]["header-band"] = {"page": 4, "region": [0, 0, 10, 10], "finding": "Header.", **fields}
    write(pack / "design-system.json", system)
    output = tmp_path / "invalid.zip"
    result = package(pack, "--out", output)
    assert result.returncode == 2 and not output.exists()
    for fragment in ("Fixed image requires one source object:", "fixed_assets/header-tape/evidence",
                     "evidence/header-band", "source-p*-o*", "one source image object", "text", *expected):
        assert fragment in result.stderr, result.stderr


@pytest.mark.parametrize("remove_record", [True, False], ids=["missing-original", "unregistered-source-hash"])
def test_fixed_image_manifest_diagnostic(fixed_image_pack, tmp_path, remove_record):
    pack = fixed_image_pack
    if remove_record:
        path = pack / "assets/assets-manifest.json"
        record = read(path)
        record["objects"].clear()
    else:
        path = pack / "design-system.json"
        record = read(path)
        record["fixed_assets"]["header-tape"]["source_sha256"] = "0" * 64
    write(path, record)
    output = tmp_path / "invalid.zip"
    result = package(pack, "--out", output)
    assert result.returncode == 2 and not output.exists()
    prefixes = ["Fixed asset source hash is not registered:"]
    if remove_record:
        prefixes.append("Design asset has no matching manifest entry:")
    for prefix in prefixes:
        line = next(line for line in result.stderr.splitlines() if prefix in line)
        for fragment in ("tape.png", "fixed_assets/header-tape", "evidence/source-p4-o47", "object_id=p4-o47",
                         "scaffold", "original object record", "assets/assets-manifest.json"):
            assert fragment in line, line
