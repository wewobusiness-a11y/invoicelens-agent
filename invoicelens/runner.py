"""Scan a bounded local folder without modifying source documents."""
from __future__ import annotations

import os
from pathlib import Path
from .analyze import Record, mark_duplicates, parse_text
from .extract import EXTENSIONS, ExtractionError, extract

MAX_FILES = 500


def discover(source: Path, recursive: bool = False) -> list[tuple[Path, str]]:
    if source.is_symlink():
        raise ValueError("The input cannot be a symbolic link.")
    if source.is_file():
        if source.suffix.lower() not in EXTENSIONS:
            raise ValueError("Unsupported input file type.")
        return [(source, source.name)]
    if not source.is_dir():
        raise ValueError("Input file or directory does not exist.")
    found = []
    if recursive:
        for root, dirs, names in os.walk(source, followlinks=False):
            base = Path(root)
            dirs[:] = sorted(d for d in dirs if not (base / d).is_symlink())
            for name in sorted(names):
                p = base / name
                if p.suffix.lower() in EXTENSIONS and not p.is_symlink() and p.is_file():
                    found.append((p, p.relative_to(source).as_posix()))
                    if len(found) > MAX_FILES:
                        raise ValueError("More than 500 documents; split the input into smaller batches.")
    else:
        for p in sorted(source.iterdir()):
            if p.suffix.lower() in EXTENSIONS and not p.is_symlink() and p.is_file():
                found.append((p, p.name))
                if len(found) > MAX_FILES:
                    raise ValueError("More than 500 documents; split the input into smaller batches.")
    return found


def scan(source: Path, *, recursive: bool = False, ocr: bool = False,
         language: str = "eng") -> list[Record]:
    files = discover(source, recursive)
    if not files:
        raise ValueError("No supported documents found.")
    records = []
    for path, name in files:
        try:
            text, fingerprint = extract(path, ocr=ocr, language=language)
            records.append(parse_text(name, text, fingerprint))
        except (ExtractionError, OSError) as exc:
            record = Record(source=name)
            record.flag(str(exc) if isinstance(exc, ExtractionError) else "Cannot read the file.")
            records.append(record)
    mark_duplicates(records)
    return records
