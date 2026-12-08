"""Small, data-bound chart/table layers shared by HTML and native PowerPoint."""

from html import escape
from decimal import Decimal
import json
from math import ceil, floor, isfinite, log10


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse_data(value, kind):
    def pairs(items):
        result = {}
        for key, item in items:
            require(key not in result, f"Duplicate data key: {key}")
            result[key] = item
        return result

    data = json.loads(value, object_pairs_hook=pairs)
    require(isinstance(data, dict), "Expected a data object")
    def label(text, maximum=40):
        return (isinstance(text, str) and bool(text.strip()) and len(text) <= maximum
                and not text.startswith("=") and not any(ord(c) < 32 for c in text))
    if kind == "chart":
        require(data.keys() == {"categories", "series", "unit"}, "Chart needs categories, series and unit")
        cats, series = data["categories"], data["series"]
        require(isinstance(cats, list) and 1 <= len(cats) <= 6 and all(label(x, 30) for x in cats)
                and len(set(cats)) == len(cats), "Chart needs 1–6 unique short category labels")
        require(isinstance(series, list) and 1 <= len(series) <= 2, "Chart supports 1–2 series")
        require(isinstance(data["unit"], str) and len(data["unit"]) <= 16
                and not any(ord(c) < 32 for c in data["unit"]), "Invalid chart unit")
        names = []
        for item in series:
            require(isinstance(item, dict) and item.keys() == {"name", "values"}
                    and label(item["name"]), "Invalid series")
            names.append(item["name"])
            values = item["values"]
            require(isinstance(values, list) and len(values) == len(cats), "Series/category length mismatch")
            require(all(v is None or type(v) in (int, float) and isfinite(v) and 0 <= v <= 1e12
                        for v in values), "Chart values must be finite, nonnegative numbers or null")
            require(any(v is not None for v in values), "A series cannot be entirely missing")
            require(data["unit"] != "%" or all(v is None or v <= 100 for v in values),
                    "Percent data uses 0–100 values")
        require(len(set(names)) == len(names), "Series names must be unique")
    else:
        require(kind == "table" and data.keys() == {"headers", "rows"}, "Table needs headers and rows")
        headers, rows = data["headers"], data["rows"]
        require(isinstance(headers, list) and 2 <= len(headers) <= 4 and all(label(x) for x in headers)
                and len(set(headers)) == len(headers), "Table needs 2–4 unique headers")
        require(isinstance(rows, list) and 1 <= len(rows) <= 6 and all(
            isinstance(row, list) and len(row) == len(headers) and all(label(x, 120) for x in row)
            for row in rows), "Table needs 1–6 complete rows of text; use an explicit missing marker")
    return data


def axis_max(data):
    if data["unit"] == "%":
        return 100
    largest = max(v for s in data["series"] for v in s["values"] if v is not None)
    step = 10 ** floor(log10(largest)) if largest else 1
    return max(1, ceil(largest / step) * step)


def number_text(value):
    if value == 0:
        return "0"
    text = str(value)
    if 1e-6 <= abs(value) < 1e21:
        decimal = format(Decimal(text), "f")
        return decimal.rstrip("0").rstrip(".") if "." in decimal else decimal
    mantissa, exponent = text.split("e")
    return f"{mantissa}e{int(exponent):+d}"


def config(layer, system):
    colors = system["tokens"]["colors"]
    style = system["tokens"]["type"][layer["type"]]
    finish = layer.get("chart_finish", "flat")
    require(finish in {"flat", "printed"} and (finish == "flat" or
            layer["kind"] == "chart" and layer.get("chart_type") == "bar"),
            "Printed finish supports bar charts only")
    if layer["kind"] == "table":
        def rgba(key):
            return colors[layer[key]].lower().ljust(9, "f")

        require(all(rgba("ink") != rgba(key) for key in ("fill", "header_fill")),
                "Table text uses the same color as its paper or header; select a readable source palette binding")
    return {"kind": layer["kind"], "chartType": layer.get("chart_type"), "finish": finish,
            "width": layer["box"][2] * 16, "height": layer["box"][3] * 9,
            "font": style["font"], "size": style["size"] * 16, "leading": style["leading"],
            "italic": style.get("italic", False), "tracking": style.get("tracking", 0),
            "weight": style["weight"], "ink": colors[layer["ink"]], "fill": colors[layer["fill"]],
            "edge": colors[layer["stroke"]], "stroke": system["tokens"]["strokes"][layer["weight"]],
            "palette": [colors[x] for x in layer.get("palette", [])],
            "header": colors[layer.get("header_fill", layer["fill"])]}


