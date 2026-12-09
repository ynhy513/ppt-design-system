"""Compare user-supplied copy with a manuscript and the text in produced files."""

import argparse
from datetime import datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import unicodedata
from zipfile import BadZipFile, ZipFile

from jsonschema import ValidationError
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from compile_story import check_manuscript, compile_story
from data_layers import chart_html, config, number_text, parse_data
from design_replay import digest, load, page_layers, require
from package_design import MANIFEST, ZIP_ROOT, check_directory, check_zip

SCRIPT = Path(__file__).with_name("replay_copy.cjs")
LIMITS = ["Text baked into raster images is not extracted; inspect it visually.",
          "Office-rendered glyphs, clipping and automatic chart layout require a target-app review."]
INPUTS = ("original", "manuscript", "copy_map", "edits")


def add_arguments(parser):
    parser.add_argument("--original", type=Path, help="Original user copy in UTF-8")
    parser.add_argument("--copy-map", type=Path, help="Original fragment-to-target map")
    parser.add_argument("--approval", type=Path, help="Explicit user approval for the reported changes")
    parser.add_argument("--legacy-review-sha256",
                        help="Independently recorded original inheritance review SHA-256 for legacy --edits")


def width_chars(text):
    """Yield the checker's width-folded characters and their original offsets."""
    previous = None
    for index, raw in enumerate(text):
        folded = unicodedata.normalize("NFKC", raw) if 0xFF00 <= ord(raw) <= 0xFFEF else raw
        for char in folded:
            if previous is not None:
                prior, start, end = previous
                if "\u30a0" <= prior <= "\u30ff" and char in "\u3099\u309a":
                    pair = prior + char
                    combined = unicodedata.normalize("NFC", pair)
                    if combined == pair:
                        yield previous
                        yield char, index, index + 1
                    else:
                        for letter in combined:
                            yield letter, start, index + 1
                    previous = None
                    continue
                yield prior, start, end
            previous = (char, index, index + 1)
    if previous is not None:
        yield previous


def normalize(text):
    return " ".join("".join(char for char, _, _ in width_chars(text)).split())


def json_hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def pointer_part(key):
    return str(key).replace("~", "~0").replace("/", "~1")


def fields(chapter, index):
    base = f"/chapters/{index}"
    for name, value in chapter["fields"].items():
        yield (f"{base}/fields/{pointer_part(name)}", name, value)
    for i, item in enumerate(chapter["items"]):
        for name, value in item.items():
            yield (f"{base}/items/{i}/{pointer_part(name)}", (i, name), value)


def targets(manuscript, system=None, pages=None, grammar=None, trace=None):
    if pages is None:
        return {("path", path): value for i, chapter in enumerate(manuscript["chapters"])
                for path, _, value in fields(chapter, i)}, {}
    copy, expected = {}, {}
    recipes = {row["chapter"]: grammar["recipes"][row["recipe"]] for row in trace["compiled"]}
    chapter_index = {chapter["id"]: i for i, chapter in enumerate(manuscript["chapters"])}
    for page in pages:
        name, slots = page["id"], page["slots"]
        index = chapter_index[name]
        recipe = recipes[name]
        slot_paths = {recipe["items"][field[0]][field[1]] if isinstance(field, tuple) else recipe["fields"][field]: path
                      for path, field, _ in fields(manuscript["chapters"][index], index)}
        expected[name] = {}
        for layer, address, slot in page_layers(system, page):
            kind = layer["kind"]
            if kind not in {"text", "chart", "table"}:
                continue
            value = slots[slot] if slot is not None else layer["value"]
            location = ("path", slot_paths[slot]) if slot is not None else ("layer", name, *address)
            if kind == "text" or value == "":
                copy[location] = value
                if value:
                    expected[name][address] = (kind, value, [])
                continue
            data = parse_data(value, kind)
            for key, leaf in data_items(data):
                copy[(*location, key)] = leaf
            if kind == "table":
                labels = [cell for row in [data["headers"], *data["rows"]] for cell in row]
            else:
                labels = chart_labels(data, layer, system)
            expected[name][address] = (kind, data, labels)
    return copy, expected


def data_items(value, prefix=""):
    if isinstance(value, (list, dict)):
        items = enumerate(value) if isinstance(value, list) else value.items()
        for key, item in items:
            yield from data_items(item, f"{prefix}/{pointer_part(key)}")
    elif value is not None:
        yield prefix, number_text(value) if type(value) in (int, float) else value


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        if tag == "text":
            self.active = True
            self.labels.append("")

    def handle_endtag(self, tag):
        if tag == "text":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.labels[-1] += data


