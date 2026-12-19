"""Merge near-duplicate OCR bubbles before vision and render.

The refine pass re-OCRs around every cluster at 1.5-2x scale, which can emit
two records for one speech area. Rendering both overprints the same lines.
Production rule (observed on three separate chapters): same page, the smaller
box overlapping >50% of the other with >0.7 normalized text similarity means
one bubble seen twice. Merge keeps the union box and the longer transcription;
the merged-away record stays in the file as an explicit skip so the audit and
the renderer never see it twice, and translation keys are remapped.
"""
from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path

from .store import atomic_json, bubbles, read_json

OVERLAP = 0.5
SIMILARITY = 0.7
MAX_PASSES = 10


def _norm(text: str) -> str:
    return re.sub(r'[^a-z0-9]', '', text.lower())


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _overlap_ratio(a: list, b: list) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return (x1 - x0) * (y1 - y0) / small if small else 0.0


def duplicate_pairs(entries: list[dict]) -> list[tuple[int, int, float, float]]:
    pairs = []
    for i, a in enumerate(entries):
        if a.get('skip'):
            continue
        for j in range(i + 1, len(entries)):
            b = entries[j]
            if b.get('skip') or b.get('page') != a.get('page'):
                continue
            ratio = _overlap_ratio(a['box'], b['box'])
            sim = similarity(a['text'], b['text'])
            if ratio > OVERLAP and sim > SIMILARITY:
                pairs.append((i, j, round(ratio, 2), round(sim, 2)))
    return pairs


def _remap_fr(fr: dict, entries: list[dict], kept: dict, lost: dict) -> None:
    lost_text, kept_text = lost['text'], kept['text']
    if lost_text in fr:
        # The kept bubble keeps its own (possibly already reviewed) translation.
        fr.setdefault(kept_text, fr[lost_text])
        if not any(b is not lost and not b.get('skip') and b['text'] == lost_text for b in entries):
            fr.pop(lost_text, None)


def merge_duplicates(entries: list[dict], fr: dict | None = None) -> dict:
    """Merge duplicate pairs in place until none remain; return a bounded report."""
    merged = 0
    passes = 0
    while passes < MAX_PASSES:
        pairs = duplicate_pairs(entries)
        if not pairs:
            break
        passes += 1
        consumed: set[int] = set()
        for i, j, _ratio, _sim in pairs:
            if i in consumed or j in consumed:
                continue
            first, second = entries[i], entries[j]
            kept, lost = (first, second) if len(first['text']) >= len(second['text']) else (second, first)
            kept['box'] = [min(kept['box'][0], lost['box'][0]), min(kept['box'][1], lost['box'][1]),
                           max(kept['box'][2], lost['box'][2]), max(kept['box'][3], lost['box'][3])]
            lost['skip'] = True
            lost['skip_reason'] = 'duplicate_merged'
            consumed.update((i, j))
            merged += 1
            if fr is not None:
                _remap_fr(fr, entries, kept, lost)
    return {'passes': passes, 'merged': merged, 'remaining_pairs': len(duplicate_pairs(entries))}


def dedup_workdir(workdir: Path) -> dict:
    """Merge duplicates in a chapter workspace, backing both files up first."""
    entries = bubbles(workdir / 'bubbles.json')
    fr_path = workdir / 'fr.json'
    fr = read_json(fr_path, None) if fr_path.exists() else None
    if fr is not None and not isinstance(fr, dict):
        raise ValueError('fr.json must be a JSON object keyed by OCR text')
    report = merge_duplicates(entries, fr)
    if report['merged']:
        stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
        shutil.copy2(workdir / 'bubbles.json', workdir / f'bubbles.json.bak-pre-dedup-{stamp}')
        atomic_json(workdir / 'bubbles.json', entries)
        if fr is not None:
            shutil.copy2(fr_path, workdir / f'fr.json.bak-pre-dedup-{stamp}')
            atomic_json(fr_path, fr)
    report['files_changed'] = bool(report['merged'])
    return report
