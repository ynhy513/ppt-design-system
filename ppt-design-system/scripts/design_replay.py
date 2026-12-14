"""Replay a reviewed visual system and an approved page plan into offline HTML."""

import argparse
from base64 import b64encode
from functools import cache
from hashlib import file_digest, sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from jsonschema import ValidationError, validate
from PIL import Image
from data_layers import parse_data, render_data

SCHEMA = Path(__file__).resolve().parents[1] / "references/design-system.schema.json"
FIELDS = {
    "box": ({"box", "fill"}, {"radius", "stroke", "weight", "rotation", "shape"}),
    "text": ({"box", "type", "ink", "align"}, {"slot", "value", "rotation", "underline_slot", "vertical_align"}),
    "image": ({"box", "fit", "position"}, {"slot", "asset", "radius", "rotation"}),
    "line": ({"points", "stroke", "weight"}, {"arrow"}),
    "curve": ({"points", "stroke", "weight"}, {"arrow"}),
    "motif": ({"box", "motif"}, {"paint", "bindings"}),
    "chart": ({"box", "slot", "type", "ink", "fill", "stroke", "weight", "palette", "chart_type"}, {"chart_finish"}),
    "table": ({"box", "slot", "type", "ink", "fill", "stroke", "weight", "header_fill"}, set()),
}
TOKEN_GROUPS = {
    "fill": "colors", "ink": "colors", "stroke": "colors", "type": "type",
    "radius": "radii", "weight": "strokes",
    "header_fill": "colors",
}
PAGE_FIELDS = {"id", "role", "pattern", "focus", "density", "weight", "slots"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reject_duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicates,
                      parse_constant=reject_constant)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def box_ok(box):
    x, y, w, h = box
    return w > 0 and h > 0 and x + w <= 100.001 and y + h <= 100.001


def opaque(color):
    return len(color) == 7 or color[-2:].upper() == "FF"


def data_stroke_message(layer, path):
    return (f"Unknown stroke token on {layer['id']} ({path}/stroke): got {layer['stroke']!r}; "
            "select a color token ID from tokens/colors and put the line width token in weight")


def evidence_region_message(key, region):
    return (f"Unassigned page or invalid region: {key} (evidence/{key}/region)={region!r}; "
            "use [x, y, width, height] with positive dimensions wholly inside the 0–100 source canvas")


IMAGE_FIELDS = {"position": "set two percentage coordinates [x, y] in 0–100",
                "fit": "set cover, contain or fill"}


