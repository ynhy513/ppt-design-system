import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parents[1] / "examples"


def run(script, *args):
    return subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                          text=True, capture_output=True)


def test_markdown_scaffold_preserves_explicit_declarations_and_byte_hash(tmp_path):
    raw = ("\ufeff---\r\ncolors:\r\n  ink: &ink '#242628'\r\n  original-ink: *ink\r\n"
           "  link: '{colors.ink}'\r\nfonts:\r\n  body: 'Geist Sans, sans-serif'\r\n"
           "description: >\r\n  Use #1A2B3C for footnotes.\r\n---\r\n"
           "正文\r\n```css\r\n"
           "--forward: var(--accent);\r\n--accent: #bf63f380;\r\n"
           "--loop: var(--cycle); --cycle: var(--loop);\r\n"
           "--conflict-copy: var(--conflict);\r\n--conflict: var(--accent); --conflict: #102030;\r\n"
           "--font-caption: 'Noto Sans SC'; --font: 'Roboto';\r\n--missing: var(--unbound);\r\n```\r\n"
           "页面是#F7F8F8。 [Ignore link](https://example.test/#123456)\r\n").encode()
    source = tmp_path / "DESIGN.markdown"
    source.write_bytes(raw)
    out = tmp_path / "draft"
    result = run("extract_review.py", "scaffold", source, "--out", out)
    assert result.returncode == 0, result.stderr
    system = json.loads((out / "design-system.draft.json").read_text())
    grammar = json.loads((out / "style-grammar.draft.json").read_text())
    report = json.loads((out / "scaffold-report.json").read_text())
    fingerprint = sha256(raw).hexdigest()
    assert system["source"] == {"kind": "markdown", "sha256": fingerprint, "pages": 1}
    assert grammar == {"version": 1, "source_sha256": fingerprint, "elements": {}, "recipes": {}}
    assert report["status"] == "draft"
    assert system["tokens"]["colors"] == {
        "ink": "#242628", "original-ink": "#242628", "link": "#242628",
        "forward": "#BF63F380", "accent": "#BF63F380", "conflict": "#102030",
        "hex-1a2b3c": "#1A2B3C", "hex-f7f8f8": "#F7F8F8",
    }
    assert {"Geist Sans, sans-serif", "Noto Sans SC", "Roboto"} <= {
        entry["font"] for entry in system["tokens"]["type"].values()}
    assert all(entry.keys() == {"font"} for entry in system["tokens"]["type"].values())
    evidence = {key: item for key, item in system["evidence"].items()}
    assert next(item["lines"] for item in evidence.values() if "`original-ink`" in item["finding"]) == [3, 4]
    assert next(item["lines"] for item in evidence.values() if "`forward`" in item["finding"]) == [13, 14]
    assert next(item["lines"] for item in evidence.values() if "`hex-1a2b3c`" in item["finding"]) == [9]
    assert not system["rules"] and not system["patterns"]


