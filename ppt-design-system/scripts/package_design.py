"""Validate a source design pack and optionally write a source-only ZIP."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from stat import S_ISLNK
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from jsonschema import ValidationError

from compile_story import check_grammar
from design_replay import check_source, check_system, font_styles, page_layers
from markdown_design import markdown_issues
from source_artwork import SOURCE_ARTWORK_KINDS, WEB_IMAGES, media_value, rank_artwork, safe_path, source_media

ROOT_FILES = {"STYLE.md", "design-system.json", "element-catalog.json", "style-grammar.json"}
MANIFEST = "assets/assets-manifest.json"
ZIP_ROOT = "design-pack/"
PHOTO_FIELDS = ("file", "sha256", "creator", "source_url", "license", "license_url", "role",
                "reuse", "distribution_basis")


def evidence_objects(record):
    return set(record.get("catalog_refs", ())) | {
        f"p{record['page']}-o{number}" for number in record.get("objects", ())
    }


def source_artwork_waiver(value):
    reason = value.strip()
    words = "".join(character for character in reason if character.isalnum()).casefold()
    if (not words or words in {"todo", "tbd", "na", "none", "placeholder", "待补", "待补充", "待填写", "占位"}
            or re.fullmatch(r"\S+\.[A-Za-z0-9]{1,8}", reason)
            or re.fullmatch(r"[\w .()/\\-]+\.(pptx?|pdf|md|png|jpe?g|webp|svg|txt|json)", reason, re.I)):
        return None
    return reason


def draft_markers(value, path):
    """Find reserved identifiers and draft states in the editable design documents."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from draft_markers(item, f"{path}/{index}")
    elif isinstance(value, dict):
        for key, item in value.items():
            address = f"{path}/{key}"
            if any(part.startswith("draft-") for part in key.split(".")):
                yield address
            if key == "status" and item == "draft":
                yield address + "=draft"
            if key not in {"reason", "statement", "finding", "use", "change", "layout", "purpose", "value"}:
                yield from draft_markers(item, address)
    elif isinstance(value, str) and re.fullmatch(r"draft-[\w-]+", value):
        yield f"{path}={value}"