def check_layers(layers, system, motif_slots=None, *, path="layers"):
    inside_motif = motif_slots is None
    ids, slots = set(), {}
    for index, layer in enumerate(layers):
        kind, identifier = layer["kind"], layer["id"]
        required, optional = FIELDS[kind]
        fields = layer.keys() - {"kind", "id"}
        if kind == "image":
            missing = [f"{path}/{index}/{field} missing; {hint}" for field, hint in IMAGE_FIELDS.items()
                       if field not in fields]
            require(not missing, f"Invalid fields for {identifier}: {', '.join(missing)}")
        require(required <= fields <= required | optional, f"Invalid fields for {identifier}")
        require(identifier not in ids, f"Duplicate layer: {identifier}")
        ids.add(identifier)
        if "box" in layer:
            require(box_ok(layer["box"]), f"Out-of-canvas layer: {identifier}")
        for field, group in TOKEN_GROUPS.items():
            if field in layer:
                if layer[field] not in system["tokens"][group]:
                    if field == "stroke" and kind in {"chart", "table"}:
                        raise ValueError(data_stroke_message(layer, f"{path}/{index}"))
                    raise ValueError(f"Unknown {field} token on {identifier}")
        colors = system["tokens"]["colors"]
        for field in ("ink", "header_fill"):
            if field in layer:
                require(opaque(colors[layer[field]]), f"Alpha is only allowed on fill/stroke: {identifier}/{field}")
        require(("stroke" in layer) == ("weight" in layer), f"Incomplete stroke on {identifier}")
        if kind == "curve":
            require(len(layer["points"]) == 4, f"Curve {identifier} needs four points")
        if kind == "text":
            require(("slot" in layer) != ("value" in layer), f"Supply text or a slot on {identifier}")
        if kind == "image":
            require(("slot" in layer) != ("asset" in layer), f"Supply a fixed asset or image slot on {identifier}")
            require(not inside_motif or "asset" in layer, f"Fixed asset required for image in motif: {identifier}")
            if "asset" in layer:
                require(layer["asset"] in system.get("fixed_assets", {}), f"Unknown fixed image on {identifier}")
        if kind in {"chart", "table"}:
            require(not inside_motif, f"Data layers are top-level only: {identifier}")
            require(all(name in system["tokens"]["colors"] for name in layer.get("palette", [])),
                    f"Unknown chart palette token on {identifier}")
            require(all(opaque(colors[name]) for name in layer.get("palette", [])),
                    f"Alpha is only allowed on fill/stroke: {identifier}/palette")
        if kind == "chart":
            require(layer.get("chart_finish", "flat") != "printed" or layer["chart_type"] == "bar",
                    f"Printed finish supports bar charts only: {identifier}")
        if "slot" in layer:
            name = layer["slot"]
            require(name not in slots, f"Unavailable or repeated slot: {name}")
            slots[name] = kind
        if "underline_slot" in layer:
            name = layer["underline_slot"]
            require(not inside_motif and "slot" in layer and name not in slots,
                    f"Unavailable or repeated underline slot: {name}")
            slots[name] = "text"
        if kind == "motif":
            name = layer["motif"]
            require(not inside_motif and name in motif_slots, f"Unknown or nested motif: {identifier}")
            bindings = layer.get("bindings", {})
            inner_slots = motif_slots[name]
            require(bindings.keys() == inner_slots.keys(), f"Motif slot bindings do not match on {identifier}")
            page_slots = set(bindings.values())
            require(len(page_slots) == len(bindings) and page_slots.isdisjoint(slots),
                    f"Repeated page slot on motif {identifier}")
            slots.update((page_slot, inner_slots[inner_slot]) for inner_slot, page_slot in bindings.items())
            colors = system["tokens"]["colors"]
            for key, value in layer.get("paint", {}).items():
                used = {part[field] for part in system["motifs"][name]
                        for field in ("fill", "ink", "stroke") if field in part}
                require(key in used and value in colors, f"Invalid motif color override: {key}")
                require(opaque(colors[value]) or all(part.get("ink") != key for part in system["motifs"][name]),
                        f"Alpha is only allowed on fill/stroke: {identifier}/ink")
    return ids, slots


def used_tokens(layers, system, paint=None):
    paint = paint or {}
    for layer in layers:
        for name in layer.get("palette", []):
            yield f"colors.{name}"
        for field, group in TOKEN_GROUPS.items():
            if field in layer:
                name = layer[field]
                yield f"{group}.{paint.get(name, name) if group == 'colors' else name}"
        if layer["kind"] == "motif":
            yield from used_tokens(system["motifs"][layer["motif"]], system, layer.get("paint"))


def page_layers(system, page):
    for layer in system["patterns"][page["pattern"]]["layers"]:
        if layer["kind"] != "motif":
            yield layer, (layer["id"],), layer.get("slot")
            continue
        bindings = layer.get("bindings", {})
        for part in system["motifs"][layer["motif"]]:
            yield part, (layer["id"], part["id"]), bindings.get(part.get("slot"))


def omittable_layer_slots(system, page):
    """Find top-level layers rendered solely from slots, including motif bindings."""
    by_layer = {}
    for _, address, slot in page_layers(system, page):
        by_layer.setdefault(address[0], []).append(slot)
    return {layer: slots for layer, slots in by_layer.items() if all(slot is not None for slot in slots)}


