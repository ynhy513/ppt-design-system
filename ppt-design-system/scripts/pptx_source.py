"""Read native PPTX geometry, typography and provenance for the design catalog."""

from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

from lxml import etree
from pptx import Presentation
from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.oxml.ns import qn


THEME_ALIASES = {
    "BACKGROUND_1": "bg1", "TEXT_1": "tx1", "BACKGROUND_2": "bg2", "TEXT_2": "tx2",
    "DARK_1": "dk1", "DARK_2": "dk2", "LIGHT_1": "lt1", "LIGHT_2": "lt2",
}


def _walk(shapes):
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _walk(shape.shapes)


def load_source(path):
    if path.suffix.lower() != ".pptx" or path.stat().st_size > 200 * 1024**2:
        raise ValueError("请使用 200 MB 以内的本机 PPTX。")
    data = path.read_bytes()
    with ZipFile(BytesIO(data)) as package:
        entries = package.infolist()
        names = [entry.filename for entry in entries]
        if (len(entries) > 4500 or len(set(names)) != len(names)
                or sum(entry.file_size for entry in entries) > 450 * 1024**2
                or any(entry.flag_bits & 1 or name.startswith("/") or "\\" in name
                       or ".." in PurePosixPath(name).parts or "vbaproject" in name.lower()
                       for entry, name in zip(entries, names))):
            raise ValueError("参考稿包含不支持的文件结构。")
    deck = Presentation(BytesIO(data))
    if not 1 <= len(deck.slides) <= 120:
        raise ValueError("候选 Skill 支持 1–120 页。")
    return deck, sha256(data).hexdigest()


def source_shape(deck, page, obj):
    if not 1 <= page <= len(deck.slides):
        raise ValueError("引用页码超出参考稿。")
    found = next((s for s in _walk(deck.slides[page-1].shapes) if s.shape_id == obj), None)
    if found is None:
        raise ValueError(f"找不到源稿第 {page} 页对象 {obj}。")
    return found


def theme_for(slide):
    master = slide.slide_layout.slide_master
    rel = next((rel for rel in master.part.rels.values() if rel.reltype.endswith("/theme")), None)
    if not rel:
        return {}, {}, {}
    theme = etree.fromstring(rel.target_part.blob, etree.XMLParser(resolve_entities=False))
    colors = {}
    for slot in theme.iter(qn("a:clrScheme")):
        for item in slot:
            if len(item):
                value = item[0].get("lastClr") or item[0].get("val")
                if value and len(value) == 6:
                    colors[etree.QName(item).localname] = value.upper()
    fonts = {}
    for group, key in (("majorFont", "title"), ("minorFont", "body")):
        parent = next(theme.iter(qn(f"a:{group}")), None)
        if parent is not None:
            latin = parent.find(qn("a:latin"))
            if latin is not None:
                fonts[key] = latin.get("typeface")
    mapping = master._element.find(qn("p:clrMap"))
    color_map = dict(mapping.attrib) if mapping is not None else {}
    for owner in (slide.slide_layout, slide):
        override = owner._element.find(qn("p:clrMapOvr"))
        child = override.find(qn("a:overrideClrMapping")) if override is not None else None
        if child is not None:
            color_map.update(child.attrib)
    return colors, color_map, fonts


def color_of(color, theme):
    colors, mapping, _ = theme
    if color.type == MSO_COLOR_TYPE.RGB:
        value = str(color.rgb)
    elif color.type == MSO_COLOR_TYPE.SCHEME:
        key = color.theme_color.name
        slot = THEME_ALIASES.get(key, key.lower())
        value = colors.get(mapping.get(slot, slot))
    else:
        return None
    if not value or not color.brightness:
        return value
    brightness = color.brightness
    return "".join(f"{round((c + (255-c)*brightness) if brightness > 0 else c*(1+brightness)):02X}"
                   for c in rgb(value))


def fill_of(fill, theme):
    return color_of(fill.fore_color, theme) if fill.type == MSO_FILL_TYPE.SOLID else None


def rgb(value):
    return tuple(int(value[i:i+2], 16) for i in (0, 2, 4))


def bounds(shape, width, height):
    return [round(value / dimension, 4) for value, dimension in
            zip((shape.left, shape.top, shape.width, shape.height), (width, height, width, height))]


def background(slide, theme):
    for kind, owner in (("slide", slide), ("layout", slide.slide_layout), ("master", slide.slide_layout.slide_master)):
        value = fill_of(owner.background.fill, theme)
        if value:
            return value, kind
    return "FFFFFF", "default"


def _type_style(shape, theme):
    paragraphs = shape.text_frame.paragraphs
    hits = []
    for para in paragraphs:
        for run in para.runs:
            weight = len(run.text.strip())
            if weight:
                font = run.font
                hits.append((weight, font.name or para.font.name,
                             font.size or para.font.size, color_of(font.color, theme) or color_of(para.font.color, theme)))
    if not hits:
        return None, None, None
    _, name, size, color = max(hits, key=lambda x: x[0])
    return name.strip() if name else None, round(size.pt, 2) if size else None, color