def validate_pack(names, read, *, source=None, report=None):
    required = ROOT_FILES | {MANIFEST}
    errors = [f"Missing required file: {name}" for name in sorted(required - names)]
    errors += [f"Unexpected top-level file: {name}" for name in sorted(names - required)
               if not name.startswith("assets/")]
    markers = []
    for name in ("design-system.json", "style-grammar.json", "design-system.draft.json", "style-grammar.draft.json",
                 "scaffold-report.json"):
        if name in names:
            markers.extend(draft_markers(json.loads(read(name)), name))
    if markers:
        return errors + [f"Draft placeholder: {marker}" for marker in markers]
    if required - names:
        return errors
    if not read("STYLE.md").strip():
        errors.append("STYLE.md is empty")

    system, catalog, grammar, manifest = (json.loads(read(name)) for name in
        ("design-system.json", "element-catalog.json", "style-grammar.json", MANIFEST))
    check_grammar(system, catalog, grammar, check_system(system))
    if source is not None:
        if system["source"]["kind"] == "markdown":
            raw = source.read_bytes()
            check_source(system, source, source_sha256=sha256(raw).hexdigest())
            errors.extend(markdown_issues(system, raw))
        else:
            check_source(system, source)
    if manifest["version"] != 1 or manifest["source_sha256"] != catalog["source_sha256"]:
        errors.append("Asset manifest version or source fingerprint does not match")
    kind = system["source"]["kind"]
    if catalog.get("source_kind", kind) != kind:
        errors.append("Catalog and design system source types do not match")
    partial = manifest.get("selection") == "scaffold"
    if partial and kind not in SOURCE_ARTWORK_KINDS:
        errors.append("A scaffold asset manifest requires a PPTX or PDF source")

    declared = {}
    originals = {}
    derivatives = {}

    def register(item):
        file, fingerprint = item["file"], item["sha256"]
        if not safe_path(file) or f"assets/{file}" == MANIFEST:
            errors.append(f"Invalid asset path: {file}")
            return
        if file in declared and declared[file] != fingerprint:
            errors.append(f"Conflicting asset hashes: {file}")
        declared[file] = fingerprint

    for item in manifest["objects"]:
        object_id = item["id"]
        obj = catalog["objects"].get(object_id)
        if not obj or item["page"] != obj["page"] or item["object"] != obj["object"]:
            errors.append(f"Unresolved manifest source object: {object_id}")
            continue
        if object_id in originals:
            errors.append(f"Duplicate manifest source object: {object_id}")
        originals[object_id] = item["media"]
        expected_media = source_media(catalog, object_id)
        observed_media = [media_value(media) for media in item["media"]]
        if (item["status"] != ("exported" if expected_media else "no-embedded-image")
                or (partial and expected_media and not observed_media)
                or (not partial and any(token not in observed_media for token in expected_media))):
            errors.append(f"Incorrect export status or missing native media: {object_id}")
        for media, observed in zip(item["media"], observed_media):
            if observed not in expected_media:
                errors.append(f"Native media does not match its catalog object: {object_id}/{media['file']}")
            register(media)

    for derivative in manifest.get("derivatives", []):
        file = derivative["file"]
        register(derivative)
        if file in derivatives or any(file == m["file"] for records in originals.values() for m in records):
            errors.append(f"Duplicate or overlapping derivative: {file}")
        source_ids = set(derivative.get("sources", []))
        for ref in derivative.get("evidence", []):
            if ref not in system["evidence"]:
                errors.append(f"Unknown derivative evidence: {file}/{ref}")
            else:
                source_ids.update(evidence_objects(system["evidence"][ref]))
        if not derivative["treatment"].strip() or not (source_ids or derivative.get("evidence")):
            errors.append(f"Derivative needs source evidence and a treatment description: {file}")
        for object_id in sorted(source_ids):
            if object_id not in catalog["objects"]:
                errors.append(f"Unknown derivative source object: {file}/{object_id}")
            elif source_media(catalog, object_id) and not originals.get(object_id):
                errors.append(f"Derivative requires a registered original: {file}/{object_id}")
        derivatives[file] = source_ids

    source_files = set(declared)
    photos = manifest.get("stock_photos", [])
    if not isinstance(photos, list):
        errors.append("stock_photos must be an array")
        photos = []
    for photo in photos:
        if not isinstance(photo, dict) or not all(
                isinstance(photo.get(field), str) and photo[field].strip() for field in PHOTO_FIELDS):
            errors.append("Stock photo needs a file, fingerprint, creator, provenance, role and distribution basis")
            continue
        file = photo["file"]
        if file in declared:
            errors.append(f"Duplicate or overlapping stock photo: {file}")
            continue
        if (not re.fullmatch(r"[a-f0-9]{64}", photo["sha256"])
                or Path(file).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}
                or not all((url := urlsplit(photo[key])).scheme == "https" and url.hostname
                           for key in ("source_url", "license_url"))):
            errors.append(f"Invalid stock photo fingerprint, format or source URL: {file}")
            continue
        register(photo)

    faces = manifest.get("font_faces", [])
    if not isinstance(faces, list):
        errors.append("font_faces must be an array")
        faces = []
    for face in faces:
        if not isinstance(face, dict) or not all(key in face for key in ("file", "sha256", "license_file", "license_sha256")):
            errors.append("Font face needs font and license files with hashes")
            continue
        register(face)
        register({"file": face["license_file"], "sha256": face["license_sha256"]})

    for file, fingerprint in sorted(declared.items()):
        name = f"assets/{file}"
        if name not in names:
            errors.append(f"Missing manifest asset: {name}")
        elif sha256(read(name)).hexdigest() != fingerprint:
            errors.append(f"SHA-256 mismatch: {name}")
    errors += [f"Asset is not listed in the manifest: {name}" for name in sorted(names - required)
               if name.startswith("assets/") and name[7:] not in declared]

    def check_reference(asset, path, object_ids, hint=""):
        ids = ", ".join(sorted(object_ids)) or "missing"
        context = f"({path}, evidence/{asset['evidence']}, object_id={ids}){hint}"
        if asset["file"] not in source_files or declared[asset["file"]] != asset["sha256"]:
            errors.append(f"Design asset has no matching manifest entry: {asset['file']} {context}")
        return context

    for name, family in system["families"].items():
        if "backdrop" in family:
            backdrop = family["backdrop"]
            refs = evidence_objects(system["evidence"][backdrop["evidence"]])
            check_reference(backdrop, f"families/{name}/backdrop", refs)
    fixed_sources = {}
    hint = (f". Keep the corresponding original object record in the scaffold-exported {MANIFEST} "
            "when editing the manifest and verify its source hash.")
    for asset_id, asset in system.get("fixed_assets", {}).items():
        evidence = system["evidence"][asset["evidence"]]
        path = f"fixed_assets/{asset_id}"
        if kind == "pdf":
            refs = evidence_objects(evidence)
            check_reference(asset, path, refs, f". Check the matching original or derivative entry in {MANIFEST}. "
                            "For a derivative, verify its file, sha256 and catalog links (sources or evidence).")
            native = {ref for ref in refs if any(
                m["file"] == asset["file"] and m["sha256"] == asset["sha256"]
                and WEB_IMAGES.get(Path(m["file"]).suffix.lower()) == m["mime"] and not m.get("needs_context")
                for m in originals.get(ref, ()))}
            if refs == native:
                fixed_sources[asset_id] = {(ref, asset["sha256"]) for ref in native}
            elif refs <= derivatives.get(asset["file"], set()):
                fixed_sources[asset_id] = {(ref, m["sha256"]) for ref in refs for m in originals.get(ref, ())}
            else:
                errors.append(f"Fixed PDF derivative has no catalog source link: {asset['file']} (or register its Web original)")
            continue
        object_id = f"p{evidence['page']}-o{evidence['objects'][0]}"
        context = check_reference(asset, path, [object_id], hint)
        source_hash = asset.get("source_sha256", asset["sha256"])
        if source_hash not in {m["sha256"] for m in originals.get(object_id, [])}:
            errors.append(f"Fixed asset source hash is not registered: {asset['file']}/{object_id} {context}")
        if "source_sha256" in asset and object_id not in derivatives.get(asset["file"], set()):
            errors.append(f"Fixed derivative has no source link: {asset['file']}/{object_id}")
        fixed_sources[asset_id] = {(object_id, source_hash)}
    if kind in SOURCE_ARTWORK_KINDS and not errors:
        ranked, _ = rank_artwork(catalog, originals, kind, require_inventory=partial)
        eligible = {(ref, row["sha256"]) for row in ranked for ref in row["occurrences"]}
        used = {layer["asset"] for pattern in system["patterns"] for layer, _, _ in page_layers(system, {"pattern": pattern})
                if layer["kind"] == "image" and "asset" in layer}
        covered = any(fixed_sources[asset] & eligible
                      and Path(system["fixed_assets"][asset]["file"]).suffix.lower() in WEB_IMAGES for asset in used)
        if len(ranked) >= 3 and not covered:
            reason = source_artwork_waiver(system.get("source_asset_waiver", ""))
            if reason:
                if report is not None:
                    report["source_asset_waiver"] = reason
            else:
                top = ", ".join(f"{row['id']} ({next(iter(row['occurrences']))}, {row['page_count']} page(s))"
                                for row in ranked[:5])
                cause = "fixed_assets is empty" if not fixed_sources else "no pattern image uses an eligible source fixed asset"
                errors.append(f"Source artwork reuse required: {len(ranked)} distinct Web embedded originals; {cause}. "
                              f"Top source assets: {top}. Run python ppt-design-system/scripts/extract_review.py scaffold "
                              "<scan-dir> --out <draft-pack>, or set a concrete source_asset_waiver in design-system.json.")
    if not errors:
        try:
            font_styles(reader=lambda name: read("assets/" + name))
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append(str(error))
    return errors


