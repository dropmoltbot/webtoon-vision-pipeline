"""Serial chapter workflow. Long jobs can be resumed; OCR text is never published."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .archive import build_archive
from .config import ChapterConfig, load_config
from .dedup import dedup_workdir
from .privacy import scan_files, scan_git_tree
from .provider import review_chapter, translate_chapter

VERSION = '0.2.0'
REFERENCE = Path(__file__).with_name('reference')


def renderer(config: ChapterConfig, refresh: bool = False) -> dict:
    if refresh and (config.workdir / 'fr_pages').is_dir():
        stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
        backup = config.workdir / f'fr_pages_before_{stamp}'
        (config.workdir / 'fr_pages').rename(backup)
        print(f'Previous pages moved to {backup.name}', flush=True)
    env = config.local_process_env()
    log_path = config.workdir / ('prepare' if refresh else 'render')
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.with_suffix('.log').open('a') as log:
        process = subprocess.run(
            [sys.executable, str(REFERENCE / 'legacy_renderer.py')],
            env=env, cwd=str(REFERENCE), stdout=log, stderr=subprocess.STDOUT,
            text=True, check=False,
        )
    if process.returncode:
        raise RuntimeError(f'CPU stage failed; inspect {log_path.with_suffix(".log")}')
    return {'status': 'ok', 'log': str(log_path.with_suffix('.log'))}


def audit(config: ChapterConfig) -> dict:
    command = [sys.executable, str(REFERENCE / 'audit.py'), str(config.workdir)]
    result = subprocess.run(command, env=config.local_process_env(), text=True,
                            capture_output=True, check=False)
    print(result.stdout.rstrip())
    if result.returncode:
        raise RuntimeError('Preflight failed; no rendering attempted')
    return {'preflight': 'ok'}


def check(config: ChapterConfig) -> dict:
    missing = config.asset_errors('check')
    if missing:
        for message in missing:
            print('CONFIG MISSING:', message)
        raise ValueError('Configure the local asset paths; no model or font is downloaded implicitly')
    counter = len(list(config.workdir.glob('[0-9]*.jpg'))) if config.workdir.exists() else 0
    report = {'slug': config.slug, 'page_count_declared': config.page_count,
              'downloaded_pages': counter, 'workdir_outside_repo': not config.workdir.is_relative_to(Path.cwd()),
              'base_url_configured': bool(config.base_url), 'vision_model_configured': bool(config.vision_model),
              'qa_model_configured': bool(config.qa_model)}
    print(json.dumps(report, indent=2))
    if counter != config.page_count:
        raise ValueError(f'Page count mismatch: {counter} downloaded vs {config.page_count} declared')
    return report


def run(arguments: argparse.Namespace) -> dict:
    if arguments.command == 'scan':
        root = Path(arguments.repo).resolve()
        findings = scan_git_tree(root)
        if findings:
            for finding in findings:
                print(f'{finding.file}:{finding.line} [{finding.rule}]')
            raise RuntimeError(f'{len(findings)} candidate credentials found before push')
        print('Secret scan: no high-confidence credentials found in tracked/untracked eligible files')
        return {'secret_scan': 'ok'}
    config = load_config(str(arguments.config))
    if arguments.command == 'check':
        return check(config)
    if arguments.command == 'privacy':
        findings = scan_files([config.workdir], config.workdir)
        print(json.dumps({'findings': len(findings), 'files_with_candidates': len({f.file for f in findings})}))
        return {'findings': len(findings)}
    if arguments.command == 'bundle':
        return build_archive(config.slug, config.workdir / 'fr_pages', config.cover, config.credits, config.output_zip)
    if arguments.command == 'vision':
        return translate_chapter(config)
    if arguments.command == 'dedup':
        return dedup_workdir(config.workdir)
    if arguments.command == 'qa':
        return review_chapter(config)
    if arguments.command == 'audit':
        return audit(config)
    if arguments.command in {'prepare', 'render'}:
        return renderer(config, arguments.refresh)
    if arguments.command == 'run':
        steps = []
        stages = [('prepare', lambda: renderer(config)), ('dedup', lambda: dedup_workdir(config.workdir)),
                  ('vision', lambda: translate_chapter(config)),
                  ('qa', lambda: review_chapter(config)), ('audit', lambda: audit(config)),
                  ('render', lambda: renderer(config, True)),
                  ('bundle', lambda: build_archive(config.slug, config.workdir / 'fr_pages', config.cover, config.credits, config.output_zip))]
        for name, action in stages:
            if name == 'prepare' and not config.page_base_url:
                raise ValueError('chapter.page_base_url is required for a full run')
            steps.extend([name, action()])
        return {'steps': steps, 'state': 'complete'}
    raise ValueError(f'Unknown command {arguments.command}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='webtoon', description='Private-by-default comic OCR and French lettering pipeline')
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('command', choices=['check', 'prepare', 'dedup', 'vision', 'qa', 'audit', 'render', 'bundle', 'run', 'scan', 'privacy'])
    parser.add_argument('config', nargs='?', help='Chapter TOML, except for repository scan')
    parser.add_argument('--refresh', action='store_true', help='Preserve current rendered pages and rerender')
    parser.add_argument('--repo', default='.', help='Git-root for scan')
    arguments = parser.parse_args(argv)
    if arguments.command != 'scan' and not arguments.config:
        parser.error('config is required for this command')
    try:
        result = run(arguments)
        if arguments.command != 'audit':
            print(json.dumps(result, indent=2, default=str))
        return 0
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