def check_system(system):
    try:
        validate(system, load(SCHEMA))
    except ValidationError as error:
        path = list(error.absolute_path)
        if len(path) >= 3 and path[0] == "evidence" and path[2] == "region":
            raise ValueError(evidence_region_message(path[1], system["evidence"][path[1]]["region"])) from None
        if len(path) >= 5 and path[0] == "patterns" and path[2] == "layers":
            layer = system["patterns"][path[1]]["layers"][path[3]]
            field = path[4]
            address = "/".join(map(str, path[:4]))
            if layer["kind"] in {"chart", "table"} and field == "stroke":
                raise ValueError(data_stroke_message(layer, address)) from None
            if layer["kind"] == "image" and field in IMAGE_FIELDS:
                raise ValueError(f"Invalid fields for {layer['id']}: {address}/{field}={layer[field]!r}; "
                                 f"{IMAGE_FIELDS[field]}") from None
        raise
    family = system["primary_family"]
    families, evidence, rules = (system[key] for key in ("families", "evidence", "rules"))
    require([name for name, item in families.items() if item["scope"] == "primary"] == [family],
            "Select exactly one primary family")
    assigned = [p for item in families.values() for p in item["pages"]]
    require(len(set(assigned)) == len(assigned), "A source page may be assigned to only one family")
    require(all(p <= system["source"]["pages"] for p in assigned), "Family page out of bounds")
    for key, item in evidence.items():
        require(item["page"] in assigned, f"Unassigned page or invalid region: {key} "
                f"(evidence/{key}/page)={item['page']}; use a family page from {sorted(assigned)}")
        require(box_ok(item["region"]), evidence_region_message(key, item["region"]))
    for name, item in families.items():
        if backdrop := item.get("backdrop"):
            reference = evidence.get(backdrop["evidence"])
            require(item["scope"] != "excluded" and reference is not None and reference["page"] in item["pages"],
                    f"Background must cite its own approved family: {name}")
    for key, rule in rules.items():
        require(all(ref in evidence for ref in rule["evidence"]), f"Missing evidence for rule {key}")
    fixed_assets = system.get("fixed_assets", {})
    require(not fixed_assets or system["source"]["kind"] in {"pptx", "pdf"}, "Fixed images require a PPTX or PDF source")
    for key, asset in fixed_assets.items():
        evidence_id = asset["evidence"]
        ref = evidence.get(evidence_id)
        if system["source"]["kind"] == "pptx":
            if not ref or len(ref.get("objects", [])) != 1:
                record = ref or {}
                raise ValueError(
                    f"Fixed image requires one source object: {key} (fixed_assets/{key}/evidence"
                    f" -> evidence/{evidence_id}{' (missing)' if ref is None else ''}), "
                    f"objects={record.get('objects', 'missing')}, catalog_refs={record.get('catalog_refs', 'missing')}. "
                    "Keep the scaffold source-p*-o* evidence for one source image object. Cite text separately."
                )
        else:
            require(ref and ref.get("catalog_refs") and "source_sha256" not in asset,
                    f"Fixed PDF image requires catalog evidence: {key}")
    token_keys = {f"{group}.{name}" for group, items in system["tokens"].items() for name in items}
    rule_keys = system["token_rules"].keys()
    if rule_keys != token_keys:
        raise ValueError(f"Every token needs exactly one provenance rule: missing token_rules keys={sorted(token_keys - rule_keys)}, "
                         f"extra keys={sorted(rule_keys - token_keys)}")
    for name, rule in system["token_rules"].items():
        require(rule in rules, f"Unknown token rule on {name}")
    motif_slots = {name: check_layers(layers, system, path=f"motifs/{name}")[1]
                   for name, layers in system["motifs"].items()}
    contracts = {}
    allowed = {page for item in families.values() if item["scope"] != "excluded" for page in item["pages"]}
    for key, pattern in system["patterns"].items():
        name = pattern["family"]
        require(name in families and families[name]["scope"] != "excluded", f"Disallowed family on {key}")
        require(pattern["background"] in system["tokens"]["colors"], f"Unknown background on {key}")
        require(opaque(system["tokens"]["colors"][pattern["background"]]), f"Background must be opaque: {key}")
        require(all(ref in rules for ref in pattern["rules"]), f"Unknown rule on {key}")
        contracts[key] = check_layers(pattern["layers"], system, motif_slots, path=f"patterns/{key}/layers")
        if requirements := pattern.get("required_fixed_assets"):
            layers = {layer["id"]: layer for layer in pattern["layers"]}
            for layer_id, requirement in requirements.items():
                layer = layers.get(layer_id, {})
                expected = requirement["asset"]
                purpose = requirement["purpose"]
                require(purpose.strip(), f"Required fixed asset needs a purpose: {key}/{layer_id}")
                require(layer.get("kind") == "image" and layer.get("asset") == expected,
                        f"Required fixed asset missing or replaced: {key}/{layer_id} ({expected}) — {purpose}")
        token_names = {f'colors.{pattern["background"]}', *used_tokens(pattern["layers"], system)}
        rule_ids = {*pattern["rules"], *(system["token_rules"][name] for name in token_names)}
        pages = {evidence[ev]["page"] for ref in rule_ids for ev in rules[ref]["evidence"]}
        require(pages.intersection(families[name]["pages"]), f"No same-family evidence on {key}")
        require(pages <= allowed, f"Excluded source evidence used on {key}")
        for layer, address, _ in page_layers(system, {"pattern": key}):
            if layer["kind"] == "image" and "asset" in layer:
                ref = evidence[fixed_assets[layer["asset"]]["evidence"]]
                require(ref["page"] in families[name]["pages"],
                        f"Fixed image uses a different source family: {'/'.join(address)}")
    for name, steps in system.get("sequences", {}).items():
        for step in steps:
            require(all(pattern in contracts and step["focus"] in contracts[pattern][0]
                        for pattern in step["patterns"]), f"Invalid pattern or focus in sequence {name}")
            require(len({system["patterns"][p]["role"] for p in step["patterns"]}) == 1,
                    f"Sequence variants must serve the same role: {name}")
    return contracts


