"""Bounded OpenAI-compatible inference with deterministic resume and no key logging.

All inputs and translated text stay in the configured, ignored working directory.
No public telemetry, OAuth flow, local credential harvesting or key-file guessing.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFile

from .config import ChapterConfig
from .store import atomic_json, bubbles, read_json

ImageFile.LOAD_TRUNCATED_IMAGES = True
PROMPT = """Tu es lecteur OCR et traducteur professionnel de webtoon anglais-français.
Lis uniquement le texte réellement visible dans cette bulle, sans inventer.
Transcris exactement l'anglais puis donne une traduction française naturelle, en MAJUSCULES BD.
Traduire intégralement en français, sauf noms propres, onomatopées, URLs et watermarks.
« cultivation » reste « cultivation ». Conserve les noms propres.
Pas de caractères CJK, de symbole décoratif ou de glyphe exotique dans le français.
Si aucun texte lisible n'est présent, retourne les deux chaînes vides.
Réponds UNIQUEMENT avec le JSON {"en":"...","fr":"..."}."""
QA_PROMPT = """Relis des répliques d'un webtoon anglais-français. Corrige uniquement la traduction
française si nécessaire, en gardant le sens exact de la source. Français naturel, MAJUSCULES BD.
Conserve noms propres, URLs, watermarks et onomatopées. Aucun CJK ni symbole décoratif.
« cultivation » reste « cultivation ». Réponds UNIQUEMENT avec un tableau JSON de chaînes,
même ordre et même longueur que les objets fournis."""


class ProviderError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def credential(name: str) -> str:
    value = os.environ.get(name, '').strip()
    if not value:
        raise ValueError(f'Set {name} in your shell environment before running this stage')
    return value


def json_block(text: str, kind: str = 'object'):
    pattern = r'\{.*\}' if kind == 'object' else r'\[.*\]'
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        raise ValueError('Provider returned no usable JSON ' + kind)
    return json.loads(match.group())


def json_pair(content: str) -> dict[str, str]:
    result = json_block(content)
    if not isinstance(result, dict):
        raise ValueError('Expected a JSON object')
    en, fr = str(result.get('en') or '').strip(), str(result.get('fr') or '').strip()
    if bool(en) != bool(fr):
        raise ValueError('Provider returned an incomplete EN/FR pair')
    return {'en': en, 'fr': fr}


def error_summary(data: bytes, status: int) -> ProviderError:
    detail = ''
    try:
        body = json.loads(data)
        if isinstance(body, dict):
            error = body.get('error', body)
            if isinstance(error, dict):
                detail = str(error.get('message') or error.get('code') or error.get('type') or '')[:160]
            else:
                detail = str(body.get('message') or body.get('code') or '')[:160]
    except (ValueError, TypeError):
        detail = ''
    return ProviderError(f'Provider HTTP {status}: {detail or "request failed"}', status)


@dataclass
class Client:
    config: ChapterConfig

    def chat(self, content, model: str, max_tokens: int, temperature: float = 0.0, thinking: bool = True) -> str:
        if not model.strip():
            raise ValueError('A model id is required for this stage')
        payload = {'model': model, 'max_tokens': max_tokens, 'temperature': temperature,
                   'messages': [{'role': 'user', 'content': content}]}
        if not thinking:
            payload['chat_template_kwargs'] = {'enable_thinking': False}
        request = urllib.request.Request(self.config.completions_url, data=json.dumps(payload).encode(), headers={
            'Authorization': 'Bearer ' + credential(self.config.key_env),
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'Mozilla/5.0.+ Chrome/131 Safari/537.36',
        })
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            raise error_summary(exc.read(8192), exc.code) from exc
        except (TimeoutError, OSError) as exc:
            raise ProviderError(f'Network failure: {type(exc).__name__}') from exc
        choices = data.get('choices') if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise ProviderError('Provider response has no choices')
        message = choices[0].get('message', {})
        content_text = message.get('content') or ''
        if not isinstance(content_text, str):
            raise ProviderError('Provider response content is not textual')
        finish = choices[0].get('finish_reason')
        if finish == 'length' and not content_text.strip():
            raise ProviderError('Provider used its entire budget without content')
        return content_text


def retries(action, attempts: int = 5):
    last = None
    for attempt in range(attempts):
        try:
            # The first two requests use reasoning. Long reasoning loops are
            # disabled before they can consume the whole budget.
            return action(thinking=attempt < 2)
        except (ProviderError, ValueError, json.JSONDecodeError) as exc:
            last = exc
            if isinstance(exc, ProviderError) and exc.status in {400, 401, 403, 404, 410, 422}:
                break
            if attempt + 1 < attempts:
                time.sleep(min(4 * (attempt + 1), 20))
    if last is None:
        raise ProviderError('Provider request failed')
    raise last


def image_content(page_path: Path, box: list[float]) -> list[dict]:
    with Image.open(page_path) as page:
        page.load()
        x0, y0, x1, y1 = map(int, box)
        crop = page.crop((max(0, x0-18), max(0, y0-18), min(page.width, x1+18), min(page.height, y1+18))).convert('RGB')
        crop.thumbnail((900, 900))
        buffer = io.BytesIO()
        crop.save(buffer, 'JPEG', quality=91)
    url = 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode()
    return [{'type': 'text', 'text': PROMPT}, {'type': 'image_url', 'image_url': {'url': url}}]


def translate_chapter(config: ChapterConfig) -> dict:
    entries = bubbles(config.workdir / 'bubbles.json')
    client = Client(config)
    checkpoint = config.workdir / 'vision_nebius.json'
    saved = read_json(checkpoint, [])
    if not isinstance(saved, list):
        raise ValueError('Vision checkpoint must be a JSON list')
    completed = {item['index']: item for item in saved
                 if isinstance(item, dict) and type(item.get('index')) is int and item['index'] >= 0 and item.get('ok') is True and item.get('model') == config.vision_model and isinstance(item.get('fr'), str) and isinstance(item.get('en'), str)}
    results = dict(completed)

    def task(index: int):
        entry = entries[index]
        for attempt in range(5):
            try:
                answer = retries(lambda thinking: client.chat(
                    image_content(config.workdir / f"{entry['page']}.jpg", entry['box']),
                    config.vision_model, config.max_tokens, thinking=thinking))
                pair = json_pair(answer)
                return index, {'index': index, 'ok': True, **pair, 'model': config.vision_model}
            except Exception as exc:  # noqa: BLE001 — isolate optional imaging/runtime faults per bubble checkpoint
                print(f'vision retry {index + 1}/{len(entries)} attempt {attempt + 1}: {exc}', flush=True)
        return index, {'index': index, 'ok': False, 'model': config.vision_model}

    pending = [i for i, entry in enumerate(entries) if not entry.get('skip') and i not in completed]
    skipped = [{'index': i, 'ok': True, 'en': '', 'fr': '', 'model': config.vision_model}
               for i, entry in enumerate(entries) if entry.get('skip') and i not in completed]
    for item in skipped:
        results[item['index']] = item
    with ThreadPoolExecutor(max_workers=config.max_workers) as pool:
        for count, (index, result) in enumerate(pool.map(task, pending), 1):
            results[index] = result
            if count % 5 == 0 or count == len(pending):
                atomic_json(checkpoint, [results[i] for i in sorted(results)])
                print(f'vision {len(results)}/{len(entries)}; failures {sum(not r["ok"] for r in results.values())}', flush=True)
    ordered = [results[i] for i in range(len(entries))]
    atomic_json(checkpoint, ordered)
    failed = [result['index'] for result in ordered if not result['ok']]
    if failed:
        raise RuntimeError(f'{len(failed)} vision jobs failed; rerun to resume the checkpoint')
    source_entries = {k['text'] for k in entries}
    previous = read_json(config.workdir / 'fr.json', {}) or {}
    if not isinstance(previous, dict):
        raise ValueError('fr.json must be a JSON object keyed by OCR text')
    if any(key not in source_entries for key in previous):
        backup = config.workdir / 'fr.before-new-ocr.json'
        if not backup.exists():
            atomic_json(backup, previous)
    fr = {entry['text']: fr_value for index, entry in enumerate(entries) if (fr_value := ordered[index]['fr'])}
    for index, entry in enumerate(entries):
        if not ordered[index]['fr']:
            entry['skip'] = True
            entry['skip_reason'] = 'no_visible_dialogue'
    atomic_json(config.workdir / 'fr.json', fr)
    atomic_json(config.workdir / 'bubbles.json', entries)
    return {'bubbles': len(entries), 'translated_keys': len(fr), 'skipped': sum(not r['fr'] for r in ordered)}


def review_chapter(config: ChapterConfig) -> dict:
    import hashlib
    source = read_json(config.workdir / 'fr.json', {})
    if not isinstance(source, dict) or not source:
        raise ValueError('fr.json is missing or empty; run vision first')
    keys = list(source)
    fingerprint = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    client = Client(config)
    checkpoint = config.workdir / 'fr_qa_nebius.json'
    done_path = config.workdir / 'fr_qa_done.json'
    output: dict[str, str] = {}
    done: set[int] = set()
    if checkpoint.exists() and done_path.exists():
        saved_output = read_json(checkpoint, {})
        if not isinstance(saved_output, dict):
            raise ValueError('QA checkpoint must be a JSON object keyed by source text')
        candidate = read_json(done_path, {})
        if isinstance(candidate, dict) and candidate.get('model') == config.qa_model and candidate.get('source_hash') == fingerprint and candidate.get('version') == 1:
            indices = candidate.get('done', [])
            if not isinstance(indices, list) or not all(isinstance(i, int) and 0 <= i < len(keys) for i in indices):
                raise ValueError('QA checkpoint contains invalid indices')
            done = set(indices)
            output = {k: v for k, v in saved_output.items() if k in source and isinstance(v, str) and v.strip()}
    pending = [(i, key) for i, key in enumerate(keys) if i not in done]
    while pending:
        batch, pending = pending[:10], pending[10:]
        items = [{'id': index, 'source': keys[index], 'current_fr': source[keys[index]]} for index, key in batch]
        prompt = QA_PROMPT + '\n' + json.dumps(items, ensure_ascii=False)
        raw = retries(lambda thinking, prompt=prompt: client.chat(prompt, config.qa_model, 8000, thinking=thinking))
        values = json_block(raw, 'array')
        if not isinstance(values, list):
            raise ValueError('QA response must be a JSON array')
        if len(values) != len(batch):
            raise ValueError(f'QA returned wrong batch length {len(values)} != {len(batch)}')
        if len(values) == 0:
            raise ValueError('Empty QA batch')
        for (index, key), value in zip(batch, values):
            if not isinstance(value, str) or not value.strip():
                raise ValueError('QA returned an empty translation')
            output[key] = value.strip()
            done.add(index)
        atomic_json(checkpoint, output)
        atomic_json(done_path, {'model': config.qa_model, 'source_hash': fingerprint, 'version': 1, 'done': sorted(done)})
        print(f'QA {len(done)}/{len(keys)}', flush=True)
    if set(output) != set(keys):
        raise RuntimeError('Incomplete QA checkpoint; rerun to finish without starting over')
    backup = config.workdir / 'fr.before_qa.json'
    if not backup.exists():
        atomic_json(backup, source)
    atomic_json(config.workdir / 'fr.json', output)
    return {'reviewed': len(output), 'model': config.qa_model}
