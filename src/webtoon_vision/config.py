"""Validated, secret-free project configuration."""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

_ENV_NAME = re.compile(r'^[A-Z][A-Z0-9_]{2,63}$')
_SLUG = re.compile(r'^[a-z0-9][a-z0-9.-]{1,62}$')


def validate_endpoint(url: str, allow_local_http: bool = False) -> str:
    value = url.strip()
    if not value:
        return value
    parts = urlsplit(value)
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('Provider URL cannot contain credentials, query strings or fragments')
    if parts.scheme != 'https' and not (allow_local_http and parts.scheme == 'http'):
        raise ValueError('Provider must use HTTPS; local HTTP requires allow_local_http')
    host = parts.hostname
    if not host:
        raise ValueError('Invalid provider hostname')
    if allow_local_http and host in {'localhost', '127.0.0.1', '::1'}:
        return value.rstrip('/')
    try:
        records = socket.getaddrinfo(host, parts.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f'Provider hostname cannot be resolved: {host}') from exc
    for record in records:
        ip = ipaddress.ip_address(record[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError('Private, loopback, link-local or reserved provider addresses are forbidden')
    return value.rstrip('/')


def _path(value: str, root: Path, name: str) -> Path:
    if not value:
        return Path()
    result = Path(value).expanduser()
    if not result.is_absolute():
        result = root / result
    result = result.resolve()
    if result == root or root in result.parents:
        raise ValueError(f'{name} cannot live inside the public repository')
    return result


def _section(data: dict, name: str) -> dict:
    section = data.get(name, {})
    if not isinstance(section, dict):
        raise ValueError(f'{name} must be a TOML table')
    return section


@dataclass(frozen=True)
class ChapterConfig:
    slug: str
    workdir: Path
    page_base_url: str
    page_count: int
    base_url: str
    key_env: str
    vision_model: str
    qa_model: str
    dialogue_font: Path
    shout_font: Path
    lama_model: Path
    cover: Path
    credits: Path
    output_zip: Path
    max_workers: int = 2
    max_tokens: int = 4000
    allow_local_http: bool = False

    @property
    def completions_url(self) -> str:
        return f'{self.base_url}/chat/completions'

    def asset_errors(self, stage: str = 'check') -> list[str]:
        errors = []
        for label, path in [('dialogue font', self.dialogue_font), ('shout font', self.shout_font)]:
            if not path.is_file():
                errors.append(f'{label} not found: {path}')
        if stage in {'render', 'run'} and not self.lama_model.is_file():
            errors.append(f'LaMa model not found: {self.lama_model}')
        if stage == 'bundle':
            for label, path in [('cover', self.cover), ('credits', self.credits)]:
                if not path.is_file():
                    errors.append(f'{label} not found: {path}')
        return errors

    def local_process_env(self) -> dict[str, str]:
        """Minimal environment for rendering: no upstream provider credential."""
        return {
            'PATH': os.environ.get('PATH', '/usr/bin'),
            'HOME': os.environ.get('HOME', ''),
            'LANG': os.environ.get('LANG', 'C.UTF-8'),
            'TMPDIR': os.environ.get('TMPDIR', '/tmp'),
            'PYTHONUNBUFFERED': '1',
            'WVP_WORKDIR': str(self.workdir),
            'WVP_PAGE_BASE_URL': self.page_base_url,
            'WVP_PAGE_COUNT': str(self.page_count),
            'WVP_DIALOGUE_FONT': str(self.dialogue_font),
            'WVP_SHOUT_FONT': str(self.shout_font),
            'WVP_LAMA_MODEL': str(self.lama_model),
            'WVP_LOCAL_IMAGES': '1' if not self.page_base_url else '0',
        }


def load_config(path: str | Path) -> ChapterConfig:
    location = Path(path).expanduser().resolve()
    root = location.parent
    data = tomllib.loads(location.read_text())
    chapter = _section(data, 'chapter')
    provider = _section(data, 'provider')
    assets = _section(data, 'assets')
    archive = _section(data, 'archive')
    forbidden = [key for section in data.values() if isinstance(section, dict)
                 for key in section if key in {'api_key', 'password', 'secret', 'access_token'}]
    if forbidden:
        raise ValueError('Literal credentials are forbidden in configuration; use provider.key_env')
    slug = str(chapter.get('slug', ''))
    if not _SLUG.fullmatch(slug):
        raise ValueError('chapter.slug must be lowercase [a-z0-9.-], max 64 chars')
    pages = chapter.get('pages', 0)
    if not isinstance(pages, int) or isinstance(pages, bool) or not 1 <= pages <= 100:
        raise ValueError('chapter.pages must be an integer between 1 and 100')
    key_env = str(provider.get('key_env', 'WVP_API_KEY'))
    if not _ENV_NAME.fullmatch(key_env):
        raise ValueError('provider.key_env must be an uppercase environment variable name')
    workers = provider.get('max_workers', 2)
    if not isinstance(workers, int) or not 1 <= workers <= 2:
        raise ValueError('max_workers must be 1 or 2')
    tokens = provider.get('max_tokens', 4000)
    if not isinstance(tokens, int) or not 512 <= tokens <= 16000:
        raise ValueError('max_tokens must be between 512 and 16000')
    workdir = _path(str(chapter.get('workdir', '')), root, 'workdir')
    if not workdir:
        raise ValueError('chapter.workdir is required')
    base = validate_endpoint(str(provider.get('base_url', '')), bool(provider.get('allow_local_http', False))) if provider.get('base_url') else ''
    page_base = str(chapter.get('page_base_url', ''))
    if page_base:
        page_base = validate_endpoint(page_base).rstrip('/') + '/'
    zip_default = Path(f'../{slug}_FR.zip')
    return ChapterConfig(
        slug=slug,
        workdir=workdir,
        page_base_url=page_base,
        page_count=pages,
        base_url=base,
        key_env=key_env,
        vision_model=str(provider.get('vision_model', '')),
        qa_model=str(provider.get('qa_model', provider.get('vision_model', ''))),
        dialogue_font=_path(str(assets.get('dialogue_font', '')), root, 'dialogue_font'),
        shout_font=_path(str(assets.get('shout_font', '')), root, 'shout_font'),
        lama_model=_path(str(assets.get('lama_model', '')), root, 'lama_model'),
        cover=_path(str(assets.get('cover', '')), root, 'cover'),
        credits=_path(str(assets.get('credits', '')), root, 'credits'),
        output_zip=_path(str(archive.get('output', zip_default)), root, 'output_zip'),
        max_workers=workers,
        max_tokens=tokens,
        allow_local_http=bool(provider.get('allow_local_http', False)),
    )