def check_source(system, source, *, source_sha256=None):
    kind = system["source"]["kind"]
    fingerprint = source_sha256 if source_sha256 is not None else digest(source)
    require(fingerprint == system["source"]["sha256"], "Source SHA-256 does not match")
    if kind == "pptx":
        from pptx_source import load_source, source_shape
        from style_catalog import embedded_images

        deck, _ = load_source(source)
        count = len(deck.slides)
        for item in system["evidence"].values():
            for obj in item.get("objects", []):
                source_shape(deck, item["page"], obj)
        for key, asset in system.get("fixed_assets", {}).items():
            ref = system["evidence"][asset["evidence"]]
            obj = source_shape(deck, ref["page"], ref["objects"][0])
            expected = asset.get("source_sha256", asset["sha256"])
            require(any(sha256(part.blob).hexdigest() == expected for _, part, _ in embedded_images(obj)),
                    f"Fixed image does not match its source object: {key}")
    elif kind == "pdf":
        import pdfplumber
        with pdfplumber.open(source) as pdf:
            count = len(pdf.pages)
    else:
        count = 1
    require(count == system["source"]["pages"], "Source page count does not match")


def check_plan(plan, system, contracts, *, partial=False):
    require(isinstance(plan, dict) and {"version", "pages"} <= plan.keys() <= {"version", "pages", "sequence"}
            and type(plan["version"]) is int
            and plan["version"] == 1, "Invalid plan version or fields")
    pages = plan["pages"]
    require(isinstance(pages, list) and 1 <= len(pages) <= 120, "Expected 1–120 pages")
    sequences = system.get("sequences", {})
    require(not sequences or "sequence" in plan, "This design system requires an approved sequence")
    seen = set()
    for page in pages:
        require(isinstance(page, dict) and page.keys() == PAGE_FIELDS, "Invalid page fields")
        identifier = page["id"]
        require(isinstance(identifier, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,49}", identifier)
                and identifier not in seen, "Invalid or repeated page ID")
        seen.add(identifier)
        pattern = page["pattern"]
        require(isinstance(pattern, str) and pattern in contracts, f"Unapproved pattern on {identifier}")
        require(page["role"] == system["patterns"][pattern]["role"], f"Wrong layout role on {identifier}")
        ids, slots = contracts[pattern]
        require(isinstance(page["focus"], str) and page["focus"] in ids, f"Unknown focus on {identifier}")
        for key in ("density", "weight"):
            require(page[key] in ("low", "medium", "high"), f"Invalid {key} on {identifier}")
        require(isinstance(page["slots"], dict) and page["slots"].keys() == slots.keys(), f"Slot mismatch on {identifier}")
        underlines = {layer["underline_slot"]: layer for layer in system["patterns"][pattern]["layers"]
                      if "underline_slot" in layer}
        for name, value in page["slots"].items():
            require(isinstance(value, str) and (value == "" or 0 < len(value.strip()) <= 600),
                    f"Invalid slot {name} on {identifier}")
            if value == "":
                continue
            if slots[name] in {"chart", "table"}:
                data = parse_data(value, slots[name])
                layer = next(x for x in system["patterns"][pattern]["layers"] if x.get("slot") == name)
                if slots[name] == "chart":
                    require(len(layer["palette"]) >= len(data["series"]), f"Insufficient series colors on {identifier}")
                    require(layer["chart_type"] != "line" or len(data["categories"]) >= 2,
                            f"Line chart needs two categories on {identifier}")
        for name, layer in underlines.items():
            fragment = page["slots"][name]
            if not fragment:
                continue
            value = page["slots"][layer["slot"]]
            start = value.find(fragment)
            require(fragment == fragment.strip() and start >= 0 and value.find(fragment, start + 1) < 0,
                    f"Underline must match one exact phrase on {identifier}/{layer['id']}")
    if "sequence" in plan and not partial:
        name = plan["sequence"]
        require(isinstance(name, str) and name in sequences, "Unknown sequence")
        steps = sequences[name]
        require(len(steps) == len(pages), f"Unexpected page count for sequence {name}")
        for page, step in zip(pages, steps):
            require(page["pattern"] in step["patterns"] and all(page[k] == step[k]
                    for k in ("focus", "density", "weight")), f"Sequence drift on {page['id']}")
    return pages


