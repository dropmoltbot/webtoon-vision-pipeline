"""Shape-aware comic lettering.

Never return an overflowing single-line fallback. Fail closed instead.
Use original bubble geometry; row intervals keep asymmetric bubbles safe.
"""
import math
from functools import lru_cache

import cv2
import numpy as np
from PIL import ImageFont

PAD = 8


class LayoutError(RuntimeError):
    pass


class RowBands(list):
    def __init__(self, lefts, rights):
        self.lefts = lefts
        self.rights = rights
        super().__init__([max(0, r-l+1) for l, r in zip(lefts, rights)])


@lru_cache(maxsize=512)
def font_at(path, size):
    return ImageFont.truetype(path, size)


def interior(gray, box, margin=70):
    x0, y0, x1, y1 = map(int, box)
    if x1 <= x0 or y1 <= y0:
        return None
    cx0, cy0 = max(0, x0-margin), max(0, y0-margin)
    cx1, cy1 = min(gray.width, x1+margin), min(gray.height, y1+margin)
    if cx1 <= cx0 or cy1 <= cy0:
        return None
    c = np.asarray(gray.crop((cx0, cy0, cx1, cy1)))
    bx0, by0 = max(0, x0-cx0), max(0, y0-cy0)
    bx1, by1 = min(c.shape[1], x1-cx0), min(c.shape[0], y1-cy0)
    sub = c[by0:by1, bx0:bx1]
    if not sub.size:
        return None
    sy, sx = np.unravel_index(np.argmax(sub), sub.shape)
    sy, sx = int(sy+by0), int(sx+bx0)
    if int(c[sy, sx]) < 140:
        return None
    binary = (c >= int(c[sy, sx])-50).astype(np.uint8)
    cv2.floodFill(binary, None, (sx, sy), 2, flags=4)
    region = (binary == 2).astype(np.uint8)
    if int(region.sum()) < .35 * (x1-x0)*(y1-y0):
        return None
    # Restore holes made by the original black lettering, not bubble edges.
    contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(region)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    yy, xx = np.where(filled)
    if not len(xx):
        return None
    minx, maxx, miny, maxy = int(xx.min()), int(xx.max()), int(yy.min()), int(yy.max())
    if (maxx-minx+1)*(maxy-miny+1) > 6 * (x1-x0)*(y1-y0):
        return None
    lefts, rights = [], []
    for row in filled[miny:maxy+1, minx:maxx+1]:
        xs = np.flatnonzero(row)
        if not len(xs):
            lefts.append(1); rights.append(0)
            continue
        # If the row is disconnected, only use its widest contiguous segment.
        gaps = np.flatnonzero(np.diff(xs) > 1)
        starts = np.r_[0, gaps+1]
        ends = np.r_[gaps, len(xs)-1]
        best = int(np.argmax(xs[ends]-xs[starts]))
        lefts.append(int(xs[starts[best]])); rights.append(int(xs[ends[best]]))
    return (minx+cx0, miny+cy0, maxx+cx0+1, maxy+cy0+1), RowBands(lefts, rights)


def ink_for(gray, box, threshold=110):
    """Pick lettering colour from the ORIGINAL background luminance.

    Dark narration boxes carry white text: drawing black there is invisible.
    Returns white ink for dark interiors, black otherwise.
    """
    x0, y0, x1, y1 = map(int, box)
    if x1 <= x0 or y1 <= y0:
        return (0, 0, 0)
    a = np.asarray(gray.crop((x0, y0, x1, y1)))
    if a.size == 0:
        return (0, 0, 0)
    return (255, 255, 255) if float(np.median(a)) < threshold else (0, 0, 0)


def _interval(rows, top, bottom, width, height):
    lo, hi = math.floor(top), math.ceil(bottom)
    if lo < PAD or hi > height-PAD or hi <= lo:
        return None
    if rows is None:
        return PAD, width-PAD
    if hi > len(rows) or any(v <= 0 for v in rows[lo:hi]):
        return None
    if isinstance(rows, RowBands):
        left = max(rows.lefts[lo:hi])+PAD
        right = min(rows.rights[lo:hi])+1-PAD
    else:
        available = min(rows[lo:hi])-2*PAD
        left, right = (width-available)/2, (width+available)/2
    return (left, right) if right > left else None


def line_x(font, line, width, rows, y, height):
    x0, y0, x1, y1 = font.getbbox(line)
    interval = _interval(rows, y+y0, y+y1+1, width, height)
    if interval is None or x1-x0 > interval[1]-interval[0]+.01:
        raise LayoutError('glyph bounds outside safe bubble interior')
    return (interval[0]+interval[1]-(x1-x0))/2-x0


def _wrap(text, font, max_width):
    lines, current = [], ''
    for word in text.split():
        candidate = (current+' '+word).strip()
        if font.getlength(candidate) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            if font.getlength(word) > max_width:
                return None
            current = word
    if current:
        lines.append(current)
    return lines


def fit(text, w, h, fpath, rows, max_size=None):
    w, h = int(w), int(h)
    if w <= 2*PAD or h <= 2*PAD or not text.strip():
        raise LayoutError(f'invalid text region {w}x{h}')
    base = min(w, max(rows)) if rows else w
    ceiling = 110 if max_size is None else int(max_size)
    for size in range(min(ceiling, max(20, int(h*1.1))), 7, -1):
        font = font_at(fpath, size)
        ascent, descent = font.getmetrics()
        lh = math.ceil((ascent+descent)*1.14)
        seen = set()
        for frac in (1., .92, .84, .76, .68, .6, .52):
            max_width = int(base*frac)-2*PAD
            if max_width < 10:
                continue
            lines = _wrap(text, font, max_width)
            if not lines or tuple(lines) in seen:
                continue
            seen.add(tuple(lines))
            bounds = [font.getbbox(line) for line in lines]
            min_y = min(i*lh+b[1] for i, b in enumerate(bounds))
            max_y = max(i*lh+b[3]+1 for i, b in enumerate(bounds))
            low, high = math.ceil(PAD-min_y), math.floor(h-PAD-max_y)
            if high < low:
                continue
            center = int(round((h-max_y-min_y)/2))
            tops = sorted(range(low, high+1), key=lambda top: abs(top-center))
            for top in tops:
                valid = True
                for i, (line, bbox) in enumerate(zip(lines, bounds)):
                    interval = _interval(rows, top+i*lh+bbox[1], top+i*lh+bbox[3]+1, w, h)
                    if interval is None or bbox[2]-bbox[0] > interval[1]-interval[0]:
                        valid = False
                        break
                if valid:
                    return font, lines, lh, top
    raise LayoutError(f'text cannot fit safely inside {w}x{h}: {text[:100]}')
