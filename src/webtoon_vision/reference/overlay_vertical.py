"""Redraw a small vertical CJK panel with horizontal French lettering on a rotated canvas.

The original material is retained through LaMa inpainting; the text is laid out
on the rotated canvas using the same no-overflow fitter as speech balloons.
"""
import sys, math, os
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(__file__))
import lettering as bl
from lettering import line_x

_MODEL = None


def apply_vertical_block(im, box, french, font_path=os.environ.get('WVP_DIALOGUE_FONT', '/opt/webtoon/AnimeAce.ttf')):
    global _MODEL
    x0, y0, x1, y1 = map(int, box)
    if not (0 <= x0 < x1 <= im.width and 0 <= y0 < y1 <= im.height):
        raise ValueError(f'invalid vertical box {box} for {im.size}')
    crop = im.crop((x0, y0, x1, y1)).convert('RGB')
    gray = np.asarray(crop.convert('L'))
    mask = Image.fromarray(((gray < 170) * 255).astype('uint8'), 'L').filter(ImageFilter.MaxFilter(3))
    if _MODEL is None:
        _MODEL = torch.jit.load(os.environ.get('WVP_LAMA_MODEL', '/opt/webtoon/big-lama.pt'), map_location='cpu')
        _MODEL.eval()
    arr = np.asarray(crop).astype('float32') / 255.0
    ma = np.asarray(mask).astype('float32') / 255.0
    h, w = ma.shape
    ph, pw = (8 - h % 8) % 8, (8 - w % 8) % 8
    arr = np.pad(arr, ((0, ph), (0, pw), (0, 0)), mode='reflect')
    ma = np.pad(ma, ((0, ph), (0, pw)))
    with torch.no_grad():
        out = _MODEL(torch.from_numpy(arr.transpose(2, 0, 1))[None], torch.from_numpy(ma)[None, None])
    result = (out[0].permute(1, 2, 0).clamp(0, 1).numpy() * 255).astype('uint8')
    cleaned = Image.fromarray(result).crop((0, 0, w, h))

    # Right-hand CJK column becomes the first top-to-bottom French line.
    canvas = cleaned.rotate(90, expand=True)
    text = ' '.join(french.replace('\n', ' ').split())
    # A tiny historical panel needs 4px guards, not the speech-balloon 8px.
    # Restore the shared constant immediately after this layout calculation.
    old_pad = bl.PAD
    bl.PAD = 4
    try:
        font, lines, leading, top = bl.fit(text, canvas.width, canvas.height, font_path, None, max_size=20)
        draw = ImageDraw.Draw(canvas)
        ink = (0, 0, 0) if float(np.median(np.asarray(cleaned.convert('L')))) >= 110 else (255, 255, 255)
        y = top
        for line in lines:
            x = line_x(font, line, canvas.width, None, y, canvas.height)
            draw.text((x, y), line, font=font, fill=ink)
            y += leading
    finally:
        bl.PAD = old_pad
    im.paste(canvas.rotate(-90, expand=True), (x0, y0))
    return {'lines': lines, 'leading': leading, 'font_size': font.size, 'ink': ink, 'box': box}
