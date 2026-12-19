"""CPU OCR, clustering and rendering reference.

This executable needs an explicit local config via WVP_* environment variables.
No network inference provider, API key, chapter URL or artwork is embedded.
"""
import json, os, re, time, urllib.request
import sys
from collections import deque
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from rapidocr_onnxruntime import RapidOCR
from fontTools.ttLib import TTFont
sys.path.insert(0, os.path.dirname(__file__))
from lettering import fit as safe_fit, interior as safe_interior, ink_for as safe_ink, line_x, LayoutError

BASE = os.environ.get('WVP_PAGE_BASE_URL', '')
WP = os.environ.get('WVP_WORKDIR', '.')
os.makedirs(WP, exist_ok=True)
PAGES = int(os.environ.get('WVP_PAGE_COUNT', '0'))
UA = {'User-Agent': 'Mozilla/5.0'}
if os.environ.get('WVP_SOURCE_REFERER'):
    UA['Referer'] = os.environ['WVP_SOURCE_REFERER']

def dl():
    for i in range(PAGES):
        p = f'{WP}/{i}.jpg'
        if os.path.exists(p) and os.path.getsize(p) > 5000: continue
        req = urllib.request.Request(BASE+f'{i}.jpg', headers=UA)
        data = urllib.request.urlopen(req, timeout=60).read()
        open(p, 'wb').write(data)
    print('dl ok', flush=True)

def ocr_all():
    ocr = RapidOCR()
    out = {}
    t0 = time.time()
    for i in range(PAGES):
        im = Image.open(f'{WP}/{i}.jpg').convert('RGB'); W, H = im.size
        items = []
        slices = [(0, H)] if H <= 2200 else []
        if not slices:
            y = 0
            while y < H:
                slices.append((y, min(y+1500, H)))
                if y+1500 >= H: break
                y += 1300
        for (y0, y1) in slices:
            crop = im.crop((0, y0, W, y1))
            tmp = f'{WP}/_s.jpg'; crop.save(tmp, quality=88)
            res, _ = ocr(tmp)
            os.remove(tmp)
            if res:
                for box, text, score in res:
                    xs = [pt[0] for pt in box]; ys = [pt[1]+y0 for pt in box]
                    items.append({"box": [min(xs), min(ys), max(xs), max(ys)], "text": text, "score": round(float(score), 3)})
        items.sort(key=lambda it: -it['score'])
        kept = []
        def ov(a, b):
            x0 = max(a[0], b[0]); y0 = max(a[1], b[1]); x1 = min(a[2], b[2]); y1 = min(a[3], b[3])
            if x1 <= x0 or y1 <= y0: return 0
            return (x1-x0)*(y1-y0) / max(1, min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1])))
        for it in items:
            if any(ov(it['box'], k['box']) > 0.5 for k in kept): continue
            kept.append(it)
        kept.sort(key=lambda it: (it['box'][1], it['box'][0]))
        out[str(i)] = kept
        print('ocr', i, len(kept), round(time.time()-t0, 1), flush=True)
    json.dump(out, open(f'{WP}/ocr.json', 'w'))
    print('OCR DONE', flush=True)

# ---------- clustering ----------
def clusters(ocr):
    bubbles = []
    for p in range(PAGES):
        items = ocr.get(str(p), []); n = len(items); par = list(range(n))
        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]; x = par[x]
            return x
        def union(a, b): par[find(a)] = find(b)
        for a in range(n):
            for b in range(a+1, n):
                A = items[a]['box']; B = items[b]['box']
                OV = min(A[2], B[2]) - max(A[0], B[0])
                gap = abs((A[1]+A[3])/2 - (B[1]+B[3])/2)
                if OV > 0.25*min(A[2]-A[0], B[2]-B[0]) and gap < 85: union(a, b)
        cl = {}
        for i in range(n): cl.setdefault(find(i), []).append(i)
        for k, idxs in cl.items():
            lines = sorted([items[i] for i in idxs], key=lambda it: (it['box'][1], it['box'][0]))
            bubbles.append({'page': p, 'text': ' '.join(l['text'] for l in lines),
                            'box': [min(l['box'][0] for l in lines), min(l['box'][1] for l in lines),
                                    max(l['box'][2] for l in lines), max(l['box'][3] for l in lines)]})
    return bubbles

