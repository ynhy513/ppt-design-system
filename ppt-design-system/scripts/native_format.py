"""DrawingML formatting shared by editable shapes, charts and tables."""

from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement


def add_alpha(element, value):
    if len(value) == 9 and value[7:].upper() != "FF":
        alpha = OxmlElement("a:alpha")
        alpha.set("val", str(round(int(value[7:], 16) / 255 * 100000)))
        element.append(alpha)


def set_color(target, value):
    target.rgb = RGBColor.from_string(value[1:7])
    add_alpha(target._xFill.srgbClr, value)


def srgb_element(value):
    element = OxmlElement("a:srgbClr")
    element.set("val", value[1:7].upper())
    add_alpha(element, value)
    return element


def font_roles(stack):
    names = [name.strip() for name in stack.split(",")]
    latin = next((name for name in names if name not in {"sans-serif", "serif", "monospace"}), "Arial")
    east_asian = next((name for name in names if name.startswith((
        "PingFang", "Microsoft YaHei", "Noto Sans CJK", "Noto Serif CJK", "Songti",
        "STSong", "Hiragino", "SimHei", "SimSun"))), latin)
    return latin, east_asian


def set_east_asian(font, family):
    properties = font._rPr
    element = properties.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
    if element is None:
        element = OxmlElement("a:ea")
        properties.insert_element_before(element, "a:cs", "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:extLst")
    element.set("typeface", family)