def visible_chart_labels(labels):
    return [label for label in labels if normalize(label)]


def chart_labels(data, layer, system):
    parser = Labels()
    parser.feed(chart_html(data, config(layer, system)).split("</svg>", 1)[0])
    return visible_chart_labels(parser.labels)


def address(target):
    location = target.keys() - {"origin", "fragments"}
    if location == {"page", "layers"}:
        page, layers = target["page"], target["layers"]
        require(isinstance(page, str) and isinstance(layers, list) and 1 <= len(layers) <= 2
                and all(isinstance(layer, str) and layer for layer in layers), "Invalid layer address")
        return ("layer", page, *layers)
    require(location in ({"path"}, {"path", "data_path"})
            and all(isinstance(target[key], str) and target[key].startswith("/") for key in location),
            "Expected path and optional data_path, or page and layers")
    return ("path", target["path"], *((target["data_path"],) if "data_path" in target else ()))


def changes(original, mapping, copy, *, has_pack):
    require(mapping.keys() == {"version", "original_sha256", "fragments", "targets"} and mapping["version"] == 1
            and isinstance(mapping["fragments"], list) and isinstance(mapping["targets"], list), "Invalid copy map")
    fragments, intervals = {}, []
    for fragment in mapping["fragments"]:
        require(fragment.keys() == {"id", "start", "end"}, "Invalid original fragment")
        start, end, identifier = fragment["start"], fragment["end"], fragment["id"]
        require(isinstance(identifier, str) and identifier and identifier not in fragments
                and type(start) is int and type(end) is int and 0 <= start < end <= len(original)
                and original[start:end].strip(), "Invalid, empty or duplicate original fragment")
        fragments[identifier] = (start, end)
        intervals.append((start, end))
    end = 0
    for start, next_end in sorted(intervals):
        require(end <= start and not original[end:start].strip(), "Source fragments overlap or omit original characters")
        end = next_end
    require(not original[end:].strip(), "Source fragments omit original characters")
    disclosures = {}
    paths = {key[:2] for key in copy if key[0] == "path"}
    for target in mapping["targets"]:
        key = address(target)
        if not has_pack and (key[0] == "layer" or len(key) == 3):
            continue
        origin, references = target.get("origin"), target.get("fragments", [])
        require(key not in disclosures and (key in copy or len(key) == 3 and key[:2] in paths)
                and isinstance(references, list) and all(isinstance(ref, str) and ref in fragments for ref in references)
                and (origin == "source" and references or origin == "added" and not references),
                f"Invalid or duplicate disclosure: {'/'.join(key)}")
        disclosures[key] = (origin, references)
    result, seen = [], set()

    def add(kind, key, before, after, disclosed):
        result.append({"id": json_hash([kind, key]), "kind": kind, "address": key,
                       "original": before, "current": after, "disclosed": disclosed})

    for key, value in copy.items():
        if not value.strip():
            continue
        origin, refs = disclosures.get(key, (None, []))
        if not refs:
            add("template_text" if key[0] == "layer" else "added", key, "", value, origin == "added")
            continue
        pieces, previous_end, reordered = [], None, False
        for ref in refs:
            start, end = fragments[ref]
            if previous_end is not None:
                gap = original[previous_end:start]
                reordered |= start < previous_end
                pieces.append(gap if start >= previous_end and not gap.strip() else " ")
            pieces.append(original[start:end])
            previous_end = end
        before = "".join(pieces)
        if seen.intersection(refs) or len(set(refs)) != len(refs):
            add("template_text" if key[0] == "layer" else "added", key, before, value, False)
        elif reordered or normalize(before) != normalize(value):
            add("rewritten", key, before, value, True)
        seen.update(refs)
    for key, (start, end) in fragments.items():
        if key not in seen:
            add("omitted", ("fragment", key), original[start:end], "", True)
    return sorted(result, key=lambda change: (change["address"], change["kind"]))


def approval_fields(record, keys, address):
    require(isinstance(record, dict), f"Invalid {address}: expected an object")
    if missing := keys - record.keys():
        raise ValueError(f"Invalid {address}: missing fields {', '.join(sorted(missing))}")
    if extra := record.keys() - keys:
        raise ValueError(f"Invalid {address}: unexpected fields {', '.join(sorted(extra))}")


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)