def render_data(layer, system, value):
    c = config(layer, system)
    x, y, w, h = layer["box"]
    attr = escape(json.dumps(c, ensure_ascii=False), quote=True)
    body = ""
    if value:
        data = parse_data(value, layer["kind"])
        body = table_html(data, c) if layer["kind"] == "table" else chart_html(data, c)
    hidden = "" if value else " hidden"
    return (f'<div class="data-layer" data-layer="{layer["id"]}" data-config="{attr}"{hidden} '
            f'style="left:{x}%;top:{y}%;width:{w}%;height:{h}%;background:{c["fill"]};'
            f'color:{c["ink"]};font:{"italic " if c["italic"] else ""}{c["weight"]} {c["size"]/16:g}cqw/{c["leading"]} {c["font"]};'
            f'letter-spacing:{c["tracking"]}em">{body}</div>')


def table_html(data, c, hidden=False):
    rows = [data["headers"], *data["rows"]]
    body = []
    for i, row in enumerate(rows):
        cells = ''.join(f'<{"th" if i == 0 else "td"}' + (' scope="col"' if i == 0 else '')
                        + f' style="border:{c["stroke"]/16:g}cqw solid {c["edge"]};padding:.3em .45em">{escape(v)}</'
                        + ('th' if i == 0 else 'td') + '>' for v in row)
        body.append(f'<tr style="background:{c["header"] if i == 0 else c["fill"]}">{cells}</tr>')
    return (f'<table class="{"data-alternative" if hidden else "data-table"}" '
            'style="width:100%;height:100%;table-layout:fixed;border-collapse:collapse">'
            f'<thead>{body[0]}</thead><tbody>{"".join(body[1:])}</tbody></table>')


def chart_frame(data, c):
    W, H, fs = c["width"], c["height"], c["size"]
    left, top, right, bottom = W * .29, fs * 2.7, W - fs * 3.5, H - fs * 2
    require(right > left and bottom > top + fs * len(data["categories"]), "Chart frame is too small for its type size")
    if c["chartType"] == "bar":
        require((bottom - top) / len(data["categories"]) >= fs * len(data["series"]) * 1.4,
                "Chart frame is too small for grouped category/value labels; use a taller reviewed layout or split the exhibit, preserving type size")
    return left, top, right, bottom


def printed_defs(c):
    """Deterministic ink wear; only fills are masked, never labels or data geometry."""
    key = ('pr-' + '-'.join(x.lstrip('#') for x in [*c['palette'], c['fill']])
           + f'-{int(c["width"]*1000)}-{int(c["height"]*1000)}')
    marks = []
    seed = 173
    for _ in range(160):
        seed = (1664525 * seed + 1013904223) & 0xffffffff
        x = seed % 640 / 10
        seed = (1664525 * seed + 1013904223) & 0xffffffff
        y = seed % 640 / 10
        radius = .35 + seed % 9 / 10
        marks.append(f'<circle cx="{x:g}" cy="{y:g}" r="{radius:g}" fill="#000" opacity=".75"/>')
    defs = (f'<defs><pattern id="{key}-grain" patternUnits="userSpaceOnUse" width="64" height="64">'
            '<rect width="64" height="64" fill="#fff"/>' + ''.join(marks) + '</pattern>'
            f'<mask id="{key}-wear" maskUnits="userSpaceOnUse" x="0" y="0" width="{c["width"]:g}" height="{c["height"]:g}" style="mask-type:luminance">'
            f'<rect width="100%" height="100%" fill="url(#{key}-grain)"/></mask>'
            f'<pattern id="{key}-hatch" patternUnits="userSpaceOnUse" width="16" height="16" patternTransform="rotate(35)">'
            f'<rect width="16" height="16" fill="{c["fill"]}"/><rect width="8" height="16" fill="{c["palette"][0]}"/>'
            '</pattern></defs>')
    return key, defs