def align_of(shape):
    align = next((p.alignment for p in shape.text_frame.paragraphs if p.text.strip()), None)
    return {"LEFT": "left", "CENTER": "center", "RIGHT": "right"}.get(align.name if align else "")


def text_style(shape, theme, deck):
    font, pt, color = _type_style(shape, theme)
    presets = shape._element.xpath(".//a:rPr/a:solidFill/a:prstClr/@val")
    if color is None and presets and len(set(presets)) == 1:
        color = {"white": "FFFFFF", "black": "000000"}.get(presets[0])
    tf = shape.text_frame
    owners = [("shape", shape)]
    inherited = []
    if shape.is_placeholder:
        slide = shape.part.slide
        layout = slide.slide_layout
        by_index = {s.placeholder_format.idx: s for s in layout.placeholders}
        parent = by_index.get(shape.placeholder_format.idx)
        if parent is not None:
            owners.append(("layout", parent))
            role = parent.placeholder_format.type
            master_role = PP_PLACEHOLDER.TITLE if role == PP_PLACEHOLDER.CENTER_TITLE else (
                PP_PLACEHOLDER.BODY if role == PP_PLACEHOLDER.OBJECT else role)
            owners.extend(("master-placeholder", s) for s in layout.slide_master.placeholders
                          if s.placeholder_format.type == master_role)
        # Candidate defaults currently cover level one only; don't apply them to nested lists.
        if all(para.level == 0 for para in tf.paragraphs):
            inherited = placeholder_type(shape, by_index, layout.slide_master, theme)
    vertical, vertical_origin = "top", "drawingml-default"
    unsupported = None
    for origin, owner in owners:
        props = owner._element.xpath("./p:txBody/a:bodyPr")
        anchor = props[0].get("anchor") if props else None
        if anchor:
            vertical = {"t": "top", "ctr": "middle", "b": "bottom"}.get(anchor)
            unsupported = anchor if vertical is None else None
            vertical_origin = origin
            break
    resolved, origins = {"font": font, "pt": pt, "align": align_of(shape)}, {}
    for key in resolved:
        if resolved[key] is not None:
            origins[key] = "shape"
        else:
            candidate = next((item for item in inherited if key in item), None)
            if candidate:
                resolved[key], origins[key] = candidate[key], candidate["origin"]
    if resolved["font"] in {"+mj-lt", "+mn-lt"}:
        resolved["font"] = theme[2].get({"+mj-lt": "title", "+mn-lt": "body"}[resolved["font"]])
    return {"align": align_of(shape), "font": font, "pt": pt, "color": color,
            "resolved_type": resolved, "resolved_type_origins": origins,
            "vertical_align": vertical, "vertical_align_origin": vertical_origin,
            "unsupported_anchor": unsupported,
            "insets": [round(tf.margin_left / deck.slide_width, 4),
                       round(tf.margin_top / deck.slide_height, 4),
                       round(tf.margin_right / deck.slide_width, 4),
                       round(tf.margin_bottom / deck.slide_height, 4)]}


def placeholder_type(shape, layout_by_index, master, theme):
    """Record candidate level-one defaults, even when the slide slot has no text."""
    placeholder = shape.placeholder_format
    layout = layout_by_index.get(placeholder.idx)
    role = layout.placeholder_format.type if layout is not None else placeholder.type
    style = ("titleStyle" if role in {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
             else "bodyStyle" if role in {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
             else "otherStyle")
    candidates = []
    if layout is not None:
        candidates.extend(("layout", props) for props in layout._element.xpath(
            "./p:txBody/a:lstStyle/a:lvl1pPr | ./p:txBody/a:p[1]/a:pPr"))
    candidates.extend(("master-text-style", props) for props in master._element.xpath(
        f"./p:txStyles/p:{style}/a:lvl1pPr"))
    evidence = []
    for origin, props in candidates:
        value = {"origin": origin}
        align = {"l": "left", "ctr": "center", "r": "right"}.get(props.get("algn"))
        if align:
            value["align"] = align
        run = props.find(qn("a:defRPr"))
        if run is not None:
            size = run.get("sz", "")
            if size.isdecimal():
                value["pt"] = int(size) / 100
            latin = run.find(qn("a:latin"))
            face = latin.get("typeface") if latin is not None else None
            if face:
                value["font"] = theme[2].get({"+mj-lt": "title", "+mn-lt": "body"}.get(face), face)
            for key, attribute in (("bold", "b"), ("italic", "i")):
                flag = run.get(attribute)
                if flag in {"0", "1", "true", "false"}:
                    value[key] = flag in {"1", "true"}
        if len(value) > 1 and value not in evidence:
            evidence.append(value)
    return evidence
