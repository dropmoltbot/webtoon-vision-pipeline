import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

from webtoon_vision.archive import build_archive
from webtoon_vision.config import ChapterConfig, load_config, validate_endpoint
from webtoon_vision.dedup import dedup_workdir, merge_duplicates
from webtoon_vision.privacy import scan_text
from webtoon_vision.provider import Client, ProviderError, json_pair, retries, translate_chapter
from webtoon_vision.reference.lettering import LayoutError, fit, ink_for, interior, line_x
from webtoon_vision.store import atomic_json, bubbles, read_json


def test_json_pair_strict_and_redacted():
    assert json_pair('{"en":"Hi","fr":"SALUT"}') == {'en': 'Hi', 'fr': 'SALUT'}
    with pytest.raises(ValueError):
        json_pair('There is no object here')
    with pytest.raises(ValueError):
        json_pair('{"en":"present","fr":""}')


def test_endpoint_rejects_private_and_embedded_credentials():
    for endpoint in ['http://127.0.0.1/v1', 'https://169.254.169.254/v1', 'https://user:secret@example.org/v1', 'http://localhost/v1']:
        with pytest.raises(ValueError):
            validate_endpoint(endpoint)
    assert validate_endpoint('http://localhost:8080/v1', True) == 'http://localhost:8080/v1'


def test_config_keeps_working_files_and_secrets_out_of_repo(tmp_path):
    writing = tmp_path / 'public' / 'chapter.toml'
    writing.parent.mkdir()
    writing.write_text('[chapter]\nslug="demo"\nworkdir="../private"\npages=2\n[provider]\nkey_env="WVP_API_KEY"\n[assets]\n')
    cfg = load_config(writing)
    assert isinstance(cfg, ChapterConfig)
    assert cfg.workdir == (tmp_path / 'private').resolve()
    assert cfg.key_env == 'WVP_API_KEY'
    writing.write_text(writing.read_text().replace('key_env="WVP_API_KEY"', 'key_env="WVP_API_KEY"\napi_key="x"'))
    with pytest.raises(ValueError, match='credentials'):
        load_config(writing)


def test_atomic_checkpoint_is_private_and_valid(tmp_path):
    path = tmp_path / 'checkpoint.json'
    atomic_json(path, {'done': [0, 1]})
    assert read_json(path) == {'done': [0, 1]}
    assert oct(path.stat().st_mode & 0o777) == '0o600'
    assert not list(tmp_path.glob('*.tmp'))


def test_bubble_rectangles_are_validated(tmp_path):
    path = tmp_path / 'bubbles.json'
    atomic_json(path, [{'page': -1, 'box': [9, 8, 7, 6], 'text': ''}])
    with pytest.raises(ValueError, match='inverted'):
        bubbles(path)


def test_archive_crc_names_and_hash(fake_config, tmp_path):
    pages_dir = fake_config.workdir / 'fr_pages'
    result = build_archive(fake_config.slug, pages_dir, fake_config.cover, fake_config.credits, fake_config.output_zip)
    assert result['entries'] == 4
    assert result['sha256'] == hashlib.sha256(fake_config.output_zip.read_bytes()).hexdigest()


