"""Compile a confirmed semantic manuscript into an editable offline deck and native PPTX."""

import argparse
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from copy import deepcopy
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from jsonschema import ValidationError
from PIL import Image

from check_inherited_layout import effective_fonts, font_usage, verify_inherited_layout
from check_manuscript_copy import add_arguments as add_copy_arguments, native_font_declarations, report_copy, valid_sha
from compile_story import compile_story
from design_replay import check_plan, check_source, check_system, load, make_renderer, render, require, source_media, used_tokens
from design_replay import digest, font_styles, omittable_layer_slots
from native_deck import write_pptx
from data_layers import parse_data, config
from check_style_selection import add_selection_arguments, production_preflight
from package_design import MANIFEST, ZIP_ROOT, check_directory, check_zip


HERE = Path(__file__).resolve().parent
EDITOR = HERE.parent / "assets"
IMAGE_MIME = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_IMAGE_BYTES = 6 * 1024**2


def snapshot(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def verify_html_delivery(stage, node="node"):
    """Keep rejected artifacts and the real browser report for diagnosis."""
    result = None
    try:
        result = subprocess.run([node, str(HERE / "audit_replay.cjs"), str(stage / "replay.html")],
                                capture_output=True, text=True, timeout=90)
        report = json.loads(result.stdout)
        require(isinstance(report, dict), "Browser audit did not return an object")
        passed = result.returncode == 0 and report.get("passed") is True
        if result.stderr.strip():
            report["stderr"] = result.stderr.strip()
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        passed, report = False, {"passed": False, "error": str(error)}
    if result is not None:
        report["process_returncode"] = result.returncode
        if result.stderr.strip():
            report["stderr"] = result.stderr.strip()
    save_json(stage / "replay-audit.json", report)
    return {"status": "passed" if passed else "failed", "report": "replay-audit.json",
            "replay_sha256": sha256((stage / "replay.html").read_bytes()).hexdigest(),
            "scope": "Static replay layout/font checks; editor interaction, visual identity and native Office remain separate."}


def font_evidence(stage, pages, substitutions, pptx):
    native = native_font_declarations(pptx, pages) if pptx else {}
    audit_file = stage / "replay-audit.json"
    checks = load(audit_file).get("checks", []) if audit_file.exists() else []
    for entry in substitutions:
        faces = native.get((entry["page"], tuple(entry["layers"])), {})
        entry["pptx"] = {"status": "not_requested", "declarations": faces,
                         "host_glyphs": "unverified"}
        if pptx:
            matches = all(entry[role] in faces.get(role, []) for role in ("latin", "east_asian"))
            entry["pptx"]["status"] = "declared" if matches else "mismatch"
        entry["html"] = [{"width": check["width"], "actual": font["actual"], **item}
                         for check in checks for font in check.get("fonts", [])
                         if font["page"] == entry["page"] and
                         [name for name in (font.get("group"), font["layer"]) if name] == entry["layers"]
                         for item in font.get("substitutions", []) if item["from"] == entry["from"]]


def editor_model(system, plan, grammar, trace, manuscript):
    recipes = {row["chapter"]: grammar["recipes"][row["recipe"]] for row in trace["compiled"]}
    chapters = {chapter["id"]: chapter for chapter in manuscript["chapters"]}
    result = {"version": 1, "base": sha256(snapshot([system, plan, recipes]).encode()).hexdigest(), "pages": {}}
    for page in plan["pages"]:
        identifier = page["id"]
        pattern = system["patterns"][page["pattern"]]
        layers = []
        boxes = {}
        for layer in pattern["layers"]:
            key = layer["id"]
            if layer["kind"] in {"box", "motif"} or "slot" in layer:
                boxes[key] = layer["box"]
            if "slot" in layer:
                entry = {"layer": key, "slot": layer["slot"], "kind": layer["kind"]}
                if layer["kind"] in {"chart", "table"}:
                    entry["dataStyle"] = config(layer, system)
                if "underline_slot" in layer:
                    entry["underline"] = layer["underline_slot"]
                layers.append(entry)
            if layer["kind"] == "motif":
                bindings = layer.get("bindings", {})
                layers.extend({"layer": part["id"], "group": key, "slot": bindings[part["slot"]], "kind": "text"}
                              for part in system["motifs"][layer["motif"]] if "slot" in part)
        for entry in layers:
            entry["limit"] = recipes[identifier]["limits"][entry["slot"]]
        chapter = chapters[identifier]
        fields = chapter["fields"]
        label = fields.get("title") or fields.get("headline") or chapter["intent"]
        title_slot = recipes[identifier]["fields"].get("title") or recipes[identifier]["fields"].get("headline")
        result["pages"][identifier] = {"title": label, "intent": chapter["intent"],
                                       "titleSlot": title_slot, "layers": layers, "boxes": boxes, "slots": page["slots"],
                                       "omittableLayers": omittable_layer_slots(system, page)}
    return result


def production_editor_model(system, plan, grammar, trace, manuscript, manifest, review_path, legacy_review_sha=None):
    model = editor_model(system, plan, grammar, trace, manuscript)
    stock_photos = {photo["file"]: photo["sha256"] for photo in manifest.get("stock_photos", [])}
    used_stock = {}
    for page in model["pages"].values():
        for layer in page["layers"]:
            if layer["kind"] == "image" and (value := page["slots"][layer["slot"]]).startswith("pack:"):
                file = value.removeprefix("pack:")
                require(file in stock_photos, f"Image is not a registered stock photo: {file}")
                used_stock[file] = stock_photos[file]
    if used_stock:
        model["base"] = sha256(snapshot([model["base"], used_stock]).encode()).hexdigest()
    legacy_base = None
    if legacy_review_sha is not None:
        require(review_path, "--legacy-review-sha256 requires the original --inheritance-review")
        require(valid_sha(legacy_review_sha), "Invalid --legacy-review-sha256: expected a SHA-256 digest")
        require(digest(review_path) == legacy_review_sha,
                "--inheritance-review does not match the independently recorded --legacy-review-sha256")
    if review_path:
        model["inheritance"] = verify_inherited_layout(review_path, system, plan["pages"])
        review = load(review_path)
        if legacy_review_sha is not None:
            require(digest(review_path) == legacy_review_sha, "Original inheritance review changed during verification")
            # Recreate the 5493abc receipt: it recorded direct empty slots only.
            receipt = deepcopy(model["inheritance"])
            for name, result in receipt.items():
                result.pop("empty_slots", None)
                result.pop("empty_slot_reasons", None)
                if name in review.get("extensions", {}):
                    continue
                for page in plan["pages"]:
                    if page["pattern"] != name:
                        continue
                    empty = [layer["id"] for layer in system["patterns"][name]["layers"]
                             if "slot" in layer and page["slots"].get(layer["slot"]) == ""]
                    if empty:
                        result.setdefault("empty_slots", {})[page["id"]] = empty
            legacy_base = sha256(snapshot([model["base"], receipt]).encode()).hexdigest()
        model["base"] = sha256(snapshot([model["base"], model["inheritance"], review]).encode()).hexdigest()
    return model, legacy_base


def model_for_edits(model, edits, legacy_base):
    base = edits.get("base") if isinstance(edits, dict) else None
    if legacy_base is not None:
        require(base == legacy_base,
                "Legacy edit base does not match the original design, manuscript, resources and inheritance review")
        return {**model, "base": legacy_base}
    require(base == model["base"], "Edit base does not match this deck; pass the same --inheritance-review used to "
            "make it, if any. Old inherited edits also need independently recorded --legacy-review-sha256.")
    return model


def empty_edits(model):
    return {"version": 1, "base": model["base"], "pages": {}}


def image_edit(value, originals):
    require(isinstance(value, str) and len(value) <= MAX_IMAGE_BYTES * 4 // 3 + 128, "Replacement image exceeds 6 MiB")
    mime, sep, encoded = value.partition(";base64,")
    require(sep and mime.startswith("data:") and mime[5:] in IMAGE_MIME, "Expected PNG, JPEG or WebP image")
    data = b64decode(encoded, validate=True)
    require(len(data) <= MAX_IMAGE_BYTES, "Replacement image exceeds 6 MiB")
    digest = sha256(data).hexdigest()
    require(digest not in originals, "Replacement image matches source artwork")
    with Image.open(BytesIO(data)) as image:
        require(image.format == IMAGE_MIME[mime[5:]] and image.width * image.height <= 16_000_000
                and not getattr(image, "is_animated", False), "Unsupported replacement image")
        image.verify()
    return f"edited-{digest}", f"{mime};base64,{b64encode(data).decode()}"


def apply_edits(plan, model, edits, originals):
    require(isinstance(edits, dict) and edits.keys() == {"version", "base", "pages"}
            and type(edits["version"]) is int and edits["version"] == 1 and edits["base"] == model["base"]
            and isinstance(edits["pages"], dict) and edits["pages"].keys() <= model["pages"].keys(),
            "Edits belong to a different deck or have an invalid format")
    adjusted, boxes, images = deepcopy(plan), {}, {}
    for page in adjusted["pages"]:
        key = page["id"]
        if key not in edits["pages"]:
            continue
        patch = edits["pages"][key]
        require(isinstance(patch, dict) and patch.keys() <= {"slots", "boxes", "images"}
                and all(isinstance(value, dict) for value in patch.values()), f"Invalid edits on {key}")
        spec = model["pages"][key]
        fields = {entry["slot"]: entry for entry in spec["layers"]}
        for slot, value in patch.get("slots", {}).items():
            entry = fields.get(slot)
            require(entry and entry["kind"] in {"text", "chart", "table"} and isinstance(value, str)
                    and (value == "" or value.strip())
                    and len(value) <= entry["limit"] and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value),
                    f"Invalid text or character limit exceeded on {key}/{slot}")
            if value and entry["kind"] in {"chart", "table"}:
                parse_data(value, entry["kind"])
            page["slots"][slot] = value
            if underline := entry.get("underline"):
                phrase = page["slots"][underline]
                if phrase and value.count(phrase) != 1:
                    page["slots"][underline] = ""
        for slot, value in patch.get("images", {}).items():
            require(slot in fields and fields[slot]["kind"] == "image", f"Unknown image slot on {key}/{slot}")
            name, url = image_edit(value, originals)
            images[name] = url
            page["slots"][slot] = name
        for layer, box in patch.get("boxes", {}).items():
            require(layer in spec["boxes"] and isinstance(box, list) and len(box) == 4
                    and all(type(value) in {int, float} and isfinite(value) and 0 <= value <= 100 for value in box)
                    and min(box[2:]) >= .5 and box[0] + box[2] <= 100.001 and box[1] + box[3] <= 100.001,
                    f"Invalid layer position on {key}/{layer}")
            boxes.setdefault(key, {})[layer] = box
    return adjusted, boxes, images


def effective_edit_record(model, adjusted, boxes):
    """Bind approval to the validated effect, independent of JSON whitespace and key order."""
    record = empty_edits(model)
    for page in adjusted["pages"]:
        identifier = page["id"]
        before = model["pages"][identifier]
        kinds = {layer["slot"]: layer["kind"] for layer in before["layers"]}
        slots = {}
        for name, after in page["slots"].items():
            previous = before["slots"][name]
            if previous == after:
                continue
            kind = kinds.get(name)
            if kind in {"chart", "table"}:
                after = parse_data(after, kind) if after else ""
                previous = parse_data(previous, kind) if previous else ""
            if after != previous:
                slots[name] = after
        moved = {name: box for name, box in boxes.get(identifier, {}).items() if box != before["boxes"][name]}
        if slots or moved:
            record["pages"][identifier] = {"slots": slots, "boxes": moved}
    return record


def editable_html(static_html, model, edits, export_token=None):
    def payload(identifier, value):
        data = snapshot(value).replace("<", "\\u003c")
        return f'<script type="application/json" id="{identifier}">{data}</script>'

    chrome = (EDITOR / "deck-editor.html").read_text(encoding="utf-8")
    style = (EDITOR / "deck-editor.css").read_text(encoding="utf-8")
    script = ((EDITOR / "layout-review.cjs").read_text(encoding="utf-8") + "\n"
              + (EDITOR / "data-editor.js").read_text(encoding="utf-8") + "\n"
              + (EDITOR / "deck-editor.js").read_text(encoding="utf-8"))
    export = payload("deck-export", export_token) if export_token else ""
    return (static_html.replace("<title>Design system replay</title>", "<title>演示与编辑</title>", 1)
            .replace("</style><main>", f"</style><style>{style}</style>{chrome}<main>", 1)
            .replace("</main></html>", "</main>" + payload("deck-model", model) + payload("deck-edits", edits)
                     + export + f"<script>{script}</script></html>", 1))


def storyboard_text(model, plan, trace):
    compiled = {row["chapter"]: row for row in trace["compiled"]}
    lines = ["# 制作分镜", ""]
    for i, page in enumerate(plan["pages"], 1):
        key = page["id"]
        spec, choice = model["pages"][key], compiled[key]
        title = page["slots"].get(spec["titleSlot"], spec["title"])
        lines.extend([f"## {i}. {title}", "", spec["intent"], "",
                      f"- 版式 `{choice['pattern']}` · 焦点 `{page['focus']}` · 密度 `{page['density']}`",
                      f"- 已绑定来源元素 {'、'.join(choice['elements'])}", ""])
    return "\n".join(lines)


def make(args, stage, *, export_token=None, initial_edits=None):
    # Check an incomplete declared style-only request before opening a pack or rendering.
    selection_report = production_preflight(args)
    if args.pack.is_dir():
        pack = args.pack
        errors = check_directory(pack, None)
    else:
        errors = check_zip(args.pack)
        require(not errors, "Design pack rejected: " + " / ".join(errors))
        with ZipFile(args.pack) as zipped:
            zipped.extractall(stage.parent)
        pack = stage.parent / ZIP_ROOT
    require(not errors, "Design pack rejected: " + " / ".join(errors))
    system, catalog, grammar = [load(pack / name) for name in
                               ("design-system.json", "element-catalog.json", "style-grammar.json")]
    if selection_report is not None:
        selection_report = production_preflight(args, source_sha256=system["source"]["sha256"])
        save_json(stage / "style-selection-report.json", selection_report)
    manuscript = load(args.manuscript)
    plan, trace = compile_story(system, catalog, grammar, manuscript)
    save_json(stage / "compile-report.json", trace)
    if plan is None:
        return False
    review_path = getattr(args, "inheritance_review", None)
    legacy_review_sha = getattr(args, "legacy_review_sha256", None)
    require(legacy_review_sha is None or args.edits, "--legacy-review-sha256 requires --edits and --inheritance-review")
    native_fonts, affected_fonts = {}, {}
    if review_path:
        system, native_fonts, affected_fonts = effective_fonts(system, review_path)
    model, legacy_base = production_editor_model(system, plan, grammar, trace, manuscript, load(pack / MANIFEST),
                                                 review_path, legacy_review_sha)
    edits = load(args.edits) if args.edits else empty_edits(model)
    edit_model = model_for_edits(model, edits, legacy_base)
    originals = set()
    if args.source:
        check_source(system, args.source)
        if system["source"]["kind"] == "pptx":
            originals = source_media(args.source)
    adjusted, boxes, replacements = apply_edits(plan, edit_model, edits, originals)
    effect = effective_edit_record(model, adjusted, boxes)
    if legacy_base is not None and initial_edits:
        initial = load(initial_edits)
        initial_plan, initial_boxes, _ = apply_edits(plan, edit_model, initial, originals)
        if effective_edit_record(model, initial_plan, initial_boxes) == effect:
            # Preserve the approved legacy wire bytes when a browser round trip leaves the effect unchanged.
            edits = initial
            args = argparse.Namespace(**{**vars(args), "edits": initial_edits})
    pages = check_plan(adjusted, system, check_system(system))
    substitutions = font_usage(system, pages, native_fonts, affected_fonts) if affected_fonts else []
    if review_path:
        inheritance = verify_inherited_layout(review_path, system, pages, boxes=boxes)
        if substitutions:
            inheritance["font_substitutions"] = substitutions
        save_json(stage / "inheritance-report.json", inheritance)

    _, fixed_asset, fixed_hashes = make_renderer(system, pack / "assets", set())
    _, stock_asset, stock_hashes = make_renderer(system, pack / "assets", originals)
    _, content_asset, content_hashes = make_renderer(system, args.assets, originals)
    def asset(name, expected_sha256=None, *, backdrop=False):
        if expected_sha256 is not None:
            return fixed_asset(name, expected_sha256, backdrop=backdrop)
        if name in replacements:
            return replacements[name]
        if name.startswith("pack:"):
            return stock_asset(name.removeprefix("pack:"))
        return content_asset(name)

    draw, _, _ = make_renderer(system, None, set(), asset_resolver=asset)
    edit_draw, _, _ = make_renderer(system, None, set(), asset_resolver=asset, editable=True)
    fonts = font_styles(pack / "assets")
    base = render(system, plan["pages"], edit_draw, asset, fonts=fonts)
    replay = render(system, pages, draw, asset, boxes, fonts=fonts)
    (stage / "deck.html").write_text(editable_html(base, edit_model, edits, export_token), encoding="utf-8")
    (stage / "replay.html").write_text(replay, encoding="utf-8")
    (stage / "storyboard.md").write_text(storyboard_text(model, adjusted, trace), encoding="utf-8")
    save_json(stage / "storyboard.json", plan)
    copy_args = args
    if args.edits:
        edit_bytes = args.edits.read_bytes()
        require(json.loads(edit_bytes) == edits, "Edit file changed during verification")
        (stage / "edits.json").write_bytes(edit_bytes)
        copy_args = argparse.Namespace(**{**vars(args), "edits": stage / "edits.json"})
    else:
        save_json(stage / "edits.json", edits)
    pptx = None if args.html_only else stage / "deck.pptx"
    if pptx:
        write_pptx(system, pages, boxes, asset, pptx, native_fonts=native_fonts)
    copy_report = report_copy(copy_args, manuscript, model=(system, pages, grammar, trace),
                              html=[stage / "deck.html", stage / "replay.html"], pptx=pptx, edits=edits,
                              effective_edits=effect)
    save_json(stage / "copy-report.json", copy_report)
    types = {token.split(".", 1)[1] for page in pages
             for token in used_tokens(system["patterns"][page["pattern"]]["layers"], system)
             if token.startswith("type.")}
    weight_limits = [{"token": name, "declared_weight": system["tokens"]["type"][name]["weight"],
                      "pptx_bold": system["tokens"]["type"][name]["weight"] >= 600,
                      "reason": "Native PPTX uses regular/bold flags; exact CSS weight needs target-font verification."}
                     for name in sorted(types) if system["tokens"]["type"][name]["weight"] not in {400, 700}]
    report = {"pages": len(pages), "base": edit_model["base"],
              "delivery_status": "draft",
              "copy_verification": {"status": copy_report["status"], "report": "copy-report.json"},
              "html_layout_verification": {"status": "pending", "scope": "Generated draft; browser verification has not run."},
              "required_fixed_assets": [
                  {"page": page["id"], "layer": layer, **requirement,
                   "sha256": system["fixed_assets"][requirement["asset"]]["sha256"]}
                  for page in pages for layer, requirement in system["patterns"][page["pattern"]].get("required_fixed_assets", {}).items()],
              "font_verification": "Pending actual-font browser audit; native target fonts require separate inspection. Generation is not source-replay approval.",
              "html_embedded_fonts": [{k: face[k] for k in ("family", "file", "sha256", "weight", "style", "license_file")}
                                      for face in load(pack / "assets/assets-manifest.json").get("font_faces", [])],
              "native_font_files_embedded": False,
              "native_pptx": not args.html_only, "fixed_assets": fixed_hashes, "stock_photos": stock_hashes,
              "content_assets": content_hashes,
              "data_layers": [{"page": page["id"], "layer": layer["id"], "kind": layer["kind"],
                               "chart_type": layer.get("chart_type")} for page in pages
                              for layer in system["patterns"][page["pattern"]]["layers"] if layer["kind"] in {"chart", "table"}],
              "native_chart_layout_limit": "PowerPoint manages chart labels and plot geometry; chart tracking/leading may differ. Compare the target render with HTML before delivery.",
              "native_table_layout_limit": "Native clients may expand table rows. Inspect the rendered table and adjacent captions at the inherited font size.",
              "edited_pages": list(edits["pages"]), "native_weight_limits": weight_limits if not args.html_only else []}
    save_json(stage / "make-report.json", report)
    if getattr(args, "verify_html", False):
        report["html_layout_verification"] = verify_html_delivery(stage, getattr(args, "node", "node"))
        if report["html_layout_verification"]["status"] == "failed":
            report["delivery_status"] = "rejected"
        elif copy_report["status"] == "passed":
            report["delivery_status"] = "layout_checked"
        report["font_verification"] = (
            "HTML browser font check passed; generic fonts, source fidelity and native target fonts need separate review."
            if report["html_layout_verification"]["status"] == "passed" else
            "HTML browser verification failed or is unavailable; see replay-audit.json. Native target fonts remain unverified.")
    if substitutions:
        font_evidence(stage, pages, substitutions, pptx)
        report["font_substitutions"] = substitutions
        save_json(stage / "inheritance-report.json", inheritance)
        if any(entry["pptx"]["status"] == "mismatch" for entry in substitutions):
            report["delivery_status"] = "rejected"
    if copy_report["status"] == "rejected":
        report["delivery_status"] = "rejected"
    save_json(stage / "make-report.json", report)
    return report["delivery_status"] != "rejected"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_selection_arguments(parser)
    add_copy_arguments(parser)
    parser.add_argument("pack", type=Path, help="Reviewed design pack directory or ZIP")
    parser.add_argument("manuscript", type=Path, help="Confirmed semantic manuscript")
    parser.add_argument("--assets", type=Path, help="Root for replaceable content assets")
    parser.add_argument("--source", type=Path, help="Verify original source and artwork")
    parser.add_argument("--inheritance-review", type=Path, help="Check reviewed layers against the source pack")
    parser.add_argument("--edits", type=Path, help="Edits saved from the HTML editor")
    parser.add_argument("--html-only", action="store_true", help="Skip the native export")
    parser.add_argument("--verify-html", action="store_true", help="Run browser layout verification; retain rejected diagnostic drafts")
    parser.add_argument("--node", default="node", help="Node.js executable for --verify-html")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    try:
        require(not args.out.exists() and not args.out.is_symlink(), f"Output already exists: {args.out}")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.out.parent) as temp:
            stage = Path(temp) / "made"
            stage.mkdir()
            success = make(args, stage)
            stage.rename(args.out)
    except (ValueError, TypeError, KeyError, OSError, BadZipFile, Base64Error,
            Image.DecompressionBombError, ValidationError) as error:
        parser.exit(2, f"Make rejected: {error}\n")
    if not success:
        report_path = args.out / "make-report.json"
        report = load(report_path) if report_path.exists() else {}
        if report.get("copy_verification", {}).get("status") == "rejected":
            parser.exit(2, f"Copy verification failed; diagnostic draft retained at {args.out}. See copy-report.json.\n")
        if any(row["pptx"]["status"] == "mismatch" for row in report.get("font_substitutions", ())):
            parser.exit(2, f"PPTX font declarations failed; see {report_path}.\n")
        if (args.out / "replay-audit.json").exists():
            parser.exit(2, f"HTML layout verification failed; diagnostic draft retained at {args.out}. See replay-audit.json.\n")
        parser.exit(2, f"Review the unmatched chapters in {args.out / 'compile-report.json'}\n")
    print(f"{load(args.out / 'make-report.json')['delivery_status']} written to {args.out}")


if __name__ == "__main__":
    main()
