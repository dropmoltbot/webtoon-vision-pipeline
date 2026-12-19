"""Bounded, atomic local state. Work directories never belong in git."""
from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path


def read_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        with path.open(encoding='utf-8') as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise ValueError(f'Corrupt JSON checkpoint: {path.name}; use its .bak copy or revalidate it') from exc


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f'.{path.name}.{uuid.uuid4().hex[:6]}.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fchmod(handle.fileno(), 0o600)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if hasattr(os, 'O_DIRECTORY'):
            dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def bubbles(path: Path) -> list[dict]:
    values = read_json(path, [])
    if not isinstance(values, list):
        raise ValueError('bubbles.json must contain a list')
    for i, item in enumerate(values):
        if not isinstance(item, dict) or not isinstance(item.get('page'), int) or not isinstance(item.get('box'), list):
            raise ValueError(f'invalid bubble schema at index {i}')
        if len(item['box']) != 4 or not all(isinstance(x, (int, float)) for x in item['box']):
            raise ValueError(f'invalid bubble box at index {i}')
        x0, y0, x1, y1 = item['box']
        if not (x0 < x1 and y0 < y1):
            raise ValueError(f'inverted bubble box at index {i}')
        if not isinstance(item.get('text', ''), str):
            raise ValueError(f'invalid bubble text at index {i}')
    return values
