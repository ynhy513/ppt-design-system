"""Exercise pack failures through the command model with a valid control for each."""

import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"


def read(path):
    return json.loads(path.read_text())


def write(path, record):
    path.write_text(json.dumps(record))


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
])
def test_pack_points_to_five_error_classes(tmp_path, case, messages):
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

    def invoke():
        for path, record in ((system_path, system), (grammar_path, grammar), (catalog_path, catalog)):
            write(path, record)
        return subprocess.run([sys.executable, str(HERE / "package_design.py"), str(pack)],
                              text=True, capture_output=True)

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
    result = invoke()
    assert result.returncode == 2, result.stdout
    assert all(message in result.stderr for message in messages), result.stderr