# Translation belongs to provider.py, never legacy OCR/render code.

# ---------- render ----------
FONT = os.environ.get('WVP_DIALOGUE_FONT', '/opt/webtoon/AnimeAce.ttf')
FONT3 = os.environ.get('WVP_SHOUT_FONT', '/opt/webtoon/AnimeAce-Bold.ttf')
HAS = {FONT: set(TTFont(FONT).getBestCmap().keys()), FONT3: set(TTFont(FONT3).getBestCmap().keys())}
MARKS = {'Ç': ('C', 'cedil'), 'ç': ('c', 'cedil')}
REPL = {'Œ': 'OE', 'œ': 'oe', 'Æ': 'AE', 'æ': 'ae', '«': '"', '»': '"', '—': '-', '–': '-',
        '’': "'", '‘': "'", '“': '"', '”': '"'}
PAD = 8

def clean(s, has):
    o = []; mk = []
    for ch in s:
        if ch in REPL: o.extend(REPL[ch]); continue
        if ch in MARKS and ord(ch) not in has:
            base, m = MARKS[ch]
            for c in base:
                o.append(c)
                if m: mk.append((len(o)-1, m))
            continue
        if ord(ch) < 128 or ord(ch) in has: o.append(ch)
        else: o.append('?')
    return ''.join(o), mk

def fit(text, w, h, fpath, rows):
    start = min(110, max(20, int(h*1.1)))
    base = w
    if rows:
        base = min(w, max(rows))
    for size in range(start, 7, -1):
        f = ImageFont.truetype(fpath, size)
        a, d = f.getmetrics(); lh = int((a+d)*1.14)
        for frac in (1.0, 0.92, 0.84, 0.76, 0.68, 0.6, 0.52):
            mw = int(base*frac) - 2*PAD
            if mw < 30: continue
            words = text.split(); lines = []; cur = ''
            for wd in words:
                t = (cur+' '+wd).strip()
                if f.getlength(t) <= mw: cur = t
                else:
                    if cur: lines.append(cur)
                    cur = wd
            if cur: lines.append(cur)
            th = int(len(lines)*lh)
            hh = int(h)
            if th > hh-2*PAD: continue
            tops = list(range(0, hh-th+1))
            tops.sort(key=lambda t: abs(t-(hh-th)/2))
            for top in tops:
                ok = True
                for i, ln in enumerate(lines):
                    if rows is not None:
                        band = [x for x in rows[top+i*lh: top+(i+1)*lh] if x > 0]
                        if band and f.getlength(ln) > min(band)-2*PAD: ok = False; break
                    if f.getlength(ln) > mw: ok = False; break
                if ok: return f, lines, lh, top
    return ImageFont.truetype(fpath, 12), [text], 14, 0

