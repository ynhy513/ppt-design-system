"""Build editable coordinate drafts from the source artwork inventory."""

from collections import defaultdict
from hashlib import sha256

from PIL import Image

from design_replay import require
from source_artwork import MAX_ASSET_BYTES, MAX_ASSETS, visible_box, inventory_from_scan, rank_artwork, scan_asset_path


def asset_summary(row, reason):
    return {**{key: row[key] for key in ("id", "file", "sha256", "mime", "bytes", "pages", "page_count")},
            "reason": reason, "source_objects": list(row["occurrences"])}


def image_layer(identifier, box, media, asset):
    crop = media["crop"]
    positions = []
    for a, b in (("l", "r"), ("t", "b")):
        start, end = max(0, int(crop.get(a, 0))), max(0, int(crop.get(b, 0)))
        positions.append(round(100 * start / (start + end), 2) if start + end else 50)
    return {"kind": "image", "id": identifier, "box": box, "asset": asset,
            "fit": "cover" if any(int(value) for value in crop.values()) else "fill", "position": positions}


def scaffold_artwork(catalog, manifest, scan_assets, out_assets):
    measured = inventory_from_scan(catalog, manifest, scan_assets)
    require(catalog.get("embedded_media", measured) == measured,
            "Scan catalog embedded inventory does not match the manifest and files")
    catalog["embedded_media"] = measured
    originals = {item["id"]: item["media"] for item in manifest["objects"]}
    ranked, unsupported = rank_artwork(catalog, originals, catalog["source_kind"])
    skipped = [asset_summary(row, row["reason"]) for row in unsupported]
    candidates = []
    for row in ranked:
        if row["bytes"] > MAX_ASSET_BYTES:
            skipped.append(asset_summary(row, "over-byte-limit"))
        elif not row["max_area"]:
            skipped.append(asset_summary(row, "no-visible-bounds"))
        else:
            if row["mime"] != "image/svg+xml":
                with Image.open(scan_asset_path(scan_assets, row["file"])) as image:
                    if image.width * image.height > 16_000_000 or getattr(image, "is_animated", False):
                        skipped.append(asset_summary(row, "unsupported-replay-raster"))
                        continue
            candidates.append(row)
    objects = catalog["objects"]
    boxes = {key: visible_box(obj) for key, obj in objects.items()}
    cover_options = defaultdict(list)
    for row in candidates:
        for key in row["occurrences"]:
            if objects[key]["page"] == 1 and boxes[key]:
                cover_options[key].append(row)
    cover_objects = sorted(cover_options, key=lambda key: (-boxes[key][2] * boxes[key][3], key))[:8]
    # Give each chosen position one registered representation before spending slots on alternatives.
    cover = {}
    for key in cover_objects:
        row = min(cover_options[key], key=lambda r: measured[key].index(r["occurrences"][key]))
        cover[row["id"]] = row
    for key in cover_objects:
        for row in cover_options[key]:
            if len(cover) < 8:
                cover.setdefault(row["id"], row)
    remaining = []
    for row in candidates:
        if row["id"] in cover:
            continue
        if row["cover_area"] and row["page_count"] == 1:
            skipped.append(asset_summary(row, "over-cover-limit"))
        else:
            remaining.append(row)
    candidates = list(cover.values()) + remaining
    selected = candidates[:MAX_ASSETS]
    skipped.extend(asset_summary(row, "over-selection-limit") for row in candidates[MAX_ASSETS:])

    pptx = catalog["source_kind"] == "pptx"
    fixed, evidence, patterns = {}, {}, {}
    rows_by_object = defaultdict(list)
    by_page = defaultdict(list)
    for identifier, obj in objects.items():
        by_page[obj["page"]].append(identifier)

    def evidence_for(identifier):
        obj = objects[identifier]
        key = f"source-{identifier}"
        evidence[key] = {"page": obj["page"], "region": boxes[identifier], "catalog_refs": [identifier],
                         "finding": f"Measured source bounds of {identifier}. Review applicability."}
        if pptx:
            evidence[key]["objects"] = [obj["object"]]
        return key

    out_assets.mkdir()
    for row in selected:
        for identifier in row["occurrences"]:
            if catalog["objects"][identifier]["page"] != 1 or (row["id"] in cover and identifier in cover_objects):
                rows_by_object[identifier].append(row)
        anchor = next(identifier for identifier in row["occurrences"] if boxes[identifier])
        source_file = scan_asset_path(scan_assets, row["file"])
        data = source_file.read_bytes()
        require(len(data) == row["bytes"] and sha256(data).hexdigest() == row["sha256"],
                f"SHA-256 or size mismatch on scan asset: {row['file']}")
        (out_assets / row["file"]).write_bytes(data)
        fixed[row["id"]] = {"file": row["file"], "sha256": row["sha256"], "evidence": evidence_for(anchor)}

    draft_objects = []
    for item in manifest["objects"]:
        identifier = item["id"]
        keep = {row["sha256"] for row in rows_by_object.get(identifier, [])}
        if keep:
            originals_kept = [media for media in item["media"]
                              if media["sha256"] in keep and not media.get("needs_context")]
            draft_objects.append({**item, "media": originals_kept})
    draft_manifest = {"version": manifest["version"], "source_sha256": manifest["source_sha256"],
                      "selection": "scaffold", "objects": draft_objects}

    def page_rank(page):
        visible = [identifier for identifier in by_page[page] if boxes[identifier]]
        return (-sum(identifier in rows_by_object for identifier in visible), -len(visible), page)

    def is_text(identifier):
        obj = objects[identifier]
        if "has_text" in obj:
            return obj["has_text"]
        return any(catalog["tokens"][token]["kind"] == "type" for token in obj["tokens"])

    pages = [1, *sorted(sorted(range(2, catalog["pages"] + 1), key=page_rank)[:3])]
    representative = []
    for page in pages:
        visible = [identifier for identifier in by_page[page] if boxes[identifier]]
        text_ids = set(sorted((identifier for identifier in visible if is_text(identifier)),
                              key=lambda identifier: (-boxes[identifier][2] * boxes[identifier][3], identifier))[:6])
        layers, source_layers, omitted = [], [], []
        for identifier in by_page[page]:
            obj = objects[identifier]
            box = boxes[identifier]
            rows = rows_by_object.get(identifier, [])
            if not box:
                if rows or is_text(identifier):
                    omitted.append({"object_id": identifier, "reason": "no-visible-bounds"})
                continue
            if page == 1 and identifier not in cover_objects and measured.get(identifier):
                omitted.append({"object_id": identifier, "reason": "image-not-selected"})
            if rows:
                # Office may provide multiple representations of one image; draw the first native Web match.
                asset = min(rows, key=lambda row: measured[identifier].index(row["occurrences"][identifier]))
                media = asset["occurrences"][identifier]
                layer = image_layer(identifier, box, media, asset["id"])
            elif identifier in text_ids:
                layer = {"kind": "text", "id": identifier, "box": box, "slot": f"slot-{identifier}"}
                media = None
            else:
                continue
            source_bounds = obj.get("slide_bounds", obj["bounds"])
            limits = []
            if obj.get("parent"):
                limits.append("Grouped objects use axis-aligned bounds; review group rotation and mirroring.")
            if any(abs(a - b / 100) > 0.000005 for a, b in zip(source_bounds, box)):
                limits.append("Bounds clipped to the slide; image pixels at the frame edges may differ.")
            angle = (obj.get("rotation", 0) + 180) % 360 - 180
            if angle and -45 <= angle <= 45:
                layer["rotation"] = angle
            elif angle:
                limits.append("Source rotation lies outside the supported layer range.")
            if media and layer["fit"] == "cover":
                limits.append("Source crop approximated with cover and object position.")
            if len(rows) > 1:
                limits.append("Multiple eligible representations; the first selected registered image is drawn.")
            layers.append(layer)
            source_layers.append({"layer_id": identifier, "object_id": identifier, "evidence": evidence_for(identifier),
                                  "source_bounds": source_bounds, "box": box, "rotation": obj.get("rotation"),
                                  "crop": media["crop"] if media else None, "limitations": limits})
        pattern_id = f"source-page-{page}"
        patterns[pattern_id] = {"layers": layers}
        representative.append({"page": page, "pattern_id": pattern_id, "layers": source_layers,
                               "omitted": omitted,
                               "limitations": [] if pptx else ["PDF text lines follow image layers; review paint order."]})
    report = {
        "asset_selection": {"eligible_count": len(ranked), "max_assets": MAX_ASSETS, "max_asset_bytes": MAX_ASSET_BYTES,
                            "selected": [asset_summary(row, "cover" if row["id"] in cover else "page-frequency") for row in selected],
                            "skipped": skipped},
        "representative_pages": representative,
    }
    return {"fixed_assets": fixed, "evidence": evidence, "patterns": patterns}, draft_manifest, report
