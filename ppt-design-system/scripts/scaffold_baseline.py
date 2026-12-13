"""Populate an editable replay baseline from measured page objects."""
from collections import Counter
import re


def color_key(value):
    hex_value = str(value).lstrip("#").lower()
    if re.fullmatch(r"[0-9a-f]{6}", hex_value):
        return "draft-" + hex_value


def base_tokens(catalog, patterns):
    tokens = catalog["tokens"]
    counts = Counter(ref for obj in catalog["objects"].values() for ref in obj["tokens"])
    # Reserve representative backgrounds and fallback inks before filling the eight-color palette.
    paper, ink = color_key("ffffff"), color_key("000000")
    keys = [paper, ink]
    for pattern in patterns:
        page = pattern.rsplit("-", 1)[1]
        ref = catalog.get("surfaces", {}).get("p" + page, {}).get("background_color")
        keys.append(color_key(tokens.get(ref, {}).get("value")))
    for ref, _ in counts.most_common():
        if tokens[ref]["kind"] == "color":
            keys.append(color_key(tokens[ref]["value"]))
    colors = {key: "#" + key[6:].upper() for key in list(dict.fromkeys(k for k in keys if k))[:8]}
    styles = Counter()
    for ref, freq in counts.items():
        if tokens[ref]["kind"] != "type":
            continue
        value = tokens[ref]["value"]
        value = value.get("resolved_type", value)
        if value.get("pt"):
            font = value.get("font") or "sans-serif"
            styles[(value["pt"], font if re.fullmatch(r"[\w ,_-]{1,150}", font) else "sans-serif")] += freq
    common = sorted((pair for pair, _ in styles.most_common(4)), reverse=True)
    types = {}
    width = catalog.get("slide_width_pt", 960)
    for i, (label, default) in enumerate(zip(("title", "subtitle", "body", "caption"), (4, 3, 2, 1.4))):
        pt, font = common[round(i * (len(common) - 1) / 3)] if common else (default * width / 100, "sans-serif")
        types["draft-" + label] = dict(font=font, size=round(max(.6, min(18, 100 * pt / width)), 3),
                                       leading=1.1, weight=400)
    return dict(colors=colors, type=types, radii={}, strokes={}), paper, ink


def complete_baseline(system, catalog):
    tokens, paper, ink = base_tokens(catalog, system["patterns"])
    family, rule = "draft-primary", "draft-source"
    system.update(primary_family=family, families={family: {
        "scope": "primary", "pages": list(range(1, catalog["pages"] + 1)),
        "reason": "Draft grouping for source-page preview."}}, tokens=tokens)
    pages, elements, recipes, page_refs = [], {}, {}, []
    for pattern_id, pattern in system["patterns"].items():
        n = int(pattern_id.rsplit("-", 1)[1])
        ref = catalog.get("surfaces", {}).get(f"p{n}", {}).get("background_color")
        background = color_key(catalog["tokens"].get(ref, {}).get("value")) or paper
        role = "opening" if n == 1 else "content"
        pattern.update(family=family, role=role, background=background, rules=[rule],
                       reason=f"Editable draft of source page {n}.")
        layers = pattern["layers"]
        evidence_id = f"source-page-{n}-extent"
        page_refs.append(evidence_id)
        system["evidence"][evidence_id] = dict(page=n, region=[0, 0, 100, 100], finding=f"Source page {n} extent.")
        if not layers:
            layers.append(dict(kind="box", id="draft-canvas", box=[0, 0, 100, 100], fill=background))
        bindings, uses = {}, {}
        for layer in layers:
            identifier = layer["id"]
            object_id = identifier
            if identifier == "draft-canvas":
                object_id = f"p{n}-frame"
                catalog["objects"][object_id] = dict(kind="PAGE_FRAME", page=n, bounds=[0, 0, 1, 1], tokens=[])
            obj = catalog["objects"][object_id]
            if not obj["tokens"]:
                token_id = "bounds-" + object_id
                catalog["tokens"][token_id] = dict(kind="bounds", value=obj["bounds"])
                obj["tokens"].append(token_id)
            if layer["kind"] == "text":
                style = next((catalog["tokens"][r]["value"] for r in obj["tokens"]
                              if catalog["tokens"][r]["kind"] == "type"), {})
                pt = style.get("resolved_type", style).get("pt")
                size = 100 * pt / catalog.get("slide_width_pt", 960) if pt else tokens["type"]["draft-body"]["size"]
                type_id = min(tokens["type"], key=lambda k: abs(tokens["type"][k]["size"] - size))
                color_refs = [catalog["tokens"][r]["value"] for r in obj["tokens"]
                              if catalog["tokens"][r]["kind"] == "color"]
                source_ink = color_key(style.get("color") or (color_refs[0] if len(color_refs) == 1 else None))
                default_ink = paper if background == ink else ink
                layer.update(type=type_id, ink=source_ink if source_ink in tokens["colors"] else default_ink,
                             align=style.get("align") if style.get("align") in {"left", "right", "center"} else "left",
                             slot="draft-slot-" + identifier)
                bindings[layer["slot"]] = layer["slot"]
            element = "draft-" + object_id
            uses[element] = [identifier]
            elements[element] = dict(kind="component", status="inherited", family=family, objects=[object_id],
                                     tokens=obj["tokens"], relations=[role], use="Review measured source placement.")
        focus = layers[0]["id"]
        recipe = dict(pattern=pattern_id, relation=role, use_elements=uses, focus=focus, fields=bindings,
                      items=[], limits={slot: 600 for slot in bindings}, density="medium", weight="medium",
                      layout=f"Measured positions from page {n}.")
        recipes[f"draft-page-{n}"] = recipe
        pages.append(dict(id=pattern_id, role=role, pattern=pattern_id, focus=focus, slots={s: "" for s in bindings},
                          density="medium", weight="medium"))
    system["rules"][rule] = dict(kind="inferred", policy="variant", evidence=page_refs,
                                 statement="Initial token bindings and layer choices for review.")
    system["token_rules"] = {f"{group}.{key}": rule for group, values in tokens.items() for key in values}
    return dict(version=1, source_sha256=catalog["source_sha256"], elements=elements, recipes=recipes), dict(version=1, pages=pages)
