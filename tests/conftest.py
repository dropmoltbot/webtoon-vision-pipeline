"""Synthetic test assets: generated locally, never copied from a chapter."""
import string
from pathlib import Path
from types import SimpleNamespace

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from PIL import Image


@pytest.fixture(scope='session')
def font_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp('font') / 'synthetic-test.ttf'
    glyphs = {}
    metrics = {}
    names = ['.notdef', 'space'] + list(string.ascii_uppercase) + list(string.digits) + ['period', 'exclam', 'question', 'hyphen']
    for index, name in enumerate(names):
        pen = TTGlyphPen(None)
        if name != 'space':
            pen.moveTo((90, 0)); pen.lineTo((90, 700)); pen.lineTo((410, 700)); pen.lineTo((410, 0)); pen.closePath()
        glyphs[name] = pen.glyph()
        metrics[name] = (580 if name == 'space' else 640, 40)
    cmap = {32: 'space', 33: 'exclam', 45: 'hyphen', 46: 'period', 63: 'question'}
    for character in string.ascii_uppercase + string.digits:
        cmap[ord(character)] = character
    fb = FontBuilder(1000)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'SyntheticWVTest', 'styleName': 'Regular'})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(path)
    return path


@pytest.fixture
def chapter_dir(tmp_path: Path):
    root = tmp_path / 'chapter'
    pages = root / 'fr_pages'
    pages.mkdir(parents=True)
    for page in range(2):
        image = Image.new('RGB', (400, 260), '#f4f3ed')
        image.save(root / f'{page}.jpg')
        image.save(pages / f'{page}.jpg')
    for path in [root / 'cover.jpg', root / 'credits.jpg']:
        Image.new('RGB', (90, 140), '#e6e9e8').save(path)
    return root


@pytest.fixture
def fake_config(chapter_dir: Path, font_path: Path):
    return SimpleNamespace(
        slug='test-fr',
        workdir=chapter_dir,
        page_base_url='',
        page_count=2,
        base_url='',
        completions_url='https://protected.invalid/chat/completions',
        key_env='WVP_TEST_SYNTHETIC_KEY',
        vision_model='synthetic-vision-v1',
        qa_model='synthetic-qa-v1',
        dialogue_font=font_path,
        shout_font=font_path,
        lama_model=Path('/nonexistent/model.pt'),
        cover=chapter_dir / 'cover.jpg',
        credits=chapter_dir / 'credits.jpg',
        output_zip=chapter_dir.parent / 'out' / 'test_FR.zip',
        max_workers=2,
        max_tokens=4000,
        allow_local_http=False,
    )