def approval_matches(approval, inputs, difference, entries, *, legacy_edits_sha=None):
    approval_fields(approval, {
        "version", "decision", "approved_by", "approved_at", "evidence", "inputs", "diff_sha256", "approved_change_ids",
    }, "approval record")
    require(type(approval["version"]) is int and approval["version"] == 1, "Invalid approval.version: expected 1")
    require(approval["decision"] == "approved", "Invalid approval.decision: expected approved")
    for key in ("approved_by", "approved_at", "evidence"):
        require(isinstance(approval[key], str) and approval[key].strip(), f"Invalid approval.{key}: expected nonempty text")
    try:
        timestamp = datetime.fromisoformat(approval["approved_at"])
    except ValueError:
        raise ValueError("Invalid approval.approved_at: expected ISO 8601 with a timezone") from None
    require(timestamp.utcoffset() is not None, "Invalid approval.approved_at: timestamp must include a timezone")
    approval_fields(approval["inputs"], inputs.keys(), "approval.inputs")
    for key, value in approval["inputs"].items():
        require(valid_sha(value) or key == "edits_sha256" and value is None,
                f"Invalid approval.inputs.{key}: expected a SHA-256 digest" + (" or null" if key == "edits_sha256" else ""))
    require(valid_sha(approval["diff_sha256"]), "Invalid approval.diff_sha256: expected a SHA-256 digest")
    ids = approval["approved_change_ids"]
    require(isinstance(ids, list) and all(map(valid_sha, ids)),
            "Invalid approval.approved_change_ids: expected a list of SHA-256 IDs")
    matches = approval["inputs"] == inputs or bool(
        legacy_edits_sha and approval["inputs"] == {**inputs, "edits_sha256": legacy_edits_sha})
    return matches and approval["diff_sha256"] == difference and sorted(ids) == sorted(entry["id"] for entry in entries)


def paragraph_text(frame):
    return "\n".join("".join(" " if node.tag.endswith("}br") else (node.text or "") for node in paragraph._p.xpath(
        "./a:r/a:t | ./a:fld[not(@type='slidenum')]/a:t | ./a:br"))
                     for paragraph in frame.paragraphs)


def native_rows(file, pages):
    slides = Presentation(file).slides
    require(len(slides) == len(pages), "PPTX slide count does not match the storyboard")
    result = {}

    def visit(shapes, page, prefix=()):
        for shape in shapes:
            if shape._element.xpath("./*/p:cNvPr[@hidden='1' or @hidden='true']"):
                continue
            key = (*prefix, shape.name)
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                visit(shape.shapes, page, key)
                continue
            if shape.has_table:
                labels = [paragraph_text(cell.text_frame) for row in shape.table.rows for cell in row.cells]
                data = ("table", "", labels)
            elif shape.has_chart:
                chart = shape.chart
                data = ("chart", {
                    "categories": [item.label for item in chart.plots[0].categories],
                    "unit": paragraph_text(chart.chart_title.text_frame) if chart.has_title else "",
                    "series": [{"name": series.name, "values": list(series.values)} for series in chart.series],
                }, [])
            elif shape.has_text_frame and (text := paragraph_text(shape.text_frame)).strip():
                data = ("text", text, [])
            else:
                continue
            require(key not in result[page], f"Duplicate PPTX text layer: {page}/{'/'.join(key)}")
            result[page][key] = data

    for name, slide in zip(pages, slides):
        result[name] = {}
        visit(slide.shapes, name)
        if slide._element.get("showMasterSp", "1") != "0":
            for label, owner in (("layout", slide.slide_layout), ("master", slide.slide_layout.slide_master)):
                visit([shape for shape in owner.shapes if not shape.is_placeholder], name, (label,))
    return result


def native_font_declarations(file, pages):
    result = {}

    def visit(shapes, page, prefix=()):
        for shape in shapes:
            key = (*prefix, shape.name)
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                visit(shape.shapes, page, key)
                continue
            root = shape.chart._chartSpace if shape.has_chart else shape._element
            faces = {role: sorted({entry.get("typeface") for entry in root.xpath(f".//a:{tag}")
                                   if entry.get("typeface")})
                     for role, tag in (("latin", "latin"), ("east_asian", "ea"))}
            if any(faces.values()):
                result[(page, key)] = faces

    for page, slide in zip(pages, Presentation(file).slides):
        visit(slide.shapes, page["id"])
    return result


