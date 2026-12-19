"""Bounded secret detection. Never print candidate secrets or OCR in reports."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

PLACEHOLDERS = frozenset({'REDACTED', 'EXAMPLE', 'YOUR_SECRET', 'YOUR_API_KEY', 'REPLACE_ME', 'PLACEHOLDER', 'CHANGEME'})
# Prefer high-confidence credentials, not the word api_key in documentation.
RULES = [
    ('bearer-token', re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{18,}')),
    ('openai-style-key', re.compile(r'\bsk-[A-Za-z0-9_-]{20,}\b')),
    ('github-token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b')),
    ('aws-key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('tokenfactory-key', re.compile(r'\bv1\.[A-Za-z0-9+/_-]{60,}')),
    ('private-key', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')),
    ('assigned-secret', re.compile(r'''(?ix)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*["']?\s*([^\s"'#]{16,})''')),
]
SKIP_DIRS = {'.git', '.venv', 'venv', '__pycache__', 'node_modules', 'work', 'renders'}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str


def _placeholder(value: str) -> bool:
    upper = value.upper()
    return upper in PLACEHOLDERS or '${' in value or '$(' in value


def scan_text(text: str, filename: str = '<text>') -> list[Finding]:
    results: list[Finding] = []
    for number, line in enumerate(text.splitlines(), 1):
        for rule, pattern in RULES:
            for match in pattern.finditer(line):
                token = match.group(0).rsplit('=', 1)[-1].rsplit(':', 1)[-1].strip(' "\'')
                if not _placeholder(token):
                    results.append(Finding(filename, number, rule))
    return results


def scan_files(paths: list[Path], root: Path | None = None, max_bytes: int = 750_000) -> list[Finding]:
    findings = []
    for path in paths:
        if not path.is_file() or path.stat().st_size > max_bytes:
            continue
        rel = str(path.relative_to(root)) if root and path.is_relative_to(root) else path.name
        try:
            text = path.read_text(errors='strict')
        except (UnicodeDecodeError, OSError):
            continue
        findings.extend(scan_text(text, rel))
    return findings


def scan_git_tree(root: Path) -> list[Finding]:
    command = ['git', '-C', str(root), 'ls-files', '-co', '--exclude-standard']
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
    paths = [root / name for name in result.stdout.splitlines()
             if name and not any(part in SKIP_DIRS for part in Path(name).parts)]
    return scan_files(paths, root)


def assert_no_secrets(findings: list[Finding]) -> None:
    if findings:
        summary = '; '.join(f'{x.file}:{x.line} ({x.rule})' for x in findings)
        raise RuntimeError(f'Secret scan found {len(findings)} candidate(s): {summary}')