def draw_cedil(d, cx, ybot, w, size, fill=(20,20,20)):
    t = max(2, size//11)
    d.line([(cx, ybot), (cx, ybot+0.22*size)], fill=fill, width=t)
    d.line([(cx, ybot+0.22*size), (cx-0.16*w, ybot+0.14*size)], fill=fill, width=t)

def interior(gray, box, margin=70):
    x0, y0, x1, y1 = [int(v) for v in box]
    cx0 = max(0, x0-margin); cy0 = max(0, y0-margin)
    cx1 = min(gray.width, x1+margin); cy1 = min(gray.height, y1+margin)
    c = np.asarray(gray.crop((cx0, cy0, cx1, cy1)))
    bx0 = max(0, x0-cx0); by0 = max(0, y0-cy0); bx1 = min(c.shape[1], x1-cx0); by1 = min(c.shape[0], y1-cy0)
    sub = c[by0:by1, bx0:bx1]
    if sub.size == 0: return None
    idx = np.unravel_index(np.argmax(sub), sub.shape)
    sy, sx = idx[0]+by0, idx[1]+bx0
    if c[sy, sx] < 140: return None
    thr = int(c[sy, sx]) - 50
    h, w = c.shape
    vis = np.zeros((h, w), bool)
    dq = deque([(sy, sx)]); vis[sy, sx] = True
    minx = maxx = sx; miny = maxy = sy
    while dq:
        y, x = dq.popleft()
        for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
            ny, nx = y+dy, x+dx
            if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx] and c[ny, nx] >= thr:
                vis[ny, nx] = True; dq.append((ny, nx))
                if nx < minx: minx = nx
                if nx > maxx: maxx = nx
                if ny < miny: miny = ny
                if ny > maxy: maxy = ny
    if int(vis.sum()) < 0.35*(x1-x0)*(y1-y0): return None
    ib = (minx+cx0, miny+cy0, maxx+cx0, maxy+cy0)
    if (ib[2]-ib[0])*(ib[3]-ib[1]) > 6*(x1-x0)*(y1-y0): return None
    rows = []
    for yy in range(miny, maxy+1):
        xs = np.where(vis[yy])[0]
        rows.append(int(xs.max()-xs.min()+1) if xs.size else 0)
    return ib, rows


def refine(bubbles):
    from rapidocr_onnxruntime import RapidOCR
    o = RapidOCR()
    for x in bubbles:
        x0, y0, x1, y1 = [int(v) for v in x['box']]
        pad = max(25, int((y1-y0)*0.45))
        _im = Image.open(f"{WP}/{x['page']}.jpg")
        cx0 = max(0, x0-pad); cy0 = max(0, y0-pad); cx1 = min(_im.width, x1+pad); cy1 = min(_im.height, y1+pad)
        if cx1 <= cx0: cx1 = min(_im.width, max(cx0+1, x1))
        if cy1 <= cy0: cy1 = min(_im.height, max(cy0+1, y1))
        im = _im.crop((cx0, cy0, cx1, cy1))
        sc = 2.0 if im.width < 400 else (1.5 if im.width < 650 else 1.0)
        im2 = im.resize((int(im.width*sc), int(im.height*sc)))
        refinement_tmp = f'{WP}/_refine.png'
        im2.save(refinement_tmp)
        res, _ = o(refinement_tmp)
        os.remove(refinement_tmp)
        if not res: continue
        rows = sorted([(min(p[1] for p in box), text) for box, text, s0 in res])
        nt = ' '.join(t for _, t in rows)
        if not nt.strip(): continue
        xs = []; ys = []
        for box, t0, s0 in res:
            for px, py in box:
                xs.append(cx0+px/sc); ys.append(cy0+py/sc)
        nb = [int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))]
        ub = [min(nb[0], x0), min(nb[1], y0), max(nb[2], x1), max(nb[3], y1)]
        if (ub[2]-ub[0])*(ub[3]-ub[1]) < 4*(x1-x0)*(y1-y0):
            x['box'] = ub
        x['text'] = nt
    return bubbles

