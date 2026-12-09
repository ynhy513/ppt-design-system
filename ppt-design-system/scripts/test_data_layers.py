from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pptx import Presentation
from xml.etree import ElementTree as ET
from io import BytesIO

from data_layers import parse_data, axis_max, chart_frame
from design_replay import check_system, check_plan, make_renderer
from check_inherited_layout import check_inherited_layout
from native_deck import write_pptx
from make_deck import make, apply_edits
from package_design import check_directory
from try_layouts import reviewed_candidates, try_layouts
from test_design_replay import design_system


CHART = {"categories": ["Q1", "Q2", "Q3"], "series": [{"name": "Adoption", "values": [20, None, 65]}], "unit": "%"}
TABLE = {"headers": ["Measure", "Result"], "rows": [["Adoption", "65%"], ["Missing", "—"]]}


def test_four_grouped_categories_need_room_for_each_series_label():
    data = {"categories": ["Focus", "Studio", "Meeting", "Workshop"], "unit": "handovers", "series": [
        {"name": "Recorded", "values": [72, 48, 40, 24]}, {"name": "Complete", "values": [56, 36, 30, 18]}]}
    c = {"width": 1296, "height": 279, "size": 31.11, "chartType": "bar"}
    with pytest.raises(ValueError, match="grouped category/value labels"):
        chart_frame(data, c)
    assert chart_frame(data, {**c, "height": 585})


@pytest.mark.parametrize("data,kind", [
    ({**CHART, "series": [{"name": "A", "values": [1, True, 3]}]}, "chart"),
    ({**CHART, "series": [{"name": "A", "values": [1, float('nan'), 3]}]}, "chart"),
    ({**CHART, "series": [{"name": "A", "values": [1, -1, 3]}]}, "chart"),
    ({**CHART, "series": [{"name": "A", "values": [1, 101, 3]}]}, "chart"),
    ({**CHART, "series": [{"name": "A", "values": [None]*3}]}, "chart"),
    ({**CHART, "categories": ["Q1", "Q1", "Q3"]}, "chart"),
    ({**TABLE, "rows": [["=HYPERLINK()", "x"]]}, "table"),
    ({**TABLE, "rows": [["Missing", ""]]}, "table"),
])
def test_data_rejects_ambiguous_or_invalid_values(data, kind):
    with pytest.raises(ValueError): parse_data(json.dumps(data), kind)