def check_zip(path, *, source=None, report=None):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if (len(names) != len(set(names))
                or any(not safe_path(entry.filename.rstrip("/")) or S_ISLNK(entry.external_attr >> 16)
                       for entry in entries)):
            return ["ZIP has duplicate entries, symbolic links, or invalid paths"]
        files = {entry.filename for entry in entries if not entry.is_dir()}
        errors = [f"File outside design-pack/: {name}" for name in sorted(files)
                  if not name.startswith(ZIP_ROOT)]
        pack_names = {name[len(ZIP_ROOT):] for name in files if name.startswith(ZIP_ROOT)}
        return errors + validate_pack(pack_names, lambda name: archive.read(ZIP_ROOT + name), source=source, report=report)


def check_directory(path, output, *, source=None, report=None):
    entries = list(path.rglob("*"))
    if any(entry.is_symlink() for entry in entries):
        return ["Design pack has symbolic links"]
    files = {entry.relative_to(path).as_posix(): entry for entry in entries if entry.is_file()}
    errors = validate_pack(files.keys(), lambda name: files[name].read_bytes(), source=source, report=report)
    if not errors and output is not None:
        if output.resolve().is_relative_to(path.resolve()):
            return ["Output ZIP must be outside the design pack"]
        with ZipFile(output, "x", compression=ZIP_DEFLATED) as archive:
            for name, entry in sorted(files.items()):
                archive.writestr(ZIP_ROOT + name, entry.read_bytes())
        return check_zip(output)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path, help="Design pack directory or existing ZIP")
    parser.add_argument("--out", type=Path, help="Write a new source-only ZIP from a directory")
    parser.add_argument("--source", type=Path, help="Verify the original source and its declared Markdown tokens")
    args = parser.parse_args()
    report = {}
    try:
        if args.pack.is_dir():
            errors = check_directory(args.pack, args.out, source=args.source, report=report)
        elif args.out is None:
            errors = check_zip(args.pack, source=args.source, report=report)
        else:
            parser.error("--out requires a design pack directory")
    except (OSError, BadZipFile, ValueError, KeyError, TypeError, ValidationError) as error:
        errors = [str(error)]
    if errors:
        parser.exit(2, "Design pack rejected:\n- " + "\n- ".join(errors) + "\n")
    print(f"Design pack verified: {args.out or args.pack}")
    if "source_asset_waiver" in report:
        print(f"Source artwork waived by source_asset_waiver: {report['source_asset_waiver']}")


if __name__ == "__main__":
    main()
