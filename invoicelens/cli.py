"""Command-line entry point."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from . import __version__
from .runner import scan
from .report import export


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Review local invoices and receipts. Originals are never modified.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("input", type=Path, help="Local document or folder")
    parser.add_argument("--out", type=Path, required=True, help="New report directory (must not already exist)")
    parser.add_argument("--recursive", action="store_true", help="Include subdirectories")
    parser.add_argument("--ocr", action="store_true", help="Use local Tesseract for image files")
    parser.add_argument("--language", default="eng", help="Tesseract language code, e.g. rus+eng")
    parser.add_argument("--fail-on-review", action="store_true", help="Exit with code 3 if any document needs review")
    args = parser.parse_args(argv)
    try:
        records = scan(args.input, recursive=args.recursive, ocr=args.ocr, language=args.language)
        export(records, args.out)
    except (ValueError, OSError) as exc:
        print(f"InvoiceLens: {exc}", file=sys.stderr)
        return 2
    review = sum(bool(r.flags) for r in records)
    print(f"Processed {len(records)} document(s); {review} need review.")
    print(f"Reports: {args.out}")
    return 3 if args.fail_on_review and review else 0
