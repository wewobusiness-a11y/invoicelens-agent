import csv
from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from invoicelens.analyze import Record
from invoicelens.extract import extract, ExtractionError
from invoicelens.report import export, csv_safe, MAIN
from invoicelens.runner import discover, scan

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.input = self.base / "input"
        self.input.mkdir()
        self.doc = self.input / "invoice.txt"
        self.doc.write_text("Supplier: Example\nInvoice # 1\nDate: 2027-01-01\nTotal: 12.50 EUR\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_scan_export_preserves_original(self):
        before = self.doc.read_bytes()
        records = scan(self.input)
        out = self.base / "report"
        export(records, out)
        self.assertEqual(self.doc.read_bytes(), before)
        self.assertEqual({p.name for p in out.iterdir()}, {"review.csv", "review.json", "review.xlsx"})
        data = json.loads((out / "review.json").read_text(encoding="utf-8"))
        self.assertEqual(data["documents"][0]["total"], "12.50")
        self.assertNotIn("fingerprint", data["documents"][0])

    def test_xlsx_is_valid_and_text_is_not_formula(self):
        out = self.base / "report"
        export([Record("=evil.txt", supplier="=2+2", total=Decimal("3.50"), currency="EUR")], out)
        with ZipFile(out / "review.xlsx") as z:
            self.assertIsNone(z.testzip())
            for name in z.namelist():
                ET.fromstring(z.read(name))
            root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            ns = {"m": MAIN}
            self.assertFalse(root.findall(".//m:f", ns))
            self.assertEqual(root.find(".//m:c[@r='B2']", ns).get("t"), "inlineStr")
            self.assertEqual(root.find(".//m:c[@r='E2']/m:v", ns).text, "3.50")
        with (out / "review.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[1][0], "'=evil.txt")
        self.assertEqual(rows[1][1], "'=2+2")

    def test_no_overwrite(self):
        out = self.base / "report"
        export(scan(self.input), out)
        with self.assertRaises(FileExistsError):
            export(scan(self.input), out)

    def test_csv_safety(self):
        for value in ("=1+1", " +SUM(A1)", "@cmd", "-2", "\t=1"):
            with self.subTest(value=value):
                self.assertTrue(csv_safe(value).startswith("'"))
        self.assertEqual(csv_safe("Normal"), "Normal")

    def test_nested_opt_in(self):
        sub = self.input / "nested"
        sub.mkdir()
        shutil.copy(self.doc, sub / "other.txt")
        self.assertEqual(len(discover(self.input)), 1)
        self.assertEqual(len(discover(self.input, recursive=True)), 2)

    def test_symlink_skipped(self):
        link = self.input / "link.txt"
        try:
            link.symlink_to(self.doc)
        except OSError:
            self.skipTest("Symlinks not available")
        self.assertEqual(len(discover(self.input, recursive=True)), 1)
        with self.assertRaises(ValueError):
            discover(link)

    def test_bad_image_reported_not_dropped(self):
        (self.input / "scan.png").write_bytes(b"not an image")
        records = scan(self.input)
        self.assertEqual(len(records), 2)
        self.assertTrue(any("OCR is disabled" in flag for r in records for flag in r.flags))

    def test_ocr_requires_safe_language_and_local_binary(self):
        image = self.input / "scan.png"
        image.write_bytes(b"test")
        with self.assertRaises(ExtractionError):
            extract(image, ocr=True, language="eng;whoami")
        with patch("invoicelens.extract.shutil.which", return_value=None):
            with self.assertRaises(ExtractionError):
                extract(image, ocr=True)
        with patch("invoicelens.extract.shutil.which", return_value="/usr/bin/tesseract"), \
             patch("invoicelens.extract.subprocess.run", return_value=Mock(returncode=0, stdout=b"Total: 10")) as run:
            text, digest = extract(image, ocr=True, language="eng")
            self.assertEqual(text, "Total: 10")
            self.assertEqual(len(digest), 64)
            self.assertEqual(run.call_args.args[0][-2:], ["-l", "eng"])
            self.assertNotIn("shell", run.call_args.kwargs)

    def test_size_limit(self):
        with patch("invoicelens.extract.MAX_BYTES", 2):
            with self.assertRaises(ExtractionError):
                extract(self.doc)

    def test_empty_and_unsupported_input(self):
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaises(ValueError):
            scan(empty)
        unsupported = self.base / "a.exe"
        unsupported.write_bytes(b"x")
        with self.assertRaises(ValueError):
            discover(unsupported)

    def test_cli_and_exit_codes(self):
        out = self.base / "report"
        cmd = [sys.executable, "-m", "invoicelens", str(self.input), "--out", str(out)]
        run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue((out / "review.xlsx").is_file())
        again = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(again.returncode, 2)

    def test_fail_on_review(self):
        (self.input / "bad.txt").write_text("nothing", encoding="utf-8")
        run = subprocess.run([sys.executable, "-m", "invoicelens", str(self.input),
                              "--out", str(self.base / "report"), "--fail-on-review"],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 3)

    def test_cp1251(self):
        self.doc.write_bytes("Поставщик: Бумага\nИтого: 15 руб.".encode("cp1251"))
        text, digest = extract(self.doc)
        self.assertIn("Бумага", text)
        self.assertEqual(len(digest), 64)

    def test_scanned_pdf_is_not_silently_treated_as_empty(self):
        try:
            from pypdf import PdfWriter
        except ImportError:
            self.skipTest("pypdf is optional")
        pdf = self.input / "blank.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        with pdf.open("wb") as stream:
            writer.write(stream)
        with self.assertRaisesRegex(ExtractionError, "Scanned PDF"):
            extract(pdf)

    def test_examples(self):
        records = scan(ROOT / "examples")
        self.assertEqual(len(records), 4)
        self.assertFalse(records[0].flags)
        self.assertEqual(records[2].duplicate_of, "02-duplicate.txt")
        self.assertTrue(any("Line totals differ" in flag for flag in records[3].flags))