@pytest.fixture
def data_pack(tmp_path, design_system):
    s = design_system
    s["tokens"]["colors"].update(accent="#12694A", rule="#D9D9D9")
    s["tokens"]["strokes"]["fine"] = 1
    s["token_rules"].update({k: "main-rule" for k in ("colors.accent", "colors.rule", "strokes.fine")})
    common = dict(type="body", ink="ink", fill="paper", stroke="rule", weight="fine")
    s["patterns"]["editorial"]["layers"] += [
        dict(id="plot", kind="chart", slot="chart", box=[5,25,55,65], chart_type="bar", palette=["accent"], **common),
        dict(id="grid", kind="table", slot="table", box=[65,30,30,50], header_fill="rule", **common)]
    catalog = {"version": 1, "source_sha256": s["source"]["sha256"], "pages": 2,
               "objects": {"p1-design": {"page": 1, "object": 1, "tokens": ["type"]}},
               "tokens": {"type": {"kind": "type", "value": {"font": "Arial"}}}}
    recipe = dict(pattern="editorial", relation="comparison", focus="plot", density="medium", weight="medium",
                  layout="Keep title and baseline; data beside a compact table.", use_elements={"data": ["title", "plot", "grid"]},
                  fields={"title": "title", "chart": "chart", "table": "table"}, items=[], limits={"title": 12, "chart": 600, "table": 600})
    grammar = {"version": 1, "source_sha256": s["source"]["sha256"], "elements": {"data": dict(
        kind="component", family="main", status="extended", objects=["p1-design"], tokens=["type"],
        relations=["comparison"], use="Data evidence", change="Bind new data to inherited type and color.")},
        "recipes": {"default": recipe, "wide": {**deepcopy(recipe), "variant": "wide", "limits": {**recipe["limits"], "title": 80}}}}
    pack = tmp_path / "pack"; (pack / "assets").mkdir(parents=True)
    for name, data in [("design-system", s), ("element-catalog", catalog), ("style-grammar", grammar)]:
        (pack / (name + ".json")).write_text(json.dumps(data))
    (pack / "STYLE.md").write_text("# Test fixture\nNew data extension; no measured brand fidelity claim.\n")
    (pack / "assets/assets-manifest.json").write_text(json.dumps({"version": 1, "source_sha256": s["source"]["sha256"], "objects": []}))
    assert check_directory(pack, None) == []
    manuscript = {"version": 1, "chapters": [dict(id="results", relation="comparison", intent="Compare the measured result", items=[],
        fields={"title": "Measured adoption", "chart": json.dumps(CHART), "table": json.dumps(TABLE)})]}
    path = tmp_path / "manuscript.json"; path.write_text(json.dumps(manuscript))
    review = {"version": 1, "source_sha256": s["source"]["sha256"], "candidates": [
        {"id": "wider", "variants": {"results": "wide"}, "reason": "Reviewed capacity for the complete title", "evidence": ["main-page"]}]}
    rp = tmp_path / "review.json"; rp.write_text(json.dumps(review))
    args = SimpleNamespace(pack=pack, manuscript=path, review=rp, out=tmp_path / "run", source=None, assets=None,
                           edits=None, html_only=False)
    return s, manuscript, review, args


def test_data_html_and_native_workbook_keep_missing_and_literal_text(data_pack, tmp_path):
    s, manuscript, _, _ = data_pack
    layers = s["patterns"]["editorial"]["layers"]
    page = {"id": "results", "pattern": "editorial", "slots": manuscript["chapters"][0]["fields"]}
    draw, _, _ = make_renderer(s, None, set())
    html = draw(layers[-1], {"table": json.dumps({**TABLE, "rows": [["<script>", "65%"]]})}, "test")
    assert "&lt;script&gt;" in html and '<th scope="col"' in html
    file = tmp_path / "data.pptx"; write_pptx(s, [page], {}, None, file)
    deck = Presentation(file); chart = deck.slides[0].shapes[1].chart
    assert list(chart.series[0].values) == [20, None, 65]
    assert chart.value_axis.minimum_scale == 0 and chart.value_axis.maximum_scale == 100
    assert chart._chartSpace.xpath('.//c:barChart/c:varyColors/@val') == ['0']
    assert chart.has_legend and [series.name for series in chart.series] == ['Adoption']
    assert [category.label for category in chart.plots[0].categories] == CHART['categories']
    assert chart._chartSpace.xpath('.//c:catAx/c:tickLblSkip')[0].get('val') == '1'
    assert chart._chartSpace.xpath('.//c:catAx/c:tickMarkSkip')[0].get('val') == '1'
    with ZipFile(BytesIO(chart.part.chart_workbook.xlsx_part.blob)) as workbook:
        sheet = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        cells = {c.get("r"): c.findtext("s:v", namespaces=ns) for c in sheet.findall(".//s:c", ns)}
        assert cells["B2"] == "20" and cells.get("B3") is None and cells["B4"] == "65"
    assert deck.slides[0].shapes[2].table.cell(2,1).text == "—"
    invisible = deepcopy(s)
    invisible["patterns"]["editorial"]["layers"][-1]["header_fill"] = "ink"
    with pytest.raises(ValueError, match="Table text uses the same color"):
        write_pptx(invisible, [page], {}, None, tmp_path / "invisible.pptx")
    spacing = deck.slides[0].shapes[2].table.cell(2,1)._tc.xpath('.//a:lnSpc/a:spcPts')
    assert len(spacing) == 1  # Absolute leading avoids font-metric-dependent row inflation.
    changed = deepcopy(CHART); changed["series"][0]["values"][0] = 45
    model = {"base": "x", "pages": {"results": {"layers": [{"slot": "chart", "kind": "chart", "limit": 600}], "boxes": {}}}}
    adjusted, _, _ = apply_edits({"pages": [page]}, model, {"version": 1, "base": "x", "pages": {
        "results": {"slots": {"chart": json.dumps(changed)}}}}, set())
    assert json.loads(adjusted["pages"][0]["slots"]["chart"])["series"][0]["values"][0] == 45
    assert json.loads(page["slots"]["chart"])["series"][0]["values"][0] == 20


