"""Actual local OCR + CPU-render smoke run on a synthetic two-page scene.

No provider, API key, inbound secrets or downloaded artwork are needed. Font and
LaMa paths are supplied explicitly. This is an engineering visual smoke test,
not evidence that a real chapter has been translated or visually approved.

Example from a local clone (do NOT put outputs inside the repository):
  python tools/offline_smoke.py --workspace ../work/render-smoke \
    --font /path/your-dialogue.ttf --bold-font /path/your-bold.ttf \
    --lama /path/big-lama.pt --archive-dir ../renders
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import runpy
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from webtoon_vision.archive import build_archive
from webtoon_vision.reference import __file__ as REFERENCE_FILE
from webtoon_vision.store import atomic_json, bubbles


def make_images(directory: Path, font_file: str):
    page = Image.new('RGB', (800, 1180), 'white')
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype(font_file, 34)
    for text, box, offset in [('FIRST TEST', (60, 90, 390, 280), 35), ('SECOND BOX', (430, 360, 760, 555), 40)]:
        draw.ellipse(box, fill='white', outline='#15252d', width=5)
        bounds = draw.textbbox((0, 0), text, font=font)
        draw.text(((box[0]+box[2]-bounds[2])/2, (box[1]+box[3])/2 + offset), text, font=font, fill='#101010')
    page.save(directory / '0.jpg', quality=93)
    dark = Image.new('RGB', (800, 1180), '#f5f1de')
    draw = ImageDraw.Draw(dark)
    box = (70, 105, 410, 365)
    draw.rectangle(box, fill='#0c1117')
    for index, word in enumerate(['DARK', 'NARRATION', 'BOX']):
        dim = draw.textbbox((0, 0), word, font=font)
        draw.text((240-dim[2]/2, 155 + index*67), word, font=font, fill='#f5ffff')
    box = (470, 580, 745, 790)
    draw.ellipse(box, fill='white', outline='#18283a', width=4)
    dim = draw.textbbox((0, 0), 'LIGHT BOX', font=font)
    draw.text(((470+745-dim[2])/2, (580+790)/2+30), 'LIGHT BOX', font=font, fill='#101010')
    dark.save(directory / '1.jpg', quality=93)


def main() -> int:
    parser = argparse.ArgumentParser(description='Synthetic local OCR + actual renderer smoke test')
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--font', required=True, type=Path)
    parser.add_argument('--bold-font', required=True, type=Path)
    parser.add_argument('--lama', type=Path)
    parser.add_argument('--archive-dir', type=Path, required=True)
    args = parser.parse_args()
    for label, path in [('font', args.font), ('bold font', args.bold_font)]:
        if not path.is_file():
            parser.error(f'{label} not found: {path}')
    if args.lama and not args.lama.is_file():
        parser.error(f'LaMa model not found: {args.lama}')
    repo = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True, check=False)
    if repo.returncode == 0:
        root = Path(repo.stdout.strip()).resolve()
        for path in (args.workspace.resolve(), args.archive_dir.resolve()):
            if path == root or root in path.parents:
                parser.error('Synthetic output must stay outside the public Git root')
    wp = args.workspace.expanduser().resolve()
    wp.mkdir(parents=True, exist_ok=True)
    if any(wp.glob('[0-9]*.jpg')):
        parser.error('Use a fresh empty workspace to ensure your smoke is generated from this fixture')
    make_images(wp, str(args.font))
    environment = {
        'PATH': os.environ.get('PATH', '/usr/bin'),
        'HOME': os.environ.get('HOME', ''),
        'LANG': os.environ.get('LANG', 'C.UTF-8'),
        'TMPDIR': os.environ.get('TMPDIR', '/tmp'),
        'PYTHONUNBUFFERED': '1',
        'WVP_WORKDIR': str(wp),
        'WVP_PAGE_COUNT': '2',
        'WVP_PAGE_BASE_URL': '',
        'WVP_LOCAL_IMAGES': '1',
        'WVP_DIALOGUE_FONT': str(args.font),
        'WVP_SHOUT_FONT': str(args.bold_font),
        'WVP_LAMA_MODEL': str(args.lama) if args.lama else '',
    }
    reference = Path(REFERENCE_FILE).parent
    os.environ.update(environment)
    print('STAGE actual RapidOCR on synthetic scenes', flush=True)
    runpy.run_path(str(reference / 'legacy_renderer.py'), run_name='__main__')
    detections = bubbles(wp / 'bubbles.json')
    translated = {}
    for i, entry in enumerate(detections):
        if not entry.get('skip'):
            translated[entry['text']] = 'TEXTE FRANÇAIS LISIBLE' if i % 2 == 0 else 'AUTRE BOÎTE FRANÇAISE'
    if not translated:
        raise RuntimeError('OCR produced no usable boxes in this synthetic scene')
    atomic_json(wp / 'fr.json', translated)
    atomic_json(wp / 'fr.before_qa.json', translated)
    subprocess.run([sys.executable, str(reference / 'audit.py'), str(wp)], env=environment, check=True)
    print('STAGE actual shape-aware CPU rendering', flush=True)
    runpy.run_path(str(reference / 'legacy_renderer.py'), run_name='__main__')
    rendered = sorted((wp / 'fr_pages').glob('*.jpg'), key=lambda p: int(p.stem))
    if len(rendered) != 2:
        raise RuntimeError(f'Expected two rendered pages, got {len(rendered)}')
    for path in rendered:
        with Image.open(path) as im:
            im.verify()
    print('STAGE verified ZIP', flush=True)
    wrapper = Image.new('RGB', (260, 400), '#1c3948')
    wrapper.save(wp / '_cover.jpg')
    wrapper.save(wp / '_credits.jpg')
    archive = build_archive('smoke-fr', wp / 'fr_pages', wp / '_cover.jpg', wp / '_credits.jpg', args.archive_dir / 'smoke_FR.zip')
    with zipfile.ZipFile(archive['archive']) as proof, proof.open(proof.namelist()[1]) as sample:
        preview = wp / 'native_preview.jpg'
        preview.write_bytes(sample.read())
    assert hashlib.sha256(Path(archive['archive']).read_bytes()).hexdigest() == archive['sha256']
    # A separate crop is saved for HUMAN/DEFAULT-VISION review, never auto-published.
    sample_img = Image.open(preview).convert('RGB')
    sample_img.crop((20, 45, min(780, sample_img.width), min(620, sample_img.height))).save(wp / 'native_crop.jpg')
    summary = {key: archive[key] for key in ('archive', 'entries', 'bytes', 'sha256')}
    summary.update({'detected_boxes': len(detections), 'rendered_pages': len(rendered), 'visual_review_required': True,
                    'crop_for_local_review': str(wp / 'native_crop.jpg'), 'provider_used': False, 'artwork_synthetic': True})
    atomic_json(wp / 'smoke-summary.json', summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