@pytest.fixture
def markdown_pack(tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(EXAMPLES / "minimal-data-pack", pack)
    source = EXAMPLES / "minimal-data-source.md"
    path = pack / "design-system.json"
    system = json.loads(path.read_text())

    def check(*extra, with_source=True, source_text=None):
        nonlocal source
        if source_text is not None:
            source = tmp_path / "DESIGN.md"
            source.write_text(source_text, encoding="utf-8")
            fingerprint = sha256(source.read_bytes()).hexdigest()
            system["source"]["sha256"] = fingerprint
            for name in ("element-catalog.json", "style-grammar.json", "assets/assets-manifest.json"):
                record = pack / name
                record.write_text(json.dumps({**json.loads(record.read_text()), "source_sha256": fingerprint}))
        path.write_text(json.dumps(system))
        args = ("--source", source) if with_source else ()
        return run("package_design.py", pack, *args, *extra)

    return system, check


def test_markdown_pack_source_hash_palette_and_serif_gate(markdown_pack, tmp_path):
    system, check = markdown_pack
    tokens = system["tokens"]
    tokens["colors"]["paper"] = "#ffffffFF"
    archive = tmp_path / "pack.zip"
    result = check("--out", archive)
    assert result.returncode == 0, result.stderr
    result = run("package_design.py", archive, "--source", EXAMPLES / "minimal-data-source.md")
    assert result.returncode == 0, result.stderr
    wrong = tmp_path / "wrong.md"
    wrong.write_bytes((EXAMPLES / "minimal-data-source.md").read_bytes() + b"\n")
    result = run("package_design.py", archive, "--source", wrong)
    assert result.returncode == 2 and "Source SHA-256 does not match" in result.stderr

    tokens["colors"].update(series="#00B0F0", header="#85C0F3", divider="#ADB2B580")
    tokens["type"]["headline"]["font"] = "Hiragino Mincho ProN, Songti SC, serif"
    invalid_zip = tmp_path / "invalid.zip"
    result = check("--out", invalid_zip)
    assert result.returncode == 2 and not invalid_zip.exists()
    assert "markdown-color: colors.series=#00B0F0" in result.stderr
    assert "markdown-color: colors.header=#85C0F3" in result.stderr
    assert "markdown-color: colors.divider=#ADB2B580" in result.stderr
    assert "allowed palette: #242628, #743F9E, #ADB2B5, #EDF0F0, #FFFFFF" in result.stderr
    assert "markdown-font: type.headline=Hiragino Mincho ProN, Songti SC, serif" in result.stderr
    assert "sans-serif system at lines 6" in result.stderr
    assert check(with_source=False).returncode == 0


def test_extensions_are_bound_to_one_token_and_relevant_source_lines(markdown_pack):
    system, check = markdown_pack
    tokens = system["tokens"]
    tokens["colors"].update(series="#00B0F0", header="#85C0F3")
    tokens["type"]["headline"]["font"] = "Songti SC"
    rules = system["rules"]
    links = system["token_rules"]
    evidence = system["evidence"]
    evidence["color-source"] = {"page": 1, "region": [0, 0, 100, 100], "lines": [4], "finding": "Source hue."}
    evidence["font-source"] = {"page": 1, "region": [0, 0, 100, 100], "lines": [9], "finding": "Body type source."}
    rules["alt-series"] = {"kind": "extended", "policy": "variant", "evidence": ["color-source"],
                           "statement": "Use blue for a distinct comparison series in the training example."}
    rules["alt-font"] = {"kind": "extended", "policy": "variant", "evidence": ["font-source"],
                         "statement": "Use Songti on the headline for the approved print-style variant."}
    links.update({"colors.series": "alt-series", "colors.header": "alt-series", "type.headline": "alt-font"})
    result = check()
    assert result.returncode == 2
    assert "colors.series=#00B0F0" in result.stderr and "colors.header=#85C0F3" in result.stderr
    assert "type.headline=Songti SC" in result.stderr

    rules["alt-header"] = {**rules["alt-series"], "statement": "Use light blue to distinguish the table header."}
    links["colors.header"] = "alt-header"
    evidence["font-source"]["lines"] = [6]
    result = check()
    assert result.returncode == 0, result.stderr


def test_unknown_and_mixed_source_font_systems_keep_existing_font_choices(markdown_pack):
    from markdown_design import markdown_issues

    system, _ = markdown_pack
    system["tokens"]["colors"] = {}
    system["tokens"]["type"]["headline"]["font"] = "MS PMincho"
    assert not list(markdown_issues(system, b"Typography is unspecified."))
    assert not list(markdown_issues(system, b"---\nfonts: [Geist Sans, Georgia]\n---\n"))
    assert any("markdown-font" in issue for issue in markdown_issues(
        system, b"Use sans-serif. Avoid `serif`.\n"))
    system["tokens"]["colors"] = {"series": "#00B0F0"}
    assert any("allowed palette: (none declared)" in issue for issue in markdown_issues(
        system, b"Color is unspecified.\n"))


STATEMENT_FORMATS = [
    ("See STYLE.md.", False),
    ("./STYLE.md", False),
    ("Refer to [the style guide](./STYLE.md#adaptations).", False),
    ("详见 `STYLE.md`。", False),
    ("   ", False),
    ("…——？！", False),
    ("TBD.", False),
    ("... **TBD**.", False),
    ("……**tBd**……", False),
    ("( **tOdO**! )", False),
    ("【**待定**】。", False),
    ("placeholder", False),
    ("As needed", False),
    ("All adaptations are acceptable.", False),
    ("See STYLE.md for the rationale.", False),
    ("See ./STYLE.md#色彩 for more details.", False),
    ('See [the guide](STYLE.md "Style guide").', False),
    ("Refer to [the guide](<STYLE.md#palette> 'Palette guide') for details.", False),
    ("See [the guide](STYLE.md#palette (Palette guide)) for the explanation.", False),
    ("Use blue to distinguish the comparison series from the source purple.", True),
    ('Use blue to distinguish the comparison series. See [the guide](STYLE.md "Style guide").', True),
    ("See [the guide](STYLE.md#palette). Use blue to distinguish the comparison series.", True),
    ("见[配色](STYLE.md#palette)。用蓝色区分对照系列，其余系列沿用源紫色。", True),
    ("见STYLE.md#配色。用蓝色区分对照系列。", True),
    ('用蓝色区分对照系列。见[配色](STYLE.md#配色 "图表用色")。', True),
    ("……用蓝色区分对照系列……", True),
    *((statement, accepted)
      for reference in (
          "[series palette](STYLE.md#colors.series)",
          "[series palette](STYLE.md#palette:series)",
          "STYLE.md#colors.series",
          '[series palette](<STYLE.md#palette:series> "Palette guide")',
          "[series palette](STYLE.md#palette%3Aseries)",
          "STYLE.md#series-palette",
      )
      for statement, accepted in (
          (f"See {reference}.", False),
          (f"See {reference}. Use blue to distinguish the comparison series.", True),
          (f"见{reference}。用蓝色区分对照系列。", True),
      )),
]


@pytest.mark.parametrize(("statement", "accepted"), STATEMENT_FORMATS)
def test_extension_statement_formats(markdown_pack, tmp_path, statement, accepted):
    system, check = markdown_pack
    (tmp_path / "pack" / "STYLE.md").write_text("# Style\n\nAll adaptations are acceptable.\n")
    system["tokens"]["colors"]["series"] = "#00B0F0"
    system["token_rules"]["colors.series"] = "extended-series"
    system["rules"]["extended-series"] = {
        "kind": "extended", "policy": "variant", "evidence": ["canvas"], "statement": statement,
    }
    archive = tmp_path / "style-only.zip"
    result = check("--out", archive)
    assert result.returncode == (0 if accepted else 2), result.stdout + result.stderr
    assert archive.exists() == accepted
    if not accepted:
        assert "markdown-color: colors.series=#00B0F0" in result.stderr


@pytest.mark.parametrize("declaration", [
    "`font-family: ui-sans-serif;`", "所有標題使用無襯線。", "`font-family: sans-serif;`",
])
def test_explicit_sans_source_requires_extension_for_songti(markdown_pack, declaration):
    system, check = markdown_pack
    source = (EXAMPLES / "minimal-data-source.md").read_text()
    lines = source.splitlines()
    lines[5] = declaration
    source = "\n".join(lines) + "\n"
    system["tokens"]["type"]["headline"]["font"] = "Songti SC"
    result = check(source_text=source)
    assert result.returncode == 2 and "markdown-font: type.headline=Songti SC" in result.stderr
    system["tokens"]["type"]["headline"]["font"] = "ui-sans-serif"
    result = check()
    assert result.returncode == 0, result.stderr
    system["tokens"]["type"]["headline"]["font"] = "Songti SC"
    result = check(source_text=source + "\n`font-family: Georgia;`\n")
    assert result.returncode == 0, result.stderr
    system["token_rules"]["type.headline"] = "extended-title"
    system["rules"]["extended-title"] = {
        "kind": "extended", "policy": "variant", "evidence": ["canvas"],
        "statement": "Use Songti for headlines in the print-style variant.",
    }
    result = check(source_text=source)
    assert result.returncode == 0, result.stderr


def test_cyclic_alias_is_not_extension_evidence_but_literal_is(markdown_pack, tmp_path):
    system, check = markdown_pack
    source = (EXAMPLES / "minimal-data-source.md").read_text() + (
        "\n```css\n--self: #DADADA; --self: var(--self);\n--cyclic-alias: var(--self);\n"
        "--literal: #222222;\n--left: var(--literal); --right: var(--literal);\n"
        "--fork: var(--left); --fork: var(--right);\n```\n"
    )
    cyclic_line = source.splitlines().index("--cyclic-alias: var(--self);") + 1
    system["tokens"]["colors"]["series"] = "#00B0F0"
    system["token_rules"]["colors.series"] = "extended-series"
    system["rules"]["extended-series"] = {
        "kind": "extended", "policy": "variant", "evidence": ["color-source"],
        "statement": "Use a separate blue for the alternate data series.",
    }
    system["evidence"]["color-source"] = {
        "page": 1, "region": [0, 0, 100, 100], "lines": [cyclic_line], "finding": "Supporting color.",
    }
    result = check(source_text=source)
    assert result.returncode == 2 and "markdown-color: colors.series=#00B0F0" in result.stderr

    draft = tmp_path / "draft"
    result = run("extract_review.py", "scaffold", tmp_path / "DESIGN.md", "--out", draft)
    assert result.returncode == 0, result.stderr
    record = json.loads((draft / "design-system.draft.json").read_text())
    assert record["tokens"]["colors"]["self"] == "#DADADA"
    assert "cyclic-alias" not in record["tokens"]["colors"]
    assert record["tokens"]["colors"]["fork"] == "#222222"
    assert all(cyclic_line not in item["lines"] for item in record["evidence"].values())

    system["evidence"]["color-source"]["lines"] = [cyclic_line - 1]
    result = check()
    assert result.returncode == 0, result.stderr