def test_two_series_and_line_gaps_remain_native_and_style_bound(data_pack, tmp_path):
    s, manuscript, _, _ = data_pack
    plot=s["patterns"]["editorial"]["layers"][-2]
    plot["palette"]=["accent","ink"]
    values=deepcopy(CHART); values["series"].append({"name":"Return use","values":[10,30,50]})
    page={"id":"result","pattern":"editorial","slots":{**manuscript["chapters"][0]["fields"],"chart":json.dumps(values)}}
    for kind in ["bar","line"]:
        plot["chart_type"]=kind; output=tmp_path/(kind+".pptx")
        write_pptx(s,[page],{},None,output)
        chart=Presentation(output).slides[0].shapes[1].chart
        assert len(chart.series)==2 and list(chart.series[0].values)==[20,None,65]
        assert chart._chartSpace.xpath('.//c:dispBlanksAs')[0].get('val')=='gap'
        assert list(chart._chartSpace).index(chart._chartSpace.find('{http://schemas.openxmlformats.org/drawingml/2006/chart}spPr')) < list(chart._chartSpace).index(chart._chartSpace.externalData)
    altered=deepcopy(s); altered["tokens"]["colors"]["accent"]="#FFFFFF"
    assert any("series colors" in x for x in check_inherited_layout(s,altered,{
        "source_pattern":"editorial","production_pattern":"editorial","layers":{"plot":{}}}))


def test_review_rejects_excess_retries_and_keeps_outputs_outside_pack(data_pack):
    s, manuscript, review, args=data_pack
    review["candidates"]*=3
    with pytest.raises(ValueError,match="1–2"): reviewed_candidates(review,manuscript,s)
    args.out=args.pack/"outputs"
    with pytest.raises(ValueError,match="outside"): try_layouts(args)
    args.style_request=args.manuscript
    with pytest.raises(ValueError,match="style-selection"): try_layouts(args)


def test_reviewed_fit_preserves_copy_and_stops_when_browser_unavailable(data_pack):
    s, manuscript, review, args = data_pack
    before = deepcopy(manuscript)
    report = try_layouts(args, audit=lambda *a: {"passed": True, "checks": [{"width":1200}]})
    assert report["selected"] == "wider" and len(report["attempts"]) == 2
    assert report["attempts"][0]["compiled"] is False
    assert json.loads((args.out / "wider/candidate-manuscript.json").read_text())["chapters"][0]["fields"] == before["chapters"][0]["fields"]
    assert manuscript == before
    explicit = deepcopy(manuscript); explicit["chapters"][0]["variant"] = "narrow"
    with pytest.raises(ValueError, match="locked"): reviewed_candidates(review, explicit, s)
    args.out = args.out.parent / "no-browser"
    def unavailable(*a): raise ValueError("Browser verification unavailable")
    with pytest.raises(ValueError, match="unavailable"): try_layouts(args, audit=unavailable)