def render(bubbles, fr, ocr):
    import torch
    lama = torch.jit.load(os.environ.get('WVP_LAMA_MODEL', '/opt/webtoon/big-lama.pt'), map_location='cpu'); lama.eval()
    def inpaint(im, mask):
        arr = np.asarray(im).astype('float32')/255.0
        ma = np.asarray(mask).astype('float32')/255.0
        h, w = ma.shape
        ph, pw = (8-h % 8) % 8, (8-w % 8) % 8
        arr = np.pad(arr, ((0, ph), (0, pw), (0, 0)), mode='reflect')
        ma = np.pad(ma, ((0, ph), (0, pw)))
        t = torch.from_numpy(arr.transpose(2, 0, 1))[None]
        mt = torch.from_numpy(ma)[None, None]
        with torch.no_grad(): out = lama(t, mt)
        res = (out[0].permute(1, 2, 0).clamp(0, 1).numpy()*255).astype('uint8')
        return Image.fromarray(res).crop((0, 0, w, h))
    by_page = {}
    for b in bubbles: by_page.setdefault(b['page'], []).append(b)
    outdir = f'{WP}/fr_pages'; os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    for p in range(PAGES):
        if os.path.exists(f'{outdir}/{p}.jpg'):
            print('skip', p, flush=True); continue
        im = Image.open(f'{WP}/{p}.jpg').convert('RGB')
        gray = im.convert('L')
        # Preflight before erasing: a layout failure must never leave blank dialogue.
        layouts = {}
        for b in by_page.get(p, []):
            if b.get('skip') or not fr.get(b['text']): continue
            res = safe_interior(gray, b['box'])
            ib, rows = res if res is not None else (tuple(b['box']), None)
            fp = FONT3 if '!' in str(fr[b['text']]) else FONT
            s, mk = clean(str(fr[b['text']]).upper(), HAS[fp])
            try:
                f, lines, lh, top = safe_fit(s, ib[2]-ib[0], ib[3]-ib[1], fp, rows, b.get('max_font_size'))
            except LayoutError:
                # watermarks and OCR noise too small for the fitter stay as source art
                w0 = int(b['box'][2]) - int(b['box'][0]); h0 = int(b['box'][3]) - int(b['box'][1])
                tlow = str(fr[b['text']]).lower()
                if '.com' in tlow or 'flamecomics' in tlow or w0 < 60 or h0 < 40 or len(tlow.strip()) <= 3:
                    b['skip'] = True
                    continue
                raise
            layouts[id(b)] = (ib, rows, s, mk, f, lines, lh, top)
        # inpaint per bubble: fill flat for uniform bubbles, LaMa only for text over artwork
        for b in by_page.get(p, []):
            if b.get('skip') and not b.get('erase_only'): continue
            if not fr.get(b['text']) and not b.get('erase_only'):
                continue
            x0, y0, x1, y1 = [int(v) for v in b['box']]
            cx0 = max(0, x0-48); cy0 = max(0, y0-48)
            cx1 = min(im.width, x1+48); cy1 = min(im.height, y1+48)
            crop = im.crop((cx0, cy0, cx1, cy1))
            g = np.asarray(crop.convert('L'))
            if b.get('erase_only'):
                raw = np.zeros(g.shape, dtype=np.uint8)
                xa, ya = x0-cx0+6, y0-cy0+6
                xb, yb = x1-cx0-6, y1-cy0-6
                if xb > xa and yb > ya:
                    raw[ya:yb, xa:xb] = (g[ya:yb, xa:xb] < 170).astype(np.uint8)*255
                cm = Image.fromarray(raw, 'L').filter(ImageFilter.MaxFilter(3))
            else:
                cm = Image.new('L', crop.size, 0)
                ImageDraw.Draw(cm).rectangle([x0-cx0-7, y0-cy0-7, x1-cx0+7, y1-cy0+7], fill=255)
                cm = cm.filter(ImageFilter.MaxFilter(9))
            mk = np.asarray(cm) > 127
            outside = g[~mk]
            if outside.size:
                bright = outside[outside > 190]
                flat = bright.size > 0.5*outside.size and float(bright.std()) < 12
            else:
                flat = False
            if flat:
                vet = np.asarray(crop)
                sel = vet[~mk][outside > 190]
                col = tuple(int(v) for v in np.median(sel, axis=0)) if sel.size else (255, 255, 255)
                ImageDraw.Draw(im).rectangle([x0-3, y0-3, x1+3, y1+3], fill=col)
            else:
                res = inpaint(crop, cm)
                im.paste(res, (cx0, cy0))
        d = ImageDraw.Draw(im)
        for b in by_page.get(p, []):
            if b.get('skip'): continue
            frt = fr.get(b['text'])
            if not frt: continue
            ib, rows, s, mk, f, lines, lh, top = layouts[id(b)]
            ix0, iy0, ix1, iy1 = ib
            iw, ih = ix1-ix0, iy1-iy0
            ink = safe_ink(gray, b['box'])
            y = iy0+top; pos = 0
            for ln in lines:
                x = ix0+line_x(f, ln, iw, rows, y-iy0, ih)
                if b.get('title'):
                    d.text((x, y), ln, font=f, fill=(255, 255, 255), stroke_width=max(1, f.size//10), stroke_fill=(0, 0, 0))
                else:
                    if ink == (255, 255, 255):
                        # white ink over mixed art needs a dark halo to stay readable on light patches
                        d.text((x, y), ln, font=f, fill=ink, stroke_width=max(1, f.size//14), stroke_fill=(0, 0, 0))
                    else:
                        d.text((x, y), ln, font=f, fill=ink)
                st = s.find(ln, pos); st = st if st >= 0 else pos
                a, de = f.getmetrics()
                for idx, m in mk:
                    if st <= idx < st+len(ln):
                        ci = idx-st; cw = f.getlength(ln[ci]) if ci < len(ln) else f.getlength('E')
                        cxx = x+f.getlength(ln[:ci])+cw/2
                        gb = f.getbbox(ln[ci]) if ci < len(ln) else (0, 0, cw, a)
                        draw_cedil(d, cxx, y+(gb[3] if gb else a), cw, f.size, ink)
                pos = st+len(ln); y += lh
        if os.path.exists(f'{WP}/vertical.json'):
            from overlay_vertical import apply_vertical_block
            for v in json.load(open(f'{WP}/vertical.json')):
                if v['page'] == p:
                    print('vertical block', v['box'], apply_vertical_block(im, v['box'], v['fr']), flush=True)
        im.save(f'{outdir}/{p}.jpg', quality=95)
        print('page', p, 'done', round(time.time()-t0, 1), flush=True)
    print('RENDER DONE', flush=True)


def main():
    if (not BASE and os.environ.get('WVP_LOCAL_IMAGES') != '1') or PAGES < 1:
        raise SystemExit('Set a source URL, or WVP_LOCAL_IMAGES=1 for an explicitly local fixture')
    if not os.path.exists(FONT) or not os.path.exists(FONT3):
        raise SystemExit('Configure WVP_DIALOGUE_FONT and WVP_SHOUT_FONT first')
    if BASE:
        dl()
    elif len([f for f in os.listdir(WP) if f.endswith('.jpg') and f.rsplit('.', 1)[0].isdigit()]) != PAGES:
        raise SystemExit('Local fixture page count does not match WVP_PAGE_COUNT')
    if not os.path.exists(f'{WP}/ocr.json'):
        ocr_all()
    ocr = json.load(open(f'{WP}/ocr.json'))
    if os.path.exists(f'{WP}/bubbles.json'):
        bubbles = json.load(open(f'{WP}/bubbles.json'))
    else:
        bubbles = clusters(ocr)
        json.dump(bubbles, open(f'{WP}/bubbles.json', 'w'), ensure_ascii=False)
    print('bubbles', len(bubbles), flush=True)
    if not os.path.exists(f'{WP}/refined.flag'):
        bubbles = refine(bubbles)
        json.dump(bubbles, open(f'{WP}/bubbles.json', 'w'), ensure_ascii=False)
        open(f'{WP}/refined.flag', 'w').write('1')
    fr = json.load(open(f'{WP}/fr.json')) if os.path.exists(f'{WP}/fr.json') else {}
    missing = [i for i, b in enumerate(bubbles) if not b.get('skip') and b['text'] not in fr]
    if not fr:
        print('OCR finished. Run the vision stage before render.', flush=True)
        return
    if missing:
        raise SystemExit(f'{len(missing)} translations are missing; rerun the vision stage')
    render(bubbles, fr, ocr)
    print('ALL DONE', flush=True)


if __name__ == '__main__':
    main()
