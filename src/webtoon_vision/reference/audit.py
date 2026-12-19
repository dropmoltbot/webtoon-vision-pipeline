import os
"""Pre-render diagnostics for a webtoon chapter workspace (read-only, no rendering).

Usage: python3.12 preflight_scan.py /tmp/chN

Reports, for the chapter's bubbles.json + fr.json + page JPEGs:
  * fr.json keys missing for non-skip dialogue (would render nothing)
  * OCR duplicate bubbles (overlap > 50% of the smaller box, text similarity > 0.7)
  * watermark-like bubbles (.com / asura / flame / discord) that should stay as art
  * tiny or too-short bubbles the fitter will skip (box < 60x40, fr <= 3 chars)
  * dark bubbles (median < 110) and mixed backgrounds (> 25% light pixels) -> white ink + halo
  * vertical candidates (height > 3.5*width, width < 130) needing explicit routing
  * English residue in the fr values of ACTIVE bubbles (2+ EN stopwords)
  * glyphs absent from the Anime Ace cmaps (they render as '?')

Exit code 1 if a blocking defect is found (missing fr key, duplicate candidate,
odd glyph, or vertical text still routed to the horizontal fitter).
Run it BEFORE each render so page-render time is not wasted on a broken chapter.
"""
import difflib
import json
import re
import sys
from pathlib import Path

FONT = os.environ.get('WVP_DIALOGUE_FONT', '/opt/webtoon/AnimeAce.ttf')
FONT3 = os.environ.get('WVP_SHOUT_FONT', '/opt/webtoon/AnimeAce-Bold.ttf')
EXTRA_OK = 'ŒœÆæ«»—–’‘“”…Çç'
EN_STOP = ('THE', 'YOU', 'IS', 'THAT', 'AND', 'WHAT', 'THIS', 'NOT', 'ARE')


def norm(t):
    return re.sub(r'[^a-z0-9]', '', t.lower())


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def font_cmap():
    try:
        from fontTools.ttLib import TTFont
        cm = set(TTFont(FONT).getBestCmap() or set()) | set(TTFont(FONT3).getBestCmap() or set())
        return cm
    except Exception as exc:  # fontTools or fonts absent -> skip the check
        print('  (glyph check skipped:', exc, ')')
        return None


def main(wp: str) -> int:
    p = Path(wp)
    bubbles = json.loads((p / 'bubbles.json').read_text())
    fr = json.loads((p / 'fr.json').read_text()) if (p / 'fr.json').exists() else {}
    blocking = []

    # --- missing translations -------------------------------------------------
    missing = [i for i, b in enumerate(bubbles)
               if not b.get('skip') and b['text'] not in fr]
    print('missing fr keys:', len(missing), missing[:8])
    if missing:
        blocking.append('missing fr keys')

    # --- duplicate OCR bubbles ------------------------------------------------
    dup = []
    for i, a in enumerate(bubbles):
        if a.get('skip'):
            continue
        A = a['box']
        for j in range(i + 1, len(bubbles)):
            b = bubbles[j]
            if b.get('skip') or b['page'] != a['page']:
                continue
            B = b['box']
            ix0, iy0 = max(A[0], B[0]), max(A[1], B[1])
            ix1, iy1 = min(A[2], B[2]), min(A[3], B[3])
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            inter = (ix1 - ix0) * (iy1 - iy0)
            small = min((A[2] - A[0]) * (A[3] - A[1]), (B[2] - B[0]) * (B[3] - B[1]))
            if small and inter / small > 0.5 and sim(a['text'], b['text']) > 0.7:
                dup.append((i, j, a['page'], round(inter / small, 2), round(sim(a['text'], b['text']), 2)))
    print('duplicate pairs:', len(dup), dup[:10])
    if dup:
        blocking.append('duplicate candidates (inspect source crops before merging; keep complete transcription)')

    # --- watermarks -----------------------------------------------------------
    wm = [(i, b['text'][:32]) for i, b in enumerate(bubbles)
          if not b.get('skip') and any(k in b['text'].lower() for k in ('.com', 'asura', 'flame', 'discord'))]
    print('watermark-like:', len(wm), wm[:6])

    # --- tiny / short ---------------------------------------------------------
    tiny = []
    for i, b in enumerate(bubbles):
        if b.get('skip'):
            continue
        w = b['box'][2] - b['box'][0]
        h = b['box'][3] - b['box'][1]
        if w < 60 or h < 40 or len(str(fr.get(b['text'], '')).strip()) <= 3:
            tiny.append((i, b['box'], str(fr.get(b['text'], ''))[:18]))
    print('tiny/short (fitter will skip):', len(tiny), tiny[:8])

    # --- dark / mixed backgrounds --------------------------------------------
    dark = mixed = 0
    mixed_list = []
    cache = {}
    try:
        import numpy as np
        from PIL import Image
        for i, b in enumerate(bubbles):
            if b.get('skip'):
                continue
            A = b['box']
            if A[2] - A[0] < 80 or A[3] - A[1] < 40:
                continue
            pg = b['page']
            if pg not in cache:
                cache[pg] = Image.open(p / f'{pg}.jpg').convert('L')
            a = np.asarray(cache[pg].crop(tuple(map(int, A))))
            if a.size and float(np.median(a)) < 110:
                dark += 1
                light = float((a > 200).mean())
                if light > 0.25:
                    mixed += 1
                    mixed_list.append((i, pg, round(light, 2)))
        print('dark bubbles:', dark, '| mixed background:', mixed, mixed_list[:8])
    except Exception as exc:
        print('  (luminance check skipped:', exc, ')')

    # --- vertical text ------------------------------------------------------
    # A horizontal fitter cannot typeset these reliably: route each active one
    # to vertical.json, or explicitly skip it if inspection proves it is art.
    vertical = [(i, b['page'], b['box'], b['text'][:24])
                for i, b in enumerate(bubbles)
                if not b.get('skip')
                and b['box'][2] - b['box'][0] < 130
                and b['box'][3] - b['box'][1] > 3.5 * (b['box'][2] - b['box'][0])]
    print('vertical candidates (vertical.json or intentional skip required):',
          len(vertical), vertical[:8])
    if vertical:
        blocking.append('vertical text must not enter the horizontal fitter')

    # --- English residue ------------------------------------------------------
    # Skipped bubbles can leave unused OCR-only translations in fr.json; those
    # do not affect the rendered page and must not create false positives.
    active_fr_keys = {b['text'] for b in bubbles if not b.get('skip')}
    res = [k for k, v in fr.items()
           if k in active_fr_keys and sum(w in v.upper().split() for w in EN_STOP) >= 2]
    print('english residue suspects (active bubbles):', len(res))
    for k in res[:8]:
        print('   ', fr[k][:90])

    # --- glyphs outside the fonts -------------------------------------------
    cm = font_cmap()
    if cm is not None:
        odd = {}
        for v in fr.values():
            for ch in v:
                if ord(ch) >= 128 and ch not in EXTRA_OK and ord(ch) not in cm:
                    odd[ch] = odd.get(ch, 0) + 1
        print('glyphs outside Anime Ace cmap:', odd)
        if odd:
            blocking.append('odd glyphs would render as ?')

    if blocking:
        print('BLOCKING:', '; '.join(blocking))
        return 1
    print('PREFLIGHT OK')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: preflight_scan.py /tmp/chN')
    sys.exit(main(sys.argv[1]))