def test_zip_candidates_and_failed_browser_do_not_auto_approve(data_pack):
    _, _, _, args = data_pack
    zipped = args.pack.parent / "pack.zip"
    assert not check_directory(args.pack, zipped)
    args.pack = zipped
    report = try_layouts(args, audit=lambda *a: {"passed": False, "checks": [{"width":1200}]})
    assert report["selected"] is None and len(report["attempts"]) == 2


def test_data_contract_in_static_plan(data_pack):
    s, manuscript, _, _ = data_pack
    page = {"id": "results", "pattern": "editorial", "role": "comparison", "focus": "plot", "density": "medium", "weight": "medium", "slots": manuscript["chapters"][0]["fields"]}
    check_plan({"version": 1, "pages": [page]}, s, check_system(s))
    s["patterns"]["editorial"]["layers"][-2]["chart_type"] = "line"
    page["slots"]["chart"] = json.dumps({"categories": ["Q1"], "series": [{"name": "A", "values": [1]}], "unit": ""})
    with pytest.raises(ValueError, match="two categories"): check_plan({"version": 1, "pages": [page]}, s, check_system(s))


def test_offline_editor_and_python_share_data_validation():
    node = shutil.which("node")
    if node is None: pytest.skip("Node is required for editor contract parity")
    invalid = deepcopy(CHART); invalid["series"][0]["values"][0] = 101
    formula = {**TABLE, "rows": [["=SUM(A1)", "x"]]}
    cases = [(CHART,"chart"),(TABLE,"table"),(invalid,"chart"),(formula,"table"),
             ({**CHART,"categories":[" "+"A"*30,"Q2","Q3"]},"chart")]
    expected=[]
    for data, kind in cases:
        try: parse_data(json.dumps(data),kind); expected.append(True)
        except ValueError: expected.append(False)
    script = "const fs=require('node:fs'),vm=require('node:vm');const ctx={window:{}};vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),ctx);const cases=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(cases.map(([d,k])=>!!ctx.window.DeckData.valid(d,k))));"
    js=Path(__file__).resolve().parent.parent/"assets/data-editor.js"
    result=subprocess.run([node,"-e",script,str(js)],input=json.dumps(cases),text=True,capture_output=True,check=True)
    assert json.loads(result.stdout)==expected


def test_grouped_bar_ticks_and_crossing_are_explicit(data_pack, tmp_path):
    from data_layers import chart_html, config
    s, manuscript, _, _ = data_pack
    plot = s['patterns']['editorial']['layers'][-2]
    plot['palette'] = ['accent', 'ink']
    data = {'categories': ['Phone', 'Desk', 'Web'], 'series': [
        {'name': 'Requests', 'values': [48, 64, 88]}, {'name': 'Bookings', 'values': [30, 45, 44]}], 'unit': 'requests'}
    page = {'id': 'channels', 'pattern': 'editorial', 'slots': {
        **manuscript['chapters'][0]['fields'], 'chart': json.dumps(data)}}
    path = tmp_path / 'chart.pptx'
    write_pptx(s, [page], {}, None, path)
    chart = next(x.chart for x in Presentation(path).slides[0].shapes if x.has_chart)
    assert chart.chart_title.text_frame.text == 'requests'
    assert chart.value_axis.major_unit == 22.5
    assert chart.value_axis._element.xpath('./c:crosses')[0].get('val') == 'max'
    assert [x.name for x in chart.series] == ['Requests', 'Bookings']
    assert chart.has_legend and not chart.plots[0].vary_by_categories
    html = chart_html(data, config(plot, s))
    # Horizontal native legends display series in reverse order; both HTML paths match that order and color.
    assert html.index('>Bookings</text>') < html.index('>Requests</text>')
    assert html.count('>requests</text>') == 1