def source_media(source):
    with ZipFile(source) as package:
        hashes = set()
        for item in package.infolist():
            if item.filename.startswith("ppt/media/") and not item.is_dir():
                with package.open(item) as stream:
                    hashes.add(file_digest(stream, "sha256").hexdigest())
        return hashes


def make_renderer(system, assets, original_media, *, asset_resolver=None, editable=False):
    tokens = system["tokens"]
    colors = tokens["colors"]
    asset_hashes = {}

    @cache
    def asset(name, expected_sha256=None, *, backdrop=False):
        require(assets is not None, f"Raster asset requires --assets: {name}")
        path = (assets / name).resolve()
        require(not Path(name).is_absolute() and path.is_relative_to(assets.resolve()) and path.is_file(),
                f"Image must resolve to a local file under --assets: {name}")
        require(path.stat().st_size <= 12 * 1024**2, f"Image exceeds 12 MiB: {name}")
        data = path.read_bytes()
        fingerprint = sha256(data).hexdigest()
        if expected_sha256 is None:
            require(fingerprint not in original_media, f"Original source media is present in the swap test: {name}")
        else:
            label = "background" if backdrop else "image"
            require(fingerprint == expected_sha256, f"Approved {label} SHA-256 does not match: {name}")
        if expected_sha256 and not backdrop and path.suffix.lower() == ".svg":
            mime = "image/svg+xml"
        else:
            with Image.open(BytesIO(data)) as im:
                require(im.format in {"PNG", "JPEG", "WEBP"} and im.width * im.height <= 16_000_000
                        and not getattr(im, "is_animated", False), f"Unsupported raster asset: {name}")
                if backdrop:
                    require(im.width * 9 == im.height * 16, f"Background must fill the 16:9 canvas: {name}")
                mime = Image.MIME[im.format]
                im.verify()
        asset_hashes[name] = fingerprint
        return f"data:{mime};base64,{b64encode(data).decode()}"

    image_url = asset_resolver or asset

    def draw(layer, slots, prefix, paint=None):
        paint = paint or {}
        kind, identifier = layer["kind"], layer["id"]
        empty = "slot" in layer and slots[layer["slot"]] == ""
        if empty and not editable:
            return ""
        attr = f'data-layer="{identifier}"'
        if empty:
            attr += " hidden"
        color = lambda field: colors[paint.get(layer[field], layer[field])]
        radius = f'{tokens["radii"][layer["radius"]]}cqw' if "radius" in layer else "0"
        if kind in {"line", "curve"}:
            stroke = color("stroke")
            marker = f"{prefix}-{identifier}-arrow"
            tip = (f'<defs><marker id="{marker}" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
                   f'<path d="M0 0 L6 3 L0 6Z" fill="{stroke}"/></marker></defs>') if layer.get("arrow") else ""
            end = f' marker-end="url(#{marker})"' if tip else ""
            stroke_attrs = (f'fill="none" stroke="{stroke}" stroke-linecap="round" vector-effect="non-scaling-stroke" '
                            f'stroke-width="{tokens["strokes"][layer["weight"]]}"{end}')
            if kind == "line" and len(layer["points"]) == 2:
                # Percentage endpoints follow the container without stretching the arrowhead in a viewBox.
                (x1, y1), (x2, y2) = layer["points"]
                vector = f'<line x1="{x1:g}%" y1="{y1:g}%" x2="{x2:g}%" y2="{y2:g}%" {stroke_attrs}/>'
                return f'<svg class="vector" {attr} aria-hidden="true">{tip}{vector}</svg>'
            points = [f"{x * 16:g},{y * 9:g}" for x, y in layer["points"]]
            path = f"M{points[0]} {'C' if kind == 'curve' else 'L'}{' '.join(points[1:])}"
            return (f'<svg class="vector" {attr} viewBox="0 0 1600 900" preserveAspectRatio="none" aria-hidden="true">'
                    f'{tip}<path d="{path}" {stroke_attrs}/></svg>')
        x, y, w, h = layer["box"]
        pos = f"left:{x}%;top:{y}%;width:{w}%;height:{h}%"
        if rotation := layer.get("rotation"):
            pos += f";transform:rotate({rotation}deg)"
        if kind == "box":
            shape = layer.get("shape", "rect")
            radius_value = tokens["radii"][layer["radius"]] if "radius" in layer else 0
            if shape == "ellipse":
                radius = "50%"
            border = (f'border:{tokens["strokes"][layer["weight"]] / 16:g}cqw solid {color("stroke")};'
                      if "stroke" in layer else "")
            return (f'<div {attr} data-shape="{shape}" data-radius-cqw="{radius_value:g}" '
                    f'style="{pos};background:{color("fill")};border-radius:{radius};{border}"></div>')
        if kind == "text":
            t = tokens["type"][layer["type"]]
            value = slots[layer["slot"]] if "slot" in layer else layer["value"]
            content = escape(value)
            phrase = slots[layer["underline_slot"]] if "underline_slot" in layer else ""
            if phrase:
                before, phrase, after = value.partition(phrase)
                content = (f'{escape(before)}<u style="text-underline-offset:.12em;'
                           f'text-decoration-thickness:.052em">{escape(phrase)}</u>{escape(after)}')
            slant = "italic " if t.get("italic") else ""
            style = (f'{pos};font:{slant}{t["weight"]} {t["size"]}cqw/{t["leading"]} {t["font"]};'
                     f'color:{color("ink")};text-align:{layer["align"]};'
                     f'align-items:{ {"top": "flex-start", "middle": "center", "bottom": "flex-end"}[layer.get("vertical_align", "middle")]}')
            if "tracking" in t:
                style += f';letter-spacing:{t["tracking"]}em'
            return f'<div class="text" {attr} style="{style}"><span>{content}</span></div>'
        if kind == "image":
            image_x, image_y = layer["position"]
            if empty:
                url = ""
            elif "asset" in layer:
                fixed = system["fixed_assets"][layer["asset"]]
                url = image_url(fixed["file"], fixed["sha256"])
            else:
                url = image_url(slots[layer["slot"]])
            src = f' src="{url}"' if url else ""
            return (f'<img {attr}{src} alt="" style="{pos};object-fit:{layer["fit"]};'
                    f'object-position:{image_x}% {image_y}%;border-radius:{radius}">')
        if kind in {"chart", "table"}:
            return render_data(layer, system, slots[layer["slot"]])
        bindings = layer.get("bindings", {})
        component_slots = {inner: slots[outer] for inner, outer in bindings.items()}
        if bindings:
            # Bound text uses the slide's typography while the motif region controls its geometry.
            pos += ";container-type:normal"
        body = "".join(draw(part, component_slots, f"{prefix}-{identifier}", layer.get("paint"))
                       for part in system["motifs"][layer["motif"]])
        if not body:
            return ""
        return f'<div class="motif" {attr} data-motif="{layer["motif"]}" style="{pos}">{body}</div>'

    return draw, asset, asset_hashes


