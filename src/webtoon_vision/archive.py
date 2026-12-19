"""Deterministic chapter archives with sanitized entry names."""
import hashlib
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image


def build_archive(slug: str, pages_dir: Path, cover: Path, credits: Path, destination: Path) -> dict:
    if not slug.isascii() or not slug.replace('-', '').replace('.', '').isalnum():
        raise ValueError('Archive slug must be lowercase ASCII letters, digits, dots or dashes')
    pages = sorted(pages_dir.glob('*.jpg'), key=lambda p: int(p.stem))
    if not pages:
        raise ValueError('No rendered JPEG pages in fr_pages')
    # JPEG content must remain readable, never renamed to a non-image target.
    for path in [cover, credits, *pages]:
        with Image.open(path) as im:
            im.verify()
    expected = [f'{slug}_00_cover.jpg'] + [f'{slug}_{i:02d}.jpg' for i in range(1, len(pages)+1)] + [f'{slug}_{len(pages)+1:02d}_credits.jpg']
    if len(expected) != len(set(expected)):
        raise ValueError('Archive filenames must be unique')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, source in zip(expected, [cover, *pages, credits]):
            if any(part.startswith('.') for part in PurePosixPath(name).parts):
                raise ValueError('Unsafe archive path')
            archive.write(source, name)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError('ZIP CRC verification failed')
        if archive.namelist() != expected:
            raise ValueError('ZIP entry order mismatch')
    return {'archive': str(destination), 'entries': len(expected), 'bytes': destination.stat().st_size, 'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}