@pytest.fixture(params=['bar', 'line'])
def native_chart(request, data_pack, tmp_path):
    system, manuscript, _, _ = data_pack
    layer = system['patterns']['editorial']['layers'][-2]
    layer['chart_type'] = request.param
    data = {**CHART, 'series': [{'name': 'Adoption', 'values': [78, None, 88.125]}], 'unit': 'requests'}
    page = {'id': 'results', 'pattern': 'editorial', 'slots': {
        **manuscript['chapters'][0]['fields'], 'chart': json.dumps(data)}}
    path = tmp_path / 'chart.pptx'
    write_pptx(system, [page], {}, None, path)
    deck = Presentation(path)
    shape = next(shape for shape in deck.slides[0].shapes if shape.has_chart)
    return shape, [round(dimension * percentage / 100) for dimension, percentage in
                   zip((deck.slide_width, deck.slide_height) * 2, layer['box'])]


def test_native_chart_formats_integers_and_fractions(native_chart):
    shape, _ = native_chart
    chart = shape.chart
    formats = chart._chartSpace.xpath('.//c:valAx/c:numFmt | .//c:dLbls/c:numFmt')
    assert [dict(element.attrib) for element in formats] == [
        {'formatCode': 'General', 'sourceLinked': '0'},
        {'formatCode': 'General', 'sourceLinked': '0'},
    ]
    assert list(chart.series[0].values) == [78, None, 88.125]
    assert chart.value_axis.major_unit == 22.5


def test_native_chart_unit_reserves_space_within_layer(native_chart):
    shape, bounds = native_chart
    chart = shape.chart
    assert [shape.left, shape.top, shape.width, shape.height] == bounds
    assert chart.chart_title.text_frame.text == 'requests'
    title = chart.chart_title._element
    assert not title.xpath('./c:layout/c:manualLayout')
    assert title.xpath('./c:overlay')[0].get('val') == '0'
    assert chart._chartSpace.xpath('.//c:legend/c:overlay')[0].get('val') == '0'


def test_printed_surface_preserves_quantitative_geometry_and_reports_native_gap(data_pack, tmp_path):
    from data_layers import chart_html, config
    s, manuscript, _, _ = data_pack
    plot = s['patterns']['editorial']['layers'][-2]
    data = {'categories': ['Zero', 'Missing', 'Measured'], 'series': [
        {'name': 'Recorded', 'values': [0, None, 72]},
        {'name': 'Complete', 'values': [0, 30, 56]}], 'unit': 'handovers'}
    plot['palette'] = ['ink', 'accent']
    flat = ET.fromstring(chart_html(data, config(plot, s)).split('</svg>')[0] + '</svg>')
    plot['chart_finish'] = 'printed'
    printed = ET.fromstring(chart_html(data, config(plot, s)).split('</svg>')[0] + '</svg>')
    def bars(svg):
        return { (r.get('data-series'), r.get('data-category')):
                 [float(r.get(k)) for k in ('x', 'y', 'width', 'height')]
                 for r in svg.iter('rect') if 'data-series' in r.attrib }
    assert bars(printed) == bars(flat)
    assert len(bars(printed)) == 5 and bars(printed)[('0', '0')][2] == 0
    assert ('0', '1') not in bars(printed)  # Missing is not painted as a zero.
    assert [t.text for t in flat.iter('text')] == [t.text for t in printed.iter('text')]
    assert len(list(printed.iter('mask'))) == 1 and not list(flat.iter('mask'))
    assert check_system(s)
    altered = deepcopy(s)
    altered['patterns']['editorial']['layers'][-2]['chart_finish'] = 'flat'
    assert 'plot: chart finish changed' in check_inherited_layout(s, altered, {
        'source_pattern': 'editorial', 'production_pattern': 'editorial', 'layers': {'plot': {}}})
    page = {'id': 'results', 'pattern': 'editorial', 'slots': manuscript['chapters'][0]['fields']}
    with pytest.raises(ValueError, match='native PPTX fidelity is not implemented'):
        write_pptx(s, [page], {}, None, tmp_path/'unsupported.pptx')
    plot['chart_type'] = 'line'
    with pytest.raises(ValueError, match='bar charts only'):
        config(plot, s)