def chart_html(data, c):
    W, H, fs = c["width"], c["height"], c["size"]
    left, top, right, bottom = chart_frame(data, c)
    require(len(c["palette"]) >= len(data["series"]), "Chart needs a color for each series")
    maximum = axis_max(data)
    printed = c.get("finish", "flat") == "printed"
    require(not printed or c["chartType"] == "bar", "Printed finish supports bar charts only")
    key, defs = printed_defs(c) if printed else (None, '')
    parts = [defs] if defs else []
    def mark(x, y, w, h, j, identity=''):
        fill = f'url(#{key}-hatch)' if printed and j == 0 else c['palette'][j]
        wear = f' mask="url(#{key}-wear)"' if printed else ''
        parts.append(f'<rect {identity} x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}"{wear}/>')
    def text(x, y, value, anchor="start"):
        parts.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}">{escape(str(value))}</text>')
    def line(x, y, xx, yy, color):
        dots = ' stroke-dasharray="1 6" stroke-linecap="round"' if printed else ''
        parts.append(f'<path d="M{x:g},{y:g} L{xx:g},{yy:g}" fill="none" stroke="{color}" stroke-width="{c["stroke"]:g}"{dots}/>')
    legend = list(enumerate(data["series"]))
    if c["chartType"] == "bar":
        legend.reverse()  # Native horizontal charts display the last series first in their legend.
    for i, (j, s) in enumerate(legend):
        mark(i*W/2+fs*.25, fs*.4, fs*.7, fs*.7, j)
        text(i * W / 2 + fs * 1.3, fs * 1.1, s["name"])
    text(W-fs, fs*2.1, data["unit"], "end")
    if c["chartType"] == "bar":
        for t in range(5):
            v = maximum * t / 4; xx = left + (right-left) * t / 4
            line(xx, top, xx, bottom, c["edge"]); text(xx, H-fs*.35, number_text(v), "middle")
        row_h = (bottom-top) / len(data["categories"])
        for i, cat in enumerate(data["categories"]):
            text(left-fs*.6, top+row_h*(i+.5)+fs*.35, cat, "end")
            for j, s in enumerate(data["series"]):
                v = s["values"][i]; bh = row_h * .65 / len(data["series"])
                yy = top+row_h*i+row_h*.15+j*bh
                bw = (right-left)*(v or 0)/maximum
                if v is not None:
                    mark(left, yy, bw, bh*.85, j, f'data-series="{j}" data-category="{i}"')
                text(left+bw+fs*.25, yy+bh*.68, "—" if v is None else number_text(v))
    else:
        require(len(data["categories"]) >= 2, "Line charts need at least two ordered categories")
        left = fs * 2.5
        for t in range(5):
            yy = bottom-(bottom-top)*t/4
            line(left, yy, right, yy, c["edge"]); text(left-fs*.5, yy+fs*.35, number_text(maximum*t/4), "end")
        for i, cat in enumerate(data["categories"]):
            xx = left+(right-left)*i/(len(data["categories"])-1)
            text(xx, H-fs*.35, cat, "middle")
        for j, s in enumerate(data["series"]):
            previous = None
            for i, v in enumerate(s["values"]):
                if v is None:
                    previous = None; continue
                xx = left+(right-left)*i/(len(data["categories"])-1); yy = bottom-(bottom-top)*v/maximum
                if previous: line(*previous, xx, yy, c["palette"][j])
                parts.append(f'<circle cx="{xx:g}" cy="{yy:g}" r="4" fill="{c["palette"][j]}"/>')
                text(xx, yy-fs*.4, number_text(v), "start" if i == 0 else "middle"); previous = (xx, yy)
    accessible = {"headers": [data["unit"] or "Category", *[s["name"] for s in data["series"]]],
                  "rows": [[cat, *["—" if s["values"][i] is None else str(s["values"][i]) for s in data["series"]]]
                           for i, cat in enumerate(data["categories"])]}
    return (f'<svg data-finish="{c.get("finish", "flat")}" viewBox="0 0 {W:g} {H:g}" style="width:100%;height:100%;font-family:{c["font"]};'
            f'font-size:{fs:g}px;letter-spacing:{c["tracking"]*fs:g}px;fill:{c["ink"]}" role="img" '
            f'aria-label="{escape(", ".join(s["name"] for s in data["series"]) + " " + data["unit"], quote=True)}">'
            + ''.join(parts) + '</svg>' + table_html(accessible, c, True))


