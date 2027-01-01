"""Deterministic, conservative extraction and review rules."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata


@dataclass
class Record:
    source: str
    supplier: str = ""
    invoice_id: str = ""
    date: str = ""
    total: Decimal | None = None
    currency: str = ""
    flags: list[str] = field(default_factory=list)
    duplicate_of: str = ""
    fingerprint: str = field(default="", repr=False)

    def flag(self, message: str) -> None:
        if message not in self.flags:
            self.flags.append(message)

    def public(self) -> dict:
        return {
            "source": self.source, "supplier": self.supplier,
            "invoice_id": self.invoice_id, "date": self.date,
            "total": str(self.total) if self.total is not None else "",
            "currency": self.currency, "status": "Review" if self.flags else "Extracted",
            "flags": list(self.flags), "duplicate_of": self.duplicate_of,
        }


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def money(value: str) -> Decimal:
    """Parse common decimal/thousands formats; reject ambiguous grouping."""
    s = re.sub(r"[\s\u00a0\u202f']", "", value).replace("−", "-")
    if not re.fullmatch(r"-?\d+(?:[.,]\d+)*", s):
        raise ValueError("Invalid amount")
    negative = s.startswith("-")
    if negative:
        s = s[1:]
    separators = [i for i, c in enumerate(s) if c in ".,"]
    if not separators:
        canonical = s
    else:
        last = separators[-1]
        fraction = s[last + 1:]
        head = s[:last]
        if len(fraction) in (1, 2):
            groups = re.split(r"[.,]", head)
            if len(groups) > 1 and not (1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])):
                raise ValueError("Invalid thousands grouping")
            canonical = "".join(groups) + "." + fraction
        else:
            groups = re.split(r"[.,]", s)
            if not (1 <= len(groups[0]) <= 3 and groups[0] != "0"
                    and all(len(g) == 3 for g in groups[1:])):
                raise ValueError("Ambiguous amount")
            canonical = "".join(groups)
    try:
        result = Decimal(("-" if negative else "") + canonical)
    except InvalidOperation as exc:
        raise ValueError("Invalid amount") from exc
    if abs(result) > Decimal("1000000000000000"):
        raise ValueError("Amount exceeds supported range")
    return result.quantize(Decimal("0.01"))


NUMBER = r"[-−]?(?:\d{1,3}(?:[ \u00a0\u202f']\d{3})+|\d+)(?:[.,]\d+)*"
CURRENCY = r"(?:RUB|USD|EUR|GBP|KZT|руб(?:\.|лей|ля)?|₽|€|£|\$)"
TOTAL = re.compile(
    r"^\s*(?P<label>итого?(?:\s+к\s+оплате)?|всего(?:\s+к\s+оплате)?|к\s+оплате|общая\s+сумма|"
    r"grand\s+total|amount\s+due|total\s+due|balance\s+due|total)"
    r"\s*[:=]?\s*(?:" + CURRENCY + r"\s*)?(?P<amount>" + NUMBER + r")",
    re.IGNORECASE,
)
LINE_TOTAL = re.compile(r"^\s*(?:line\s+total|сумма\s+позиции)\s*[:=]?\s*(?:" + CURRENCY + r"\s*)?(" + NUMBER + r")", re.I)
DATE_RE = re.compile(r"(?<!\d)(?:(\d{4})-(\d{2})-(\d{2})|(\d{2})\.(\d{2})\.(\d{4})|(\d{2})/(\d{2})/(\d{4}))(?!\d)")
DATE_LABEL = re.compile(r"^\s*(?:invoice\s+date|date|дата(?:\s+сч[её]та)?|от)\s*[:=]?", re.I)
SUPPLIER = re.compile(r"^\s*(?:supplier|vendor|seller|поставщик|продавец)\s*[:=]\s*(.+?)\s*$", re.I)
INVOICE = re.compile(r"^\s*(?:invoice|сч[её]т(?:-фактура)?|receipt|чек)\s*(?:no\.?|number|№|#)\s*[:=]?\s*([\w./-]+)", re.I)


def currencies(line: str) -> set[str]:
    found = set(re.findall(r"(?<![A-Za-z])(RUB|USD|EUR|GBP|KZT)(?![A-Za-z])", line.upper()))
    if re.search(r"₽|руб(?:\.|лей|ля|\b)", line, re.I):
        found.add("RUB")
    if "€" in line:
        found.add("EUR")
    if "£" in line:
        found.add("GBP")
    # A bare dollar sign is not enough to distinguish USD from other dollars.
    return found


def parse_text(source: str, text: str, fingerprint: str = "") -> Record:
    record = Record(source=source, fingerprint=fingerprint)
    lines = text.splitlines()
    suppliers = {m.group(1).strip()[:200] for line in lines if (m := SUPPLIER.match(line))}
    ids = {m.group(1).strip()[:100] for line in lines if (m := INVOICE.match(line))}
    if len(suppliers) == 1:
        record.supplier = next(iter(suppliers))
    elif len(suppliers) > 1:
        record.flag("Conflicting suppliers.")
    if not record.supplier:
        record.flag("Supplier not confidently identified.")
    if len(ids) == 1:
        record.invoice_id = next(iter(ids))
    elif len(ids) > 1:
        record.flag("Conflicting document numbers.")

    labeled_dates, all_dates = set(), set()
    for line in lines:
        for m in DATE_RE.finditer(line):
            try:
                if m.group(1):
                    parsed = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                elif m.group(4):
                    parsed = date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
                else:
                    a, b, year = int(m.group(7)), int(m.group(8)), int(m.group(9))
                    if a <= 12 and b <= 12 and a != b:
                        record.flag("Ambiguous slash-formatted date.")
                        continue
                    day, month = (a, b) if a > 12 else (b, a)
                    parsed = date(year, month, day)
            except ValueError:
                record.flag("Invalid date encountered.")
                continue
            all_dates.add(parsed.isoformat())
            if DATE_LABEL.match(line):
                labeled_dates.add(parsed.isoformat())
    dates = labeled_dates or all_dates
    if len(dates) == 1:
        record.date = next(iter(dates))
    elif len(dates) > 1:
        record.flag("Multiple possible document dates.")
    if not record.date:
        record.flag("Document date not confidently identified.")

    totals: list[tuple[str, Decimal]] = []
    line_totals: list[Decimal] = []
    for line in lines:
        if m := TOTAL.match(line):
            try:
                totals.append((line, money(m.group("amount"))))
            except ValueError:
                record.flag("An amount has ambiguous or invalid formatting.")
        if m := LINE_TOTAL.match(line):
            try:
                line_totals.append(money(m.group(1)))
            except ValueError:
                record.flag("A line total has invalid formatting.")
    if totals:
        amounts = {amount for _, amount in totals}
        if len(amounts) == 1:
            record.total = next(iter(amounts))
        else:
            record.flag("Multiple conflicting total amounts; choose the correct one.")
        codes = set().union(*(currencies(line) for line, _ in totals))
    else:
        codes = currencies(text)
    if len(codes) == 1:
        record.currency = next(iter(codes))
    elif len(codes) > 1:
        record.flag("Multiple currencies; verify the total currency.")
    if not record.currency:
        record.flag("Currency not confidently identified.")
    if record.total is None:
        record.flag("Total not confidently identified.")
    elif line_totals and sum(line_totals, Decimal("0.00")) != record.total:
        record.flag("Line totals differ from the document total; check tax or discounts.")
    return record


def mark_duplicates(records: list[Record]) -> None:
    seen_hash: dict[str, Record] = {}
    seen_id: dict[tuple[str, str], Record] = {}
    seen_amount: dict[tuple[str, str, str, Decimal], Record] = {}
    for item in records:
        prior = seen_hash.get(item.fingerprint) if item.fingerprint else None
        id_key = (normalize(item.supplier), normalize(item.invoice_id))
        if not prior and all(id_key):
            prior = seen_id.get(id_key)
        amount_key = (normalize(item.supplier), item.date, item.currency, item.total)
        if not prior and not item.invoice_id and item.supplier and item.date and item.currency and item.total is not None:
            prior = seen_amount.get(amount_key)
        if prior:
            item.duplicate_of = prior.source
            item.flag("Possible duplicate; compare with the referenced document.")
            prior.flag("Another document may be a duplicate.")
            if prior.total is not None and item.total is not None and (
                    prior.total != item.total or prior.currency != item.currency):
                item.flag("Possible duplicate has a different total or currency.")
                prior.flag("Possible duplicate has a different total or currency.")
        if item.fingerprint:
            seen_hash.setdefault(item.fingerprint, item)
        if all(id_key):
            seen_id.setdefault(id_key, item)
        if item.supplier and item.date and item.currency and item.total is not None:
            seen_amount.setdefault(amount_key, item)
