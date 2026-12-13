"""Tokenize the native visual objects in a local PPTX, without reading their copy into the catalog."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from lxml import etree
from pptx.enum.shapes import MSO_SHAPE_TYPE

from pptx_source import background, bounds, load_source, placeholder_type, text_style, theme_for


def local(node):
    return etree.QName(node).localname


def paint(node):
    return {"mode": local(node), "attributes": dict(node.attrib),
            "settings": [{"mode": local(part), "attributes": dict(part.attrib)}
                         for part in node.iterdescendants()]}


def embedded_images(shape):
    relation_ids = shape._element.xpath(
        "./p:blipFill//a:blip/@r:embed | ./p:spPr/a:blipFill//a:blip/@r:embed | "
        "./p:blipFill//*[local-name()='svgBlip']/@r:embed | "
        "./p:spPr/a:blipFill//*[local-name()='svgBlip']/@r:embed"
    )
    crops = shape._element.xpath("./p:blipFill/a:srcRect | ./p:spPr/a:blipFill/a:srcRect")
    crop = dict(crops[0].attrib) if crops else {}
    for relation_id in dict.fromkeys(relation_ids):
        relation = shape.part.rels.get(relation_id)
        if relation and not relation.is_external and relation.reltype.endswith(("/image", "/hdphoto")):
            yield relation_id, relation.target_part, crop


def catalog(source, *, asset_objects=None, assets_out=None):
    deck, fingerprint = load_source(source)
    tokens, objects, surfaces, selected = {}, {}, {}, {}

    def token(kind, value):
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        identifier = f"{kind}-{sha256(encoded).hexdigest()[:16]}"
        tokens[identifier] = {"kind": kind, "value": value}
        return identifier

    def collect(shapes, page, theme, layout_by_index, master, parent=None, transform=None):
        for index, shape in enumerate(shapes):
            identifier = f"p{page}-o{shape.shape_id}"
            frame = bounds(shape, deck.slide_width, deck.slide_height)
            references = []
            props = shape._element.xpath("./p:spPr | ./p:grpSpPr")
            if props:
                geometry = props[0].xpath("./a:prstGeom | ./a:custGeom")
                if geometry:
                    node = geometry[0]
                    value = {"preset": node.get("prst", "custom"),
                             "adjustments": {g.get("name"): g.get("fmla") for g in node.xpath("./a:avLst/a:gd")}}
                    if local(node) == "custGeom":
                        value["geometry_sha256"] = sha256(etree.tostring(node, method="c14n", exclusive=True)).hexdigest()
                    references.append(token("geometry", value))
                for node in props[0].xpath("./a:solidFill | ./a:gradFill | ./a:blipFill | ./a:pattFill | ./a:noFill | ./a:ln | ./a:effectLst | ./a:effectDag"):
                    # A color transform or gradient stop is part of the paint, not a new asset.
                    kind = {"ln": "stroke", "effectLst": "effect", "effectDag": "effect"}.get(local(node), "fill")
                    references.append(token(kind, paint(node)))
            for node in shape._element.xpath("./p:spPr//a:srgbClr | ./p:spPr//a:schemeClr | ./p:txBody//a:srgbClr | ./p:txBody//a:schemeClr"):
                raw = node.get("val")
                color = theme[0].get(theme[1].get(raw, raw)) if local(node) == "schemeClr" else raw
                if color:
                    references.append(token("color", color))
            if shape.has_text_frame:
                style = text_style(shape, theme, deck)
                references.append(token("type", {k: v for k, v in style.items() if k != "insets"}))
                references.append(token("insets", style["insets"]))
                if shape.is_placeholder:
                    for value in placeholder_type(shape, layout_by_index, master, theme):
                        references.append(token("placeholder-type", value))
                for node in shape._element.xpath("./p:txBody//a:rPr | ./p:txBody//a:defRPr"):
                    value = {"attributes": dict(node.attrib),
                             "fonts": {local(part): part.get("typeface")
                                       for part in node.xpath("./a:latin | ./a:ea | ./a:cs")}}
                    if value["attributes"] or value["fonts"]:
                        references.append(token("type-detail", value))
            for rel_id, part, crop in embedded_images(shape):
                fingerprint = sha256(part.blob).hexdigest()
                references.append(token("asset", {"sha256": fingerprint,
                                                   "mime": part.content_type, "crop": crop}))
                if assets_out is not None and (asset_objects is None or identifier in asset_objects):
                    media = {
                        "relationship": rel_id,
                        "part": str(part.partname),
                        "mime": part.content_type,
                        "sha256": fingerprint,
                        "crop": crop,
                    }
                    selected.setdefault(identifier, []).append((media, part.blob))
            objects[identifier] = {
                "page": page, "object": shape.shape_id, "parent": parent, "layer": index,
                "kind": shape.shape_type.name if shape.shape_type is not None else "UNKNOWN",
                "bounds": frame, "rotation": shape.rotation, "tokens": list(dict.fromkeys(references)),
            }
            hidden = shape._element.xpath("./*/p:cNvPr/@hidden")
            if hidden in (["1"], ["true"]) or (parent and objects[parent].get("hidden")):
                objects[identifier]["hidden"] = True
            if shape.has_text_frame:
                objects[identifier]["has_text"] = bool(shape.text.strip())
            if transform:
                dx, dy, sx, sy = transform
                x, y, w, h = frame
                objects[identifier]["slide_bounds"] = [dx + x * sx, dy + y * sy, w * sx, h * sy]
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                next_transform = transform
                xfrm = shape._element.grpSpPr.xfrm
                if xfrm is not None and xfrm.chOff is not None and xfrm.chExt is not None:
                    dx, dy, sx, sy = transform or (0, 0, 1, 1)
                    x, y, _, _ = frame
                    gx = shape.width / xfrm.chExt.cx if xfrm.chExt.cx else 1
                    gy = shape.height / xfrm.chExt.cy if xfrm.chExt.cy else 1
                    next_transform = (dx + sx * (x - gx * xfrm.chOff.x / deck.slide_width),
                                      dy + sy * (y - gy * xfrm.chOff.y / deck.slide_height), sx * gx, sy * gy)
                collect(shape.shapes, page, theme, layout_by_index, master, identifier, next_transform)

    for page, slide in enumerate(deck.slides, 1):
        theme = theme_for(slide)
        color, origin = background(slide, theme)
        native_backgrounds = {}
        for scope, owner in (("slide", slide), ("layout", slide.slide_layout),
                             ("master", slide.slide_layout.slide_master)):
            backgrounds = owner._element.xpath("./p:cSld/p:bg/*")
            if backgrounds:
                native_backgrounds[scope] = token("fill", paint(backgrounds[0]))
        surfaces[f"p{page}"] = {
            "background_color": token("color", color), "origin": origin,
            "native_backgrounds": native_backgrounds,
            "palette": {name: token("color", value) for name, value in theme[0].items()},
            "theme_fonts": {name: token("typeface", value) for name, value in theme[2].items() if value},
        }
        layout = slide.slide_layout
        collect(slide.shapes, page, theme,
                {shape.placeholder_format.idx: shape for shape in layout.placeholders}, layout.slide_master)
    if assets_out is not None:
        requested = selected if asset_objects is None else asset_objects
        export_assets(fingerprint, objects, requested, selected, assets_out)
    return {"version": 1, "source_sha256": fingerprint, "pages": len(deck.slides),
            "objects": objects, "tokens": tokens, "surfaces": surfaces, "slide_width_pt": deck.slide_width.pt}


def export_assets(fingerprint, objects, requested, selected, destination):
    missing = [identifier for identifier in requested if identifier not in objects]
    if missing:
        raise ValueError("Unknown source objects: " + ", ".join(missing))

    records = []
    files = {}
    for identifier in requested:
        obj = objects[identifier]
        media_items = []
        for media, data in selected.get(identifier, []):
            extension = Path(media["part"]).suffix.lower()
            if not extension[1:].isalnum():
                extension = ".bin"
            filename = files.setdefault(media["sha256"], (media["sha256"] + extension, data))[0]
            media_items.append({**media, "file": filename})
        records.append({
            "id": identifier,
            "page": obj["page"],
            "object": obj["object"],
            "parent": obj["parent"],
            "kind": obj["kind"],
            "bounds": obj["bounds"],
            "rotation": obj["rotation"],
            "status": "exported" if media_items else "no-embedded-image",
            "media": media_items,
        })

    destination.mkdir(parents=True, exist_ok=False)
    for filename, data in files.values():
        (destination / filename).write_bytes(data)
    manifest = {"version": 1, "source_sha256": fingerprint, "objects": records}
    (destination / "assets-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--assets-out", type=Path, help="New directory for selected native media")
    parser.add_argument("--asset-object", action="append", help="Export an object ID from the catalog, such as p4-o23")
    args = parser.parse_args()
    if bool(args.asset_object) != bool(args.assets_out):
        parser.error("--assets-out and at least one --asset-object are required together")
    if args.out.exists():
        parser.error(f"Catalog already exists: {args.out}")
    try:
        requested = dict.fromkeys(args.asset_object) if args.asset_object else None
        result = catalog(args.source, asset_objects=requested, assets_out=args.assets_out)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Catalog rejected: {error}\n")
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