def write_native(shapes, layer, system, value, bounds, slide_width, *, fonts=None):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_AXIS_CROSSES, XL_LEGEND_POSITION
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.xmlchemy import OxmlElement
    from native_format import font_roles, set_color, set_east_asian, srgb_element
    data = parse_data(value, layer["kind"]); c = config(layer, system)
    require(c["finish"] == "flat", "Printed chart finish is supported in HTML; native PPTX fidelity is not implemented. Keep the reviewed HTML or explicitly review a flat native adaptation.")
    if layer["kind"] == "chart":
        chart_frame(data, c)
    rgb = lambda value: RGBColor.from_string(value[1:7])
    font_size = slide_width / 12700 * system["tokens"]["type"][layer["type"]]["size"] / 100
    font, east_asian = fonts or font_roles(c["font"])
    if layer["kind"] == "table":
        rows = [data["headers"], *data["rows"]]
        frame = shapes.add_table(len(rows), len(rows[0]), *bounds)
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                cell = frame.table.cell(i,j); cell.text = value
                cell.fill.solid()
                set_color(cell.fill.fore_color, c["header"] if i == 0 else c["fill"])
                cell.margin_left = cell.margin_right = Pt(font_size * .45)
                cell.margin_top = cell.margin_bottom = Pt(font_size * .3)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                for side in ("lnL", "lnR", "lnT", "lnB"):
                    line = OxmlElement("a:" + side)
                    line.set("w", str(round(slide_width * c["stroke"] / 1600)))
                    fill = OxmlElement("a:solidFill")
                    fill.append(srgb_element(c["edge"])); line.append(fill)
                    cell._tc.get_or_add_tcPr().append(line)
                for p in cell.text_frame.paragraphs:
                    p.font.name = font; p.font.size = Pt(font_size); p.font.bold = i == 0 or c["weight"] >= 600
                    p.font.color.rgb = rgb(c["ink"])
                    set_east_asian(p.font, east_asian)
                    p.font.italic = c["italic"]
                    p.line_spacing = Pt(font_size * c["leading"]); p.space_before = p.space_after = Pt(0)
                    for run in p.runs:
                        run._r.get_or_add_rPr().set("spc", str(round(font_size * c["tracking"] * 100)))
        return frame
    chart_data = CategoryChartData(); chart_data.categories = data["categories"]
    for s in data["series"]: chart_data.add_series(s["name"], s["values"])
    bar = layer["chart_type"] == "bar"
    frame = shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED if bar else XL_CHART_TYPE.LINE_MARKERS, *bounds, chart_data)
    chart = frame.chart
    # Native chart layout remains PowerPoint-managed; declare its paper and frame explicitly.
    chart_space = chart._chartSpace
    props = OxmlElement("c:spPr"); fill = OxmlElement("a:solidFill")
    fill.append(srgb_element(c["fill"])); props.append(fill)
    line = OxmlElement("a:ln"); line.append(OxmlElement("a:noFill")); props.append(line)
    chart_space.insert_element_before(props, "c:txPr", "c:externalData", "c:printSettings", "c:userShapes", "c:extLst")
    chart.font.name = font; chart.font.size = Pt(font_size); chart.font.color.rgb = rgb(c["ink"])
    chart.font.bold = c["weight"] >= 600; chart.font.italic = c["italic"]
    set_east_asian(chart.font, east_asian)
    chart.has_title = bool(data["unit"]); chart.has_legend = True
    if chart.has_legend: chart.legend.position = XL_LEGEND_POSITION.TOP
    chart.value_axis.minimum_scale = 0; chart.value_axis.maximum_scale = axis_max(data)
    chart.value_axis.major_unit = axis_max(data) / 4
    chart.value_axis.tick_labels.number_format = '0.##'
    # The native client's automatic interval can silently hide categories in small frames.
    for tag in ("tickLblSkip", "tickMarkSkip"):
        interval = OxmlElement("c:" + tag); interval.set("val", "1")
        successors = ("c:tickMarkSkip", "c:noMultiLvlLbl", "c:extLst") if tag == "tickLblSkip" else ("c:noMultiLvlLbl", "c:extLst")
        chart.category_axis._element.insert_element_before(interval, *successors)
    chart.category_axis._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}auto").set("val", "0")
    if chart.has_title:
        title = chart.chart_title
        title.text_frame.text = data["unit"]
        for p in title.text_frame.paragraphs:
            p.alignment = PP_ALIGN.RIGHT
            p.font.name = font; p.font.size = Pt(font_size)
            p.font.bold = c["weight"] >= 600; p.font.italic = c["italic"]
            p.font.color.rgb = rgb(c["ink"])
            set_east_asian(p.font, east_asian)
        # One editable unit heading, never appended to each tick and point label.
        layout = title._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}layout")
        manual = OxmlElement("c:manualLayout")
        for tag, value in [("xMode", "edge"), ("yMode", "edge"), ("x", ".02"), ("y", ".075"), ("w", ".95"), ("h", ".10")]:
            element = OxmlElement("c:" + tag); element.set("val", value); manual.append(element)
        layout.append(manual)
        title._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}overlay").set("val", "1")
    if bar:
        chart.category_axis.reverse_order = True
        chart.value_axis.crosses = XL_AXIS_CROSSES.MINIMUM
        # CategoryAxis has no crosses setter: assigning it silently creates a Python attribute.
        # Set the perpendicular value-axis XML crossing to put the axis below reversed categories.
        chart.value_axis._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}crosses").set("val", "max")
    for axis in [chart.category_axis, chart.value_axis]:
        axis.tick_labels.font.name = font; axis.tick_labels.font.size = Pt(font_size)
        axis.tick_labels.font.color.rgb = rgb(c["ink"])
        set_east_asian(axis.tick_labels.font, east_asian)
    # Explicit horizontal text also prevents LibreOffice's implicit label suppression.
    chart.category_axis._element.xpath('./c:txPr/a:bodyPr')[0].set('rot', '0')
    chart.value_axis.has_major_gridlines = True
    set_color(chart.value_axis.major_gridlines.format.line.color, c["edge"])
    plot = chart.plots[0]; plot.has_data_labels = True
    if bar:
        plot.overlap = -50
        plot.gap_width = 100  # Leave visible separation between adjacent series and their outside labels.
    plot.data_labels.number_format = chart.value_axis.tick_labels.number_format
    plot.data_labels.font.name = font; plot.data_labels.font.size = Pt(font_size)
    plot.data_labels.font.color.rgb = rgb(c["ink"])
    set_east_asian(plot.data_labels.font, east_asian)
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END if bar else XL_LABEL_POSITION.ABOVE
    for j, series in enumerate(chart.series):
        if bar:
            series.format.fill.solid(); series.format.fill.fore_color.rgb = rgb(c["palette"][j])
            series.format.line.fill.background()
        else:
            series.format.line.color.rgb = rgb(c["palette"][j]); series.format.line.width = Pt(1.5)
            series.marker.format.fill.solid(); series.marker.format.fill.fore_color.rgb = rgb(c["palette"][j])
            series.marker.format.line.color.rgb = rgb(c["palette"][j])
    return frame
