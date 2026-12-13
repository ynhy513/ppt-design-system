import json
from pathlib import Path
import subprocess
import sys

from lxml import etree
from PIL import Image, ImageColor
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches

from extract_review import scaffold, scan_source
from visual_previews import contact_sheets
from style_catalog import catalog


def attach_svg(slide, picture, name, svg):
    svg_part = Part(PackURI(f"/ppt/media/{name}.svg"), "image/svg+xml", slide.part.package, svg)
    relationship = slide.part.relate_to(svg_part, RELATIONSHIP_TYPE.IMAGE)
    blip = picture._element.xpath("./p:blipFill/a:blip")[0]
    ext = etree.SubElement(etree.SubElement(blip, "{http://schemas.openxmlformats.org/drawingml/2006/main}extLst"),
                           "{http://schemas.openxmlformats.org/drawingml/2006/main}ext")
    etree.SubElement(ext, "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip", attrib={
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed": relationship,
    })


def test_dual_format_cover_reserves_each_visible_position(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    colors = ["red", "blue", "green", "orange", "purple", "red"]
    for i, color in enumerate(colors):
        raster = tmp_path / f"{color}.png"
        Image.new("RGB", (40, 40), color).save(raster)
        size = Inches(1.2 - .08 * i)
        picture = slide.shapes.add_picture(str(raster), Inches(.2 + i * 1.6), Inches(2), size, size)
        if i < 5:
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><rect width="40" height="40" fill="{color}"/></svg>'
            attach_svg(slide, picture, color, svg.encode())
    source = tmp_path / "badges.pptx"
    deck.save(source)
    scripts = Path(__file__).parent
    scan, draft, replay = (tmp_path / name for name in ("scan", "draft", "replay"))
    subprocess.run([sys.executable, scripts / "extract_review.py", "scan", source, "--out", scan], check=True)
    assert len(json.loads((scan / "asset-contact-sheets/index.json").read_bytes())) == 10
    assert "HTML 需转格式" not in (scan / "asset-inventory.md").read_text()
    for dest in (draft, tmp_path / "repeat"):
        dest.mkdir()
        scaffold(scan, dest)
    assert (draft / "scaffold-report.json").read_bytes() == (tmp_path / "repeat/scaffold-report.json").read_bytes()
    system = json.loads((draft / "design-system.draft.json").read_bytes())
    layers = system["patterns"]["source-page-1"]["layers"]
    assert len({layer["id"] for layer in layers}) == len(layers) == 6
    assert layers[0]["asset"] == layers[-1]["asset"] and len(system["fixed_assets"]) <= 8
    subprocess.run([sys.executable, scripts / "design_replay.py", draft, "--out", replay], check=True)
    with Image.open(replay / "previews/slide-01.png") as image:
        for i, color in enumerate(colors):
            # Probe within each original location, independent of the generated layer list.
            x = (.2 + i * 1.6 + .3) / 10
            assert image.getpixel((round(x * image.width), round(2.3 / 7.5 * image.height)))[:3] == ImageColor.getrgb(color)


def test_exports_svg_and_original_alpha_fallback_from_group(tmp_path):
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    png = tmp_path / "accent.png"
    Image.new("RGBA", (10, 10), (4, 18, 54, 64)).save(png)
    picture = group.shapes.add_picture(str(png), Inches(1), Inches(1))
    picture.crop_left = 0.15
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>'
    attach_svg(slide, picture, "accent", svg)
    source = tmp_path / "reference.pptx"
    presentation.save(source)
    object_id = f"p1-o{picture.shape_id}"
    group_id = f"p1-o{group.shape_id}"
    destination = tmp_path / "assets"
    result = catalog(source, asset_objects=[object_id, group_id], assets_out=destination)
    assert result == catalog(source)

    manifest = json.loads((destination / "assets-manifest.json").read_text())
    exported, unresolved = manifest["objects"]
    assert manifest["source_sha256"] == result["source_sha256"]
    assert exported["parent"] == group_id
    assert unresolved["status"] == "no-embedded-image"
    files = {entry["mime"]: entry for entry in exported["media"]}
    assert (destination / files["image/png"]["file"]).read_bytes() == png.read_bytes()
    assert (destination / files["image/svg+xml"]["file"]).read_bytes() == svg
    assert files["image/png"]["crop"] == {"l": "15000"}

    all_assets = tmp_path / "all"
    assert catalog(source, assets_out=all_assets) == result
    automatically_exported = json.loads((all_assets / "assets-manifest.json").read_text())
    assert automatically_exported["objects"] == [exported]

    scan, draft = tmp_path / "scan", tmp_path / "draft"
    scan.mkdir()
    draft.mkdir()
    catalog_data, media = scan_source(source, scan)
    contact_sheets(scan, catalog_data, media)
    sheets = json.loads((scan / "asset-contact-sheets/index.json").read_bytes())
    assert len(sheets) == 2 and {Path(row["file"]).suffix for row in sheets} == {".svg", ".png"}
    scaffold(scan, draft)
    assert [path.read_bytes() for path in (draft / "assets").glob("*.svg")] == [svg]
    report = json.loads((draft / "scaffold-report.json").read_text())
    proof = report["representative_pages"][0]["layers"][0]
    assert proof["crop"] == {"l": "15000"} and "Grouped objects" in proof["limitations"][0]


def test_empty_title_placeholder_records_layout_and_master_type_evidence(tmp_path):
    presentation = Presentation()
    layout = presentation.slide_layouts[0]
    title = layout.placeholders.get(idx=0)
    text_styles = title._element.xpath("./p:txBody/a:lstStyle")[0]
    level = OxmlElement("a:lvl1pPr")
    level.set("algn", "ctr")
    run = OxmlElement("a:defRPr")
    run.set("sz", "3700")
    run.set("i", "1")
    latin = OxmlElement("a:latin")
    latin.set("typeface", "Arial")
    run.append(latin)
    level.append(run)
    text_styles.append(level)
    slide = presentation.slides.add_slide(layout)
    assert not slide.shapes.title.text
    source = tmp_path / "empty-title.pptx"
    presentation.save(source)

    result = catalog(source)
    obj = result["objects"][f"p1-o{slide.shapes.title.shape_id}"]
    values = [result["tokens"][key]["value"] for key in obj["tokens"] if key.startswith("placeholder-type-")]
    assert {"origin": "layout", "font": "Arial", "pt": 37, "italic": True, "align": "center"} in values
    assert any(value["origin"] == "master-text-style" for value in values)
    resolved = next(result["tokens"][key]["value"] for key in obj["tokens"] if key.startswith("type-") and not key.startswith("type-detail-"))
    assert resolved["resolved_type"] == {"font": "Arial", "pt": 37, "align": "center"}
    assert resolved["resolved_type_origins"]["font"] == "layout"


def test_text_anchor_records_layout_inheritance_and_direct_override(tmp_path):
    from pptx.enum.text import MSO_ANCHOR
    deck = Presentation()
    layout = deck.slide_layouts[0]
    layout.placeholders[0].text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    slide = deck.slides.add_slide(layout)
    title = slide.shapes.title
    title.text = "Inherited title"
    file = tmp_path / "anchor.pptx"
    def style():
        deck.save(file)
        result = catalog(file)
        obj = result["objects"][f"p1-o{title.shape_id}"]
        return next(result["tokens"][k]["value"] for k in obj["tokens"] if k.startswith("type-") and not k.startswith("type-detail-"))
    value = style()
    assert value["vertical_align"] == "bottom" and value["vertical_align_origin"] == "layout"
    title.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    value = style()
    assert value["vertical_align"] == "top" and value["vertical_align_origin"] == "shape"