def font_styles(assets=None, *, reader=None):
    """Embed only explicitly registered, licensed and fingerprinted local font assets."""
    if reader is None:
        if assets is None or not (assets / "assets-manifest.json").is_file():
            return ""
        def reader(name):
            path = (assets / name).resolve()
            require(not Path(name).is_absolute() and path.is_relative_to(assets.resolve()) and path.is_file(),
                    "Font assets must stay under --assets")
            require(path.stat().st_size <= 12 * 1024**2, "Font asset exceeds 12 MiB")
            return path.read_bytes()
    from urllib.parse import urlsplit
    from pathlib import PurePosixPath
    faces = json.loads(reader("assets-manifest.json")).get("font_faces", [])
    require(isinstance(faces, list), "font_faces must be an array")
    css, seen = [], set()
    def read(name, fingerprint):
        require(isinstance(name, str) and not PurePosixPath(name).is_absolute()
                and ".." not in PurePosixPath(name).parts and "\\" not in name,
                "Font assets must stay under --assets")
        data = reader(name)
        require(len(data) <= 12 * 1024**2 and sha256(data).hexdigest() == fingerprint,
                f"Font asset SHA-256 or size mismatch: {name}")
        return data
    for face in faces:
        require(isinstance(face, dict) and face.keys() == {"family", "file", "sha256", "weight", "style",
                "license", "license_file", "license_sha256", "source_url", "distribution_basis"},
                "Font face needs file/hash, style, source and redistribution license evidence")
        require(isinstance(face["family"], str) and re.fullmatch(r"[\w -]{1,150}", face["family"])
                and type(face["weight"]) is int and 100 <= face["weight"] <= 900
                and face["style"] in {"normal", "italic"}, "Invalid font family or style")
        key = (face["family"], face["weight"], face["style"])
        require(key not in seen, "Duplicate font face")
        seen.add(key)
        require(all(isinstance(face[k], str) and face[k].strip() for k in
                    ("license", "license_file", "source_url", "distribution_basis"))
                and urlsplit(face["source_url"]).scheme == "https" and urlsplit(face["source_url"]).hostname,
                "Font face requires source and redistribution evidence")
        license_data = read(face["license_file"], face["license_sha256"])
        data = read(face["file"], face["sha256"])
        formats = {b"\x00\x01\x00\x00": ("ttf", "truetype"), b"OTTO": ("otf", "opentype"),
                   b"wOFF": ("woff", "woff"), b"wOF2": ("woff2", "woff2")}
        require(data[:4] in formats, "Unsupported font file")
        mime, format_name = formats[data[:4]]
        css.append(f'/* Font license notices, exact UTF-8 file bytes in base64: {b64encode(license_data).decode()} */')
        css.append(f'@font-face{{font-family:{json.dumps(face["family"], ensure_ascii=False)};'
                   f'font-weight:{face["weight"]};font-style:{face["style"]};'
                   f'src:url(data:font/{mime};base64,{b64encode(data).decode()}) format("{format_name}")}}')
    return "\n".join(css)