def test_shape_aware_font_fit_and_ink(font_path):
    font, lines, leading, _top = fit('NE PAS AVANCER SANS CONNAITRE', 280, 160, str(font_path), None)
    assert lines and font.size >= 8 and leading > 0
    with pytest.raises(LayoutError):
        fit('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 16, 20, str(font_path), None)
    dark = Image.new('L', (120, 100), 0)
    light = Image.new('L', (120, 100), 255)
    assert ink_for(dark, [0, 0, 120, 100]) == (255, 255, 255)
    assert ink_for(light, [0, 0, 120, 100]) == (0, 0, 0)
    balloon = Image.new('L', (280, 200), 0)
    ImageDraw.Draw(balloon).ellipse((15, 15, 264, 184), fill=255)
    bounds, rows = interior(balloon, [70, 65, 200, 150])
    assert bounds is not None and rows
    with pytest.raises(LayoutError):
        line_x(font, lines[0], 100, None, -100, 100)


def test_vision_resume_never_merges_failed_model_results(fake_config, monkeypatch):
    entries = [
        {'page': 0, 'box': [20, 30, 100, 100], 'text': 'hello'},
        {'page': 0, 'box': [140, 30, 220, 100], 'text': 'stop'},
        {'page': 1, 'box': [20, 50, 100, 120], 'text': 'art', 'skip': True},
    ]
    atomic_json(fake_config.workdir / 'bubbles.json', entries)
    atomic_json(fake_config.workdir / 'vision_nebius.json', [
        {'index': 0, 'ok': True, 'en': 'hello', 'fr': 'STALE PROVIDER', 'model': 'previous-provider'},
        {'index': 1, 'ok': False, 'model': fake_config.vision_model},
    ])
    calls = []
    def fake_chat(self, content, model, max_tokens, temperature=0.0, thinking=True):
        calls.append(model)
        return '{"en":"hello","fr":"BONJOUR"}'
    monkeypatch.setattr(Client, 'chat', fake_chat)
    result = translate_chapter(fake_config)
    assert result['translated_keys'] == 2
    assert len(calls) == 2
    stored = read_json(fake_config.workdir / 'fr.json')
    assert stored['stop'] == 'BONJOUR' and 'hello' in stored
    assert read_json(fake_config.workdir / 'bubbles.json')[2]['skip'] is True


def test_qa_only_completes_valid_hash_and_index_resume(fake_config, monkeypatch):
    source = {'a': 'ALPHA', 'b': 'BETA'}
    atomic_json(fake_config.workdir / 'fr.json', source)
    fingerprint = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    atomic_json(fake_config.workdir / 'fr_qa_nebius.json', {'a': 'ALPHA_REVIEWED'})
    atomic_json(fake_config.workdir / 'fr_qa_done.json', {
        'model': fake_config.qa_model, 'source_hash': fingerprint, 'version': 1, 'done': [0]})
    prompts = []
    def fake_chat(self, prompt, model, max_tokens, temperature=0.0, thinking=True):
        prompts.append(prompt)
        return '["BETA_REVIEWED"]'
    monkeypatch.setattr(Client, 'chat', fake_chat)
    from webtoon_vision.provider import review_chapter
    result = review_chapter(fake_config)
    assert result['reviewed'] == 2
    assert len(prompts) == 1 and json.loads(prompts[0][prompts[0].index('[{"id"'):])[0]['source'] == 'b'
    assert read_json(fake_config.workdir / 'fr.json')['b'] == 'BETA_REVIEWED'
    assert read_json(fake_config.workdir / 'fr_qa_done.json')['done'] == [0, 1]


def test_wrong_qa_batch_never_shifts_translations(fake_config, monkeypatch):
    atomic_json(fake_config.workdir / 'fr.json', {'a': 'ALPHA', 'b': 'BETA'})
    monkeypatch.setattr(Client, 'chat', lambda *args, **kwargs: '["ONLY ONE"]')
    from webtoon_vision.provider import review_chapter
    with pytest.raises(ValueError, match='wrong batch length'):
        review_chapter(fake_config)
    assert read_json(fake_config.workdir / 'fr.json') == {'a': 'ALPHA', 'b': 'BETA'}


def test_retry_disables_thinking_after_two_errors():
    seen = []
    def action(thinking):
        seen.append(thinking)
        if thinking:
            raise ProviderError('empty content', 503)
        return 'ok'
    with patch('webtoon_vision.provider.time.sleep'):
        assert retries(action) == 'ok'
    assert seen == [True, True, False]


def test_provider_error_does_not_replay_auth(fake_config, monkeypatch):
    secret = 'gh' + 'o_' + 'S' * 40
    monkeypatch.setenv(fake_config.key_env, secret)
    cfg = fake_config
    cfg.completions_url = 'https://localhost.invalid/v1/chat/completions'
    client = Client(cfg)
    response = {'choices': [{'message': {'content': 'ok'}}]}
    class Stub:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return json.dumps(response).encode()
    monkeypatch.setattr('webtoon_vision.provider.urllib.request.urlopen', lambda *a, **k: Stub())
    assert client.chat('ping', 'test-model', 32) == 'ok'
    assert not scan_text(str(client.config.key_env))


def test_secret_report_contains_location_never_secret():
    token = 'sk-' + 'Z' * 28
    finding = scan_text(f'Authorization: Bearer {token}', 'danger.txt')
    assert len(finding) == 2
    assert token not in repr(finding)
    assert finding[0].file == 'danger.txt'
    assert scan_text('WVP_API_KEY=') == []


def test_generated_svg_is_local_only():
    import xml.etree.ElementTree as ET
    source = Path('assets/owl-agent.svg')
    root = ET.parse(source).getroot()
    assert root.attrib['viewBox'] == '0 0 512 512'
    assert not root.findall('.//{http://www.w3.org/2000/svg}script')
    assert 'https://' not in source.read_text()


def test_reference_sources_carry_no_personal_project_paths():
    root = Path('src/webtoon_vision/reference')
    for source in root.glob('*.py'):
        body = source.read_text()
        assert '/home/dropxtor' not in body
        assert '/tmp/ch26' not in body


def test_dedup_merges_duplicate_pair_with_union_box_and_longer_text():
    entries = [
        {'page': 0, 'box': [10, 10, 110, 60], 'text': 'ONE LINE OF DIALOGUE'},
        {'page': 0, 'box': [20, 15, 120, 65], 'text': 'ONE LINE OF DIALOGUE REPEAT'},
    ]
    fr = {'ONE LINE OF DIALOGUE': 'COURT', 'ONE LINE OF DIALOGUE REPEAT': 'LONG'}
    report = merge_duplicates(entries, fr)
    assert report['merged'] == 1 and report['remaining_pairs'] == 0
    active = [b for b in entries if not b.get('skip')]
    assert len(active) == 1
    kept = active[0]
    assert kept['text'] == 'ONE LINE OF DIALOGUE REPEAT'
    assert kept['box'] == [10, 10, 120, 65]
    loser = next(b for b in entries if b.get('skip'))
    assert loser['skip_reason'] == 'duplicate_merged'
    assert fr == {'ONE LINE OF DIALOGUE REPEAT': 'LONG'}


def test_dedup_ignores_distinct_bubbles_and_other_pages():
    entries = [
        {'page': 0, 'box': [10, 10, 110, 60], 'text': 'SAME TEXT BUT FAR AWAY'},
        {'page': 0, 'box': [400, 10, 500, 60], 'text': 'SAME TEXT BUT FAR AWAY'},
        {'page': 1, 'box': [10, 10, 110, 60], 'text': 'SAME TEXT BUT FAR AWAY'},
        {'page': 0, 'box': [12, 12, 112, 62], 'text': 'COMPLETELY DIFFERENT SPEECH'},
    ]
    report = merge_duplicates(entries)
    assert report['merged'] == 0
    assert not any(b.get('skip') for b in entries)


def test_dedup_is_idempotent_and_backs_up_before_writing(tmp_path):
    from webtoon_vision.store import atomic_json
    atomic_json(tmp_path / 'bubbles.json', [
        {'page': 0, 'box': [10, 10, 110, 60], 'text': 'ONE LINE OF DIALOGUE'},
        {'page': 0, 'box': [14, 12, 112, 62], 'text': 'ONE LINE OF DIALOGUE REPEAT'},
    ])
    first = dedup_workdir(tmp_path)
    second = dedup_workdir(tmp_path)
    assert first['merged'] == 1 and second['merged'] == 0
    backups = list(tmp_path.glob('bubbles.json.bak-pre-dedup-*'))
    assert len(backups) == 1
    assert 'ONE LINE OF DIALOGUE REPEAT' in backups[0].read_text()
