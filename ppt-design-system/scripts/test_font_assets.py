from copy import deepcopy
from hashlib import sha256
import json

import pytest

from design_replay import font_styles
from package_design import check_directory, check_zip
from test_design_replay import design_system
from test_data_layers import data_pack


def test_registered_fonts_keep_license_and_hash_guards_in_directory_and_zip(data_pack, tmp_path):
    _, _, _, args = data_pack
    assets = args.pack/'assets'
    # Header fixture tests registration only; real font rendering is a separate browser check.
    font = b'\x00\x01\x00\x00font-registration-fixture'
    license = b'License evidence for this synthetic registration fixture only.'
    (assets/'test.ttf').write_bytes(font); (assets/'license.txt').write_bytes(license)
    face = dict(family='Fixture Typeface', file='test.ttf', sha256=sha256(font).hexdigest(), weight=400, style='normal',
                license='Fixture only', license_file='license.txt', license_sha256=sha256(license).hexdigest(),
                source_url='https://example.org/font', distribution_basis='Registration test only; no redistributable font claim')
    file = assets/'assets-manifest.json'; manifest=json.loads(file.read_text());manifest['font_faces']=[face]
    file.write_text(json.dumps(manifest))
    assert 'data:font/ttf;base64,' in font_styles(assets)
    from base64 import b64encode
    assert b64encode(license).decode() in font_styles(assets)
    archive=tmp_path/'fonts.zip'
    assert check_directory(args.pack, archive)==[]
    assert check_zip(archive)==[]
    (assets/'test.ttf').write_bytes(font+b'changed')
    assert any('SHA-256' in error for error in check_directory(args.pack, None))
    with pytest.raises(ValueError,match='SHA-256'):
        font_styles(assets)
    (assets/'test.ttf').write_bytes(font)
    for patch in [{'family':'</style>'}, {'file':'../outside.ttf'}, {'source_url':'file:///font'}, {'license_file':''}]:
        manifest['font_faces']=[{**face,**patch}];file.write_text(json.dumps(manifest))
        with pytest.raises((ValueError,OSError)):
            font_styles(assets)