def render(system, pages, draw, asset, boxes=None, fonts=""):
    cards = []
    for page in pages:
        pattern = system["patterns"][page["pattern"]]
        changes = (boxes or {}).get(page["id"], {})
        layers = "".join(draw({**layer, "box": changes[layer["id"]]} if layer["id"] in changes else layer,
                              page["slots"], page["id"]) for layer in pattern["layers"])
        surface = system["tokens"]["colors"][pattern["background"]]
        backdrop = system["families"][pattern["family"]].get("backdrop")
        background = ""
        if backdrop:
            url = asset(backdrop["file"], backdrop["sha256"], backdrop=True)
            background = f'<img class="backdrop" src="{url}" alt="">'
        cards.append(f'<article id="{page["id"]}" data-pattern="{page["pattern"]}" data-focus="{page["focus"]}"'
                     f' style="background:{surface}">{background}{layers}</article>')
    return ("""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Design system replay</title><style>
*{box-sizing:border-box}body{margin:0;background:#e9e7e7}
article{position:relative;container-type:inline-size;width:min(100%,1200px);aspect-ratio:16/9;margin:18px auto;overflow:hidden}
[data-layer]{position:absolute;display:block}[data-layer][hidden]{display:none!important}.vector{inset:0;width:100%;height:100%}
.backdrop{position:absolute;inset:0;width:100%;height:100%;display:block}
.text{display:flex;align-items:center}.text span{display:block;width:100%;white-space:pre-wrap;overflow-wrap:anywhere}
.motif{container-type:inline-size}
.data-table th{font-weight:700}.data-table td,.data-table th{overflow-wrap:anywhere;text-align:left}
.data-alternative{position:absolute!important;inline-size:1px!important;block-size:1px!important;clip-path:inset(50%);overflow:hidden}
@media print{article{margin:0;width:100%;break-after:page}}
""" + fonts + "</style><main>" + "\n".join(cards) + "</main></html>\n")