def comparable(value):
    if isinstance(value, str):
        return normalize(value)
    if isinstance(value, list):
        return [comparable(item) for item in value]
    if isinstance(value, dict):
        return {key: comparable(item) for key, item in value.items()}
    return value


def compare_output(expected, html, pptx, node):
    digests = {file: digest(file) for file in [*html, *([pptx] if pptx else [])]}
    checks = []
    if html:
        request = subprocess.run([node, str(SCRIPT), *map(str, html)], check=True, capture_output=True,
                                 text=True, timeout=120)
        outputs = json.loads(request.stdout)
        require(len(outputs) == len(html), "Incomplete browser copy report")
        for file, pages in zip(html, outputs):
            rows = {}
            for page in pages:
                page_id = page["page"]
                require(page_id not in rows, "Duplicate HTML slide ID")
                page_rows = {tuple(row["layers"]): (row["text"], row["labels"]) for row in page["rows"]
                             if normalize(row["text"]) or any(map(normalize, row["labels"]))}
                for layer, (kind, _, _) in expected.get(page_id, {}).items():
                    if kind == "chart" and layer in page_rows:
                        text, labels = page_rows[layer]
                        page_rows[layer] = (text, visible_chart_labels(labels))
                rows[page_id] = page_rows
            wanted = {page: {layer: (value if kind == "text" else "", labels)
                             for layer, (kind, value, labels) in content.items()}
                      for page, content in expected.items()}
            checks.append((file, rows, wanted))
    if pptx:
        wanted = {page: {layer: (kind, value if kind != "table" else "", labels if kind == "table" else [])
                         for layer, (kind, value, labels) in content.items()} for page, content in expected.items()}
        checks.append((pptx, native_rows(pptx, expected), wanted))
    artifacts, mismatches = [], []
    for file, actual, wanted in checks:
        require(digest(file) == digests[file], f"Artifact changed during copy verification: {file}")
        artifacts.append({"file": file.name, "sha256": digests[file], "pages": list(actual),
                          "text_layers": sum(map(len, actual.values()))})
        if list(actual) != list(wanted):
            mismatches.append({"kind": "rendered_mismatch", "file": file.name, "address": ["pages"],
                               "original": list(wanted), "current": list(actual)})
        for page in actual.keys() | wanted.keys():
            before, after = wanted.get(page, {}), actual.get(page, {})
            for key in before.keys() | after.keys():
                wanted_row, actual_row = before.get(key), after.get(key)
                if comparable(list(wanted_row or ())) != comparable(list(actual_row or ())):
                    mismatches.append({"kind": "rendered_mismatch", "file": file.name, "address": [page, *key],
                                       "original": wanted_row, "current": actual_row})
    return artifacts, sorted(mismatches, key=lambda entry: (entry["file"], entry["address"]))


def edit_fingerprint(record):
    def canonical(value):
        if isinstance(value, dict):
            return {key: canonical(item) for key, item in value.items()}
        if isinstance(value, list):
            return [canonical(item) for item in value]
        return int(value) if isinstance(value, float) and value.is_integer() else value
    return json_hash(canonical(record)) if record and record["pages"] else None


