"""Local document extraction. Never sends documents to a network service."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import shutil
import subprocess

MAX_BYTES = 25 * 1024 * 1024
MAX_TEXT = 200_000
EXTENSIONS = {".txt", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
IMAGE_EXTENSIONS = EXTENSIONS - {".txt", ".pdf"}


class ExtractionError(ValueError):
    """A document needs a human or an optional local dependency."""


def extract(path: Path, *, ocr: bool = False, language: str = "eng") -> tuple[str, str]:
    if path.is_symlink() or not path.is_file():
        raise ExtractionError("Not a regular file, or is a symbolic link.")
    if path.stat().st_size > MAX_BYTES:
        raise ExtractionError("File exceeds the 25 MiB limit.")
    suffix = path.suffix.lower()
    if suffix not in EXTENSIONS:
        raise ExtractionError("Unsupported file type.")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ExtractionError("Cannot read the file.") from exc
    if len(raw) > MAX_BYTES:
        raise ExtractionError("File exceeds the 25 MiB limit.")
    digest = hashlib.sha256(raw).hexdigest()
    if suffix == ".txt":
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = raw.decode("cp1251")
            except UnicodeDecodeError as exc:
                raise ExtractionError("Text must be UTF-8 or Windows-1251.") from exc
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ExtractionError("PDF support requires the optional pypdf dependency.") from exc
        try:
            from io import BytesIO
            pdf = PdfReader(BytesIO(raw), strict=False)
            if pdf.is_encrypted:
                raise ExtractionError("Encrypted PDFs are not supported.")
            if len(pdf.pages) > 50:
                raise ExtractionError("PDF exceeds the 50-page limit.")
            parts = []
            size = 0
            for page in pdf.pages:
                part = page.extract_text() or ""
                size += len(part)
                if size > MAX_TEXT:
                    raise ExtractionError("Extracted text exceeds the size limit.")
                parts.append(part)
            text = "\n".join(parts)
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError("PDF could not be read; inspect it locally.") from exc
        if not text.strip():
            raise ExtractionError("Scanned PDF has no text layer; convert pages to images for local OCR.")
    else:
        if not ocr:
            raise ExtractionError("Image OCR is disabled; enable it to read this file.")
        if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", language):
            raise ExtractionError("Invalid OCR language name.")
        executable = shutil.which("tesseract")
        if not executable:
            raise ExtractionError("Local Tesseract executable was not found.")
        try:
            result = subprocess.run(
                [executable, str(path.absolute()), "stdout", "-l", language],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ExtractionError("Local OCR failed or timed out.") from exc
        if result.returncode:
            raise ExtractionError("Local OCR failed; check the installed language packs.")
        text = result.stdout.decode("utf-8", errors="replace")
    if len(text) > MAX_TEXT:
        raise ExtractionError("Extracted text exceeds the size limit.")
    if not text.strip():
        raise ExtractionError("No readable text was found.")
    return text, digest
