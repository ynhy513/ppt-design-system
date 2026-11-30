"""Optional renderer integration: skip when LibreOffice/pdfplumber are unavailable."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData

from native_deck import write_pptx


def test_native_text_anchors_in_real_render(tmp_path):
    pdfplumber = pytest.importorskip('pdfplumber')
    executable = shutil.which('soffice')
    if executable is None:
        pytest.skip('LibreOffice is unavailable; native anchors remain unverified')
    layers = [dict(kind='text', id=anchor, value=anchor.title()+' anchor\nSecond line', box=[3+i*32,20,28,60],
                   type='body', ink='ink', align='left', vertical_align=anchor)
              for i, anchor in enumerate(['top','middle','bottom'])]
    system = {'tokens': {'colors': {'paper': '#FFFFFF', 'ink': '#222222'},
        'type': {'body': {'font': 'Arial, sans-serif', 'size': 2, 'weight': 400, 'leading': 1.2}}},
        'families': {'main': {}}, 'patterns': {'anchors': {'family': 'main', 'background': 'paper', 'layers': layers}}}
    output = tmp_path/'anchors.pptx'
    write_pptx(system, [{'id': 'p1', 'pattern': 'anchors', 'slots': {}}], {}, None, output)
    subprocess.run([executable, '--headless', '--convert-to', 'pdf', '--outdir', str(tmp_path), str(output)],
                   check=True, capture_output=True, timeout=90)
    with pdfplumber.open(output.with_suffix('.pdf')) as pdf:
        words = pdf.pages[0].extract_words()
        tops = [next(w['top'] for w in words if w['text'] == name) for name in ['Top','Middle','Bottom']]
        assert tops[0] < tops[1] < tops[2]
        assert tops[2] - tops[0] > pdf.pages[0].height * .45
        second = min(w['top'] for w in words if w['text'] == 'Second')
        assert abs(second - tops[0] - 19.2*1.2) < .2


def test_native_chart_render_and_data_edit(tmp_path):
    pdfplumber = pytest.importorskip('pdfplumber')
    executable = shutil.which('soffice')
    if executable is None:
        pytest.skip('LibreOffice is not installed; native visual compatibility remains unverified')
    data = {'categories': ['Focus', 'Studio', 'Meeting', 'Workshop'], 'series': [
        {'name': 'Requests', 'values': [48, 64, 88, 72]}, {'name': 'Bookings', 'values': [30, 45, 44, 56]}], 'unit': 'requests'}
    system = {'tokens': {'colors': {'paper': '#FFFFFF', 'ink': '#202020', 'accent': '#F76902', 'rule': '#CCCCCC'},
        'type': {'data': {'font': 'Arial, sans-serif', 'size': 2, 'weight': 400, 'leading': 1.05}},
        'strokes': {'fine': 1}, 'radii': {}}, 'families': {'main': {}}, 'patterns': {}}
    for kind in ['bar', 'line']:
        system['patterns'][kind] = {'family': 'main', 'background': 'paper', 'layers': [
            {'kind': 'chart', 'id': 'data', 'slot': 'data', 'chart_type': kind, 'box': [6, 20, 88, 65],
             'type': 'data', 'ink': 'ink', 'fill': 'paper', 'stroke': 'rule', 'weight': 'fine', 'palette': ['accent', 'ink']}]}
    trend = {'categories': ['W1', 'W2', 'W3', 'W4', 'W5', 'W6'], 'series': [
        {'name': 'Completion', 'values': [52, 61, None, 64, 72, 78]}], 'unit': '%'}
    output = tmp_path / 'charts.pptx'
    write_pptx(system, [{'id': kind, 'pattern': kind, 'slots': {'data': json.dumps(d)}}
                         for kind, d in [('bar', data), ('line', trend)]], {}, None, output)
    def convert(path):
        subprocess.run([executable, '--headless', '--convert-to', 'pdf', '--outdir', str(tmp_path), str(path)],
                       check=True, capture_output=True, text=True, timeout=90)
        return pdfplumber.open(path.with_suffix('.pdf'))
    with convert(output) as pdf:
        words = pdf.pages[0].extract_words()
        exact = lambda text: [w for w in words if w['text'] == text]
        assert len(exact('requests')) == 1
        assert exact('Bookings')[0]['x0'] < exact('Requests')[0]['x0']
        assert exact('0')[0]['top'] > exact('Workshop')[0]['bottom']
        assert all(exact(cat) for cat in data['categories'])
        assert all(exact(x) for x in ['0', '22.5', '45', '67.5', '90', '48', '64', '88', '30', '44'])
        bars = [r for r in pdf.pages[0].rects if r['fill'] and r.get('non_stroking_color') in
                [(0.968627451, 0.4117647059, 0.0078431373), (0.1254901961,)*3]]
        assert len(bars) >= 8
        for word in [w for w in words if w['text'] in ['48', '64', '88', '30', '45', '44']]:
            assert not any(min(word['x1'], r['x1'])-max(word['x0'], r['x0']) > 1 and
                           min(word['bottom'], r['bottom'])-max(word['top'], r['top']) > 1 for r in bars)
        for value in ['48', '64', '88', '30', '44']:
            assert len(exact(value)) == 1
        assert pdf.pages[1].extract_text().count('%') == 1
        assert 'Completion' in pdf.pages[1].extract_text()
        assert all(x in pdf.pages[1].extract_text().split() for x in ['0', '25', '50', '75', '100', 'W3'])
    deck = Presentation(output)
    chart = deck.slides[0].shapes[0].chart
    assert list(deck.slides[1].shapes[0].chart.series[0].values) == trend['series'][0]['values']
    replacement = CategoryChartData(); replacement.categories = data['categories']
    replacement.add_series('Requests', [50, 64, 88, 72]); replacement.add_series('Bookings', [30, 45, 44, 56])
    chart.replace_data(replacement)
    changed = tmp_path / 'edited.pptx'; deck.save(changed)
    assert Presentation(changed).slides[0].shapes[0].chart.series[0].values[0] == 50
    with convert(changed) as pdf:
        values = pdf.pages[0].extract_text().split()
        assert '50' in values and '48' not in values
        assert all(cat in values for cat in data['categories'])