def report_copy(args, manuscript, *, model=None, html=(), pptx=None, edits=None, effective_edits=None):
    report = {"status": "draft", "scope": "artifacts" if html or pptx else "manuscript",
              "changes": [], "diff_sha256": None, "artifacts": [], "limitations": LIMITS}
    try:
        paths = {name: getattr(args, name, None) for name in INPUTS}
        raw_inputs = {f"{name}_sha256": digest(path) if path else None for name, path in paths.items()}
        edit_hash = edit_fingerprint(effective_edits)
        require(not paths["edits"] or edits is not None and effective_edits is not None,
                "Edit file must be validated against the deck before approval")
        require(not edit_hash or paths["edits"], "Effective edits need a hash-bound input file")
        report["inputs"] = inputs = {**raw_inputs, "edits_sha256": edit_hash}
        approval = getattr(args, "approval", None)
        report["approval_sha256"] = digest(approval) if approval else None
        record = load(approval) if approval else None
        require(not approval or isinstance(record, dict), "Invalid approval record: expected an object")
        if not paths["original"] or not paths["copy_map"]:
            report["reason"] = "Original user copy and its map are required to advance beyond draft"
            return report
        require(load(paths["manuscript"]) == manuscript and
                (edits is None or paths["edits"] is None or load(paths["edits"]) == edits),
                "Effective copy differs from the hash-bound manuscript or edits")
        original = paths["original"].read_bytes().decode("utf-8")
        mapping = load(paths["copy_map"])
        require(mapping["original_sha256"] == inputs["original_sha256"], "Original copy SHA-256 does not match map")
        copy, expected = targets(manuscript, *(model or ()))
        report["changes"] = entries = changes(original, mapping, copy, has_pack=model is not None)
        report["diff_sha256"] = difference = json_hash(entries)
        approved = approval is not None and approval_matches(record, inputs, difference, entries,
                                                              legacy_edits_sha=raw_inputs["edits_sha256"])
        report["approval"] = "matched" if approved else ("missing_or_stale" if entries else "not_required")
        if not entries or approved and all(entry["disclosed"] for entry in entries):
            report["status"] = "passed"
        if html or pptx:
            require(model is not None, "Artifact comparison requires --pack")
            report["artifacts"], mismatches = compare_output(expected, html, pptx, getattr(args, "node", "node"))
            report["rendered_changes"] = mismatches
            if mismatches:
                report["status"] = "rejected"
        require(all(not path or digest(path) == raw_inputs[f"{name}_sha256"] for name, path in paths.items())
                and (not approval or digest(approval) == report["approval_sha256"]),
                "Copy inputs changed during verification")
    except (ValueError, TypeError, KeyError, AttributeError, OSError, BadZipFile, subprocess.SubprocessError) as error:
        report.update(status="rejected", error=getattr(error, "stderr", None) or str(error))
    return report


def pack_model(pack, manuscript, edits, review_path=None, legacy_review_sha=None):
    from check_inherited_layout import effective_fonts, verify_inherited_layout
    from make_deck import apply_edits, effective_edit_record, model_for_edits, production_editor_model

    names = ("design-system.json", "element-catalog.json", "style-grammar.json", MANIFEST)
    errors = check_directory(pack, None) if pack.is_dir() else check_zip(pack)
    require(not errors, "Design pack rejected: " + " / ".join(errors))
    if pack.is_dir():
        system, catalog, grammar, manifest = [load(pack / name) for name in names]
    else:
        with ZipFile(pack) as archive:
            system, catalog, grammar, manifest = [json.loads(archive.read(ZIP_ROOT + name)) for name in names]
    plan, trace = compile_story(system, catalog, grammar, manuscript)
    require(plan is not None, "Some chapters need a reviewed extension before artifact comparison")
    supplied, effect = None, None
    if review_path:
        system, _, _ = effective_fonts(system, review_path)
    require(legacy_review_sha is None or edits, "--legacy-review-sha256 requires --edits and --inheritance-review")
    if edits:
        model, legacy_base = production_editor_model(system, plan, grammar, trace, manuscript, manifest,
                                                     review_path, legacy_review_sha)
        supplied = load(edits)
        edit_model = model_for_edits(model, supplied, legacy_base)
        plan, boxes, _ = apply_edits(plan, edit_model, supplied, set())
        if review_path:
            verify_inherited_layout(review_path, system, plan["pages"], boxes=boxes)
        effect = effective_edit_record(model, plan, boxes)
    return (system, plan["pages"], grammar, trace), supplied, effect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manuscript", type=Path)
    add_arguments(parser)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--edits", type=Path)
    parser.add_argument("--inheritance-review", type=Path, help="Inheritance review used to create this edit file")
    parser.add_argument("--html", type=Path, action="append", default=[])
    parser.add_argument("--pptx", type=Path)
    parser.add_argument("--node", default="node")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        manuscript = load(args.manuscript)
        check_manuscript(manuscript)
        require(args.pack or not (args.html or args.pptx or args.edits or args.inheritance_review or args.legacy_review_sha256),
                "--pack is required for artifacts, edits, or an inheritance review")
        model, supplied, effect = (pack_model(args.pack, manuscript, args.edits, args.inheritance_review,
                                              args.legacy_review_sha256)
                                   if args.pack else (None, None, None))
        report = report_copy(args, manuscript, model=model, html=args.html, pptx=args.pptx,
                             edits=supplied, effective_edits=effect)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (ValueError, TypeError, KeyError, OSError, ValidationError, BadZipFile) as error:
        parser.exit(2, f"Copy check rejected: {error}\n")
    print(f"Copy check {report['status']}. See {args.out}.")
    return {"passed": 0, "draft": 1, "rejected": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
