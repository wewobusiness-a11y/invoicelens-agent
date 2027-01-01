"""Export local review artifacts. Spreadsheet values are never formulas."""
from __future__ import annotations

import csv
from decimal import Decimal
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from .analyze import Record

COLUMNS = ("source", "supplier", "invoice_id", "date", "total", "currency", "status", "flags", "duplicate_of")
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def clean_text(value: str) -> str:
    # XML 1.0 disallows most control characters and surrogate code points.
    return re.sub(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", value)[:32767]


def csv_safe(value: str) -> str:
    value = clean_text(value)
    # Excel may interpret cells beginning with whitespace/control + formula markers.
    if re.sub(r"^[\s\ufeff\u200b\u200c\u200d]+", "", value).startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def rows_for(records: list[Record]) -> list[list[str | Decimal]]:
    rows: list[list[str | Decimal]] = [list(COLUMNS)]
    for record in records:
        data = record.public()
        data["flags"] = " | ".join(record.flags)
        rows.append([record.total if key == "total" and record.total is not None
                     else str(data[key]) for key in COLUMNS])
    return rows


def xml_bytes(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def sheet_xml(rows: list[list[str | Decimal]]) -> bytes:
    root = ET.Element("worksheet", {"xmlns": MAIN})
    views = ET.SubElement(root, "sheetViews")
    view = ET.SubElement(views, "sheetView", {"workbookViewId": "0"})
    ET.SubElement(view, "pane", {"ySplit": "1", "topLeftCell": "A2",
                                "activePane": "bottomLeft", "state": "frozen"})
    cols = ET.SubElement(root, "cols")
    for pos, width in enumerate((28, 26, 18, 14, 18, 12, 14, 65, 28), 1):
        ET.SubElement(cols, "col", {"min": str(pos), "max": str(pos),
                                   "width": str(width), "customWidth": "1"})
    sheet = ET.SubElement(root, "sheetData")
    for row_index, values in enumerate(rows, 1):
        row = ET.SubElement(sheet, "row", {"r": str(row_index)})
        for col_index, value in enumerate(values):
            ref = chr(ord("A") + col_index) + str(row_index)
            if isinstance(value, Decimal) and abs(value) < Decimal("1000000000000"):
                cell = ET.SubElement(row, "c", {"r": ref, "t": "n"})
                ET.SubElement(cell, "v").text = str(value)
            else:
                cell = ET.SubElement(row, "c", {"r": ref, "t": "inlineStr"})
                inline = ET.SubElement(cell, "is")
                ET.SubElement(inline, "t", {"xml:space": "preserve"}).text = clean_text(str(value))
    if rows:
        ET.SubElement(root, "autoFilter", {"ref": f"A1:I{len(rows)}"})
    return xml_bytes(root)


def write_xlsx(path: Path, rows: list[list[str | Decimal]]) -> None:
    types = ET.Element("Types", {"xmlns": CT})
    ET.SubElement(types, "Default", {"Extension": "rels", "ContentType": "application/vnd.openxmlformats-package.relationships+xml"})
    ET.SubElement(types, "Default", {"Extension": "xml", "ContentType": "application/xml"})
    ET.SubElement(types, "Override", {"PartName": "/xl/workbook.xml",
                                     "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"})
    ET.SubElement(types, "Override", {"PartName": "/xl/worksheets/sheet1.xml",
                                     "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"})
    rels = ET.Element("Relationships", {"xmlns": PKG})
    ET.SubElement(rels, "Relationship", {"Id": "rId1", "Type": REL + "/officeDocument", "Target": "xl/workbook.xml"})
    wb = ET.Element("workbook", {"xmlns": MAIN, "xmlns:r": REL})
    sheets = ET.SubElement(wb, "sheets")
    ET.SubElement(sheets, "sheet", {"name": "Review", "sheetId": "1", "r:id": "rId1"})
    wb_rels = ET.Element("Relationships", {"xmlns": PKG})
    ET.SubElement(wb_rels, "Relationship", {"Id": "rId1", "Type": REL + "/worksheet", "Target": "worksheets/sheet1.xml"})
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        for name, content in (
            ("[Content_Types].xml", xml_bytes(types)), ("_rels/.rels", xml_bytes(rels)),
            ("xl/workbook.xml", xml_bytes(wb)), ("xl/_rels/workbook.xml.rels", xml_bytes(wb_rels)),
            ("xl/worksheets/sheet1.xml", sheet_xml(rows)),
        ):
            archive.writestr(name, content)


def export(records: list[Record], out: Path) -> None:
    # Refuse to overwrite any existing folder, including an empty one.
    out.mkdir(parents=True, exist_ok=False)
    rows = rows_for(records)
    with (out / "review.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        for row in rows:
            writer.writerow([csv_safe(str(value)) for value in row])
    with (out / "review.json").open("x", encoding="utf-8") as stream:
        json.dump({"schema_version": 1, "documents": [r.public() for r in records]},
                  stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    write_xlsx(out / "review.xlsx", rows)