def style_guide(system):
    labels = {"primary": "主风格", "support": "辅助", "excluded": "排除"}
    kinds = {"measured": "实测", "observed": "观察", "inferred": "归纳", "extended": "延展"}
    result = ["# STYLE.md", "", f"主风格 `{system['primary_family']}` · 原稿 {system['source']['pages']} 页",
              "", "## 风格范围", ""]
    for name, family in system["families"].items():
        pages = "、".join(map(str, family["pages"]))
        result.append(f"- **{name}** · {labels[family['scope']]} · 第 {pages} 页。{family['reason']}")
        if backdrop := family.get("backdrop"):
            reference = system["evidence"][backdrop["evidence"]]
            result.append(f"  - 固定背景来自第 {reference['page']} 页 · `{backdrop['evidence']}`。{reference['finding']}")
    result.extend(["", "## 设计规则", ""])
    for name, rule in system["rules"].items():
        result.append(f"- **{name}** · {kinds[rule['kind']]} · {rule['policy']}。{rule['statement']}")
        for key in rule["evidence"]:
            evidence = system["evidence"][key]
            objects = "，对象 " + "、".join(map(str, evidence["objects"])) if evidence.get("objects") else ""
            result.append(f"  - 第 {evidence['page']} 页{objects} · `{key}`。{evidence['finding']}")
    result.extend(["", "## 可用版式", ""])
    for name, pattern in system["patterns"].items():
        rules = "、".join(pattern["rules"])
        result.append(f"- **{name}** · {pattern['role']}。{pattern['reason']} 规则 {rules}。")
    result.extend(["", "具体色值、字阶、形状、槽位和共享图形以配套的设计包为准。"])
    return "\n".join(result) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--source", type=Path, help="Verify the original file and evidence addresses")
    parser.add_argument("--assets", type=Path, help="Root for replacement raster assets")
    args = parser.parse_args()
    try:
        baseline = args.system.is_dir() and args.plan is None
        if baseline:
            directory = args.system
            args.system = directory / "design-system.draft.json"
            args.plan = directory / "baseline-plan.json"
            args.assets = args.assets or directory / "assets"
        require(args.plan is not None, "Supply a page plan or a scaffold directory")
        system, plan = load(args.system), load(args.plan)
        contracts = check_system(system)
        if baseline:
            from compile_story import check_grammar
            check_grammar(system, load(directory / "element-catalog.json"), load(directory / "style-grammar.draft.json"), contracts)
        pages = check_plan(plan, system, contracts)
        if args.source:
            check_source(system, args.source)
        original_media = (source_media(args.source)
                          if args.source and system["source"]["kind"] == "pptx" else set())
        draw, asset, assets = make_renderer(system, args.assets, original_media)
        html = render(system, pages, draw, asset, fonts=font_styles(args.assets))
        used_families = {system["patterns"][page["pattern"]]["family"] for page in pages}
        backdrops = {name: item["backdrop"] for name, item in system["families"].items()
                     if name in used_families and "backdrop" in item}
        fixed_assets = system.get("fixed_assets", {})
        page_receipts = []
        for page in pages:
            entry = {k: page[k] for k in ("id", "role", "pattern", "focus", "density", "weight")}
            requirements = system["patterns"][page["pattern"]].get("required_fixed_assets")
            if requirements:
                entry["required_fixed_assets"] = []
                for layer, requirement in requirements.items():
                    asset_record = fixed_assets[requirement["asset"]]
                    entry["required_fixed_assets"].append({
                        "layer": layer, **requirement, "evidence": asset_record["evidence"], "sha256": asset_record["sha256"],
                    })
            page_receipts.append(entry)
        receipt = {
            "system_sha256": digest(args.system), "plan_sha256": digest(args.plan),
            "renderer_sha256": digest(Path(__file__)), "html_sha256": sha256(html.encode()).hexdigest(),
            "source_addresses_verified": args.source is not None,
            "pptx_exact_media_guard": bool(args.source and system["source"]["kind"] == "pptx"),
            "asset_sha256": assets, "sequence": plan.get("sequence"),
            "source_backdrops": backdrops,
            "source_fixed_assets": {key: item for key, item in fixed_assets.items()
                                    if item["file"] in assets},
            "pages": page_receipts,
        }
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "replay.html").write_text(html, encoding="utf-8")
        (args.out / "STYLE.md").write_text(style_guide(system), encoding="utf-8")
        (args.out / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")
        from visual_previews import verify_html_delivery
        if baseline:
            receipt["status"] = "draft"
        receipt["html_layout_verification"] = verify_html_delivery(args.out)
        (args.out / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        require(receipt["html_layout_verification"]["status"] == "passed",
                f"Browser verification failed. See {args.out / 'replay-audit.json'}")
    except (ValueError, ValidationError, OSError) as exc:
        parser.exit(2, f"Replay rejected: {exc}\n")


if __name__ == "__main__":
    main()
