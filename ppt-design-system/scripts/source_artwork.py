"""Rank source-backed Web images for scaffold and source pack validation."""

from collections import defaultdict
from math import isfinite
from pathlib import Path, PurePosixPath

from design_replay import require


WEB_IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp", ".svg": "image/svg+xml"}
SOURCE_ARTWORK_KINDS = {"pptx", "pdf"}
MAX_ASSETS = 20
MAX_ASSET_BYTES = 8 * 1024**2


def safe_path(name):
    path = PurePosixPath(name)
    return (bool(path.parts) and not path.is_absolute() and ".." not in path.parts
            and "\\" not in name and path.as_posix() == name)


def clipped_box(bounds):
    if len(bounds) != 4 or not all(isinstance(value, (int, float)) and isfinite(value) for value in bounds):
        return None
    x, y, width, height = bounds
    left, top, right, bottom = (round(100 * min(1, max(0, edge)), 4)
                               for edge in (x, y, x + width, y + height))
    return [left, top, round(right - left, 4), round(bottom - top, 4)] if right > left and bottom > top else None


def visible_box(obj):
    if not obj.get("hidden"):
        return clipped_box(obj.get("slide_bounds", obj.get("bounds", ())))
    return None


def source_media(catalog, object_id, *, with_context=False):
    values = [token["value"] for ref in catalog["objects"][object_id]["tokens"]
              if (token := catalog["tokens"][ref])["kind"] == "asset"]
    return values if with_context else [media_value(value) for value in values]


def media_value(media):
    return {key: media[key] for key in ("sha256", "mime", "crop")}


def scan_asset_path(assets, name):
    require(safe_path(name), f"Invalid scan asset path: {name}")
    path = assets / name
    require(path.resolve().is_relative_to(assets.resolve()) and path.is_file(),
            f"Missing scan asset or path outside scan assets: {name}")
    return path


def inventory_from_scan(catalog, manifest, assets):
    """Store inventory evidence without requiring production packs to ship every original."""
    require(not assets.is_symlink(), "Scan assets directory must not be a symbolic link")
    inventory, sizes = {}, {}
    for item in manifest["objects"]:
        identifier = item["id"]
        obj = catalog["objects"].get(identifier)
        require(obj and identifier not in inventory and item["page"] == obj["page"]
                and item["object"] == obj["object"], f"Unresolved or duplicate scan media object: {identifier}")
        expected = source_media(catalog, identifier)
        observed = [media_value(media) for media in item["media"]]
        require(all(value in observed for value in expected) and all(value in expected for value in observed)
                and item["status"] == ("exported" if expected else "no-embedded-image"),
                f"Scan manifest does not describe catalog media: {identifier}")
        rows = inventory[identifier] = []
        for media in item["media"]:
            name = media["file"]
            if name not in sizes:
                sizes[name] = scan_asset_path(assets, name).stat().st_size
            rows.append({**media, "bytes": sizes[name]})
    require(all(identifier in inventory or not source_media(catalog, identifier)
                for identifier in catalog["objects"]), "Scan manifest omits embedded source objects")
    return inventory


def pdf_inventory_matches(rows, tokens, recorded):
    for row in rows:
        suffix = Path(row["file"]).suffix.lower()
        if row["mime"] == "image/jpeg":
            if WEB_IMAGES.get(suffix) != row["mime"]:
                return False
        elif row["mime"] != "application/octet-stream" or suffix != ".bin":
            return False

    def context_key(media):
        return media["sha256"], media["mime"], media.get("needs_context")

    if any("needs_context" in token for token in tokens):
        return (all(type(token.get("needs_context")) is bool for token in tokens)
                and {context_key(token) for token in tokens} == {context_key(row) for row in rows})

    # Older PDF tokens lack context. An omitted JPEG can still count, but excluding it
    # requires the full original record or a fresh scan.
    registered = {context_key(media) for media in recorded}
    return all(row["mime"] != "image/jpeg" or not row.get("needs_context") or context_key(row) in registered
               for row in rows)


def rank_artwork(catalog, originals, kind, *, require_inventory=False):
    """Return unique Web originals and excluded sources; one occurrence per object and hash."""
    rescan = "Run python ppt-design-system/scripts/extract_review.py scan <source> --out <scan-dir> and scaffold again."
    has_inventory = require_inventory or "embedded_media" in catalog
    inventory = catalog.get("embedded_media")
    require(not has_inventory or isinstance(inventory, dict) and inventory.keys() <= catalog["objects"].keys(),
            f"Embedded inventory (element-catalog.json/embedded_media) must be indexed by catalog object. {rescan}")
    groups, skipped = {}, {}
    for identifier in catalog["objects"]:
        tokens = source_media(catalog, identifier, with_context=True)
        expected = [media_value(token) for token in tokens]
        recorded = originals.get(identifier, [])
        if has_inventory:
            rows = inventory.get(identifier, [])
            require(isinstance(rows, list) and all(
                isinstance(row, dict) and {"file", "sha256", "mime", "crop", "bytes"} <= row.keys()
                and isinstance(row["file"], str) and safe_path(row["file"])
                and type(row["bytes"]) is int and row["bytes"] >= 0
                and (kind != "pdf" or type(row.get("needs_context")) is bool) for row in rows),
                f"Embedded inventory must list valid media records: {identifier}. {rescan}")
            values = [media_value(media) for media in rows]
            inventory_originals = [{key: value for key, value in row.items() if key != "bytes"} for row in rows]
            require(all(value in values for value in expected) and all(value in expected for value in values)
                    and all(media in inventory_originals for media in recorded),
                    f"Embedded inventory does not match catalog or manifest: {identifier}. {rescan}")
        else:
            # Legacy PPTX catalogs retain MIME and source hashes even for originals omitted from the pack.
            values = [media_value(row) for row in recorded]
            rows = recorded + [media for media in expected if kind == "pptx"
                               and media not in values]
        require(kind != "pdf" or pdf_inventory_matches(rows, tokens, recorded),
                f"PDF media format or context does not match scan evidence: {identifier}. {rescan}")
        for media in rows:
            name, mime, fingerprint = media.get("file"), media["mime"], media["sha256"]
            web_format = WEB_IMAGES.get(Path(name).suffix.lower()) == mime if name else mime in WEB_IMAGES.values()
            if not web_format:
                reason = "unsupported-format"
            elif media.get("needs_context"):
                reason = "requires-source-context"
            else:
                reason = None
            bucket = skipped if reason else groups
            key = (fingerprint, reason)
            row = bucket.setdefault(key, {"id": f"asset-{fingerprint[:24]}", "sha256": fingerprint,
                                          "mime": mime, "bytes": media.get("bytes"), "file": name,
                                          "occurrences": {}, "reason": reason})
            row["occurrences"].setdefault(identifier, media)
    for row in [*groups.values(), *skipped.values()]:
        page_areas = defaultdict(float)
        for identifier in row["occurrences"]:
            obj = catalog["objects"][identifier]
            box = visible_box(obj)
            page_areas[obj["page"]] = max(page_areas[obj["page"]], box[2] * box[3] if box else 0)
        row.update(pages=sorted(page_areas), page_count=len(page_areas),
                   cover_area=page_areas.get(1, 0), max_area=max(page_areas.values()))
    key = lambda row: (-row["page_count"], -row["max_area"], row["id"])
    return sorted(groups.values(), key=key), sorted(skipped.values(), key=key)
