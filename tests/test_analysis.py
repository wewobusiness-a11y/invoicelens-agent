from decimal import Decimal
import unittest

from invoicelens.analyze import money, parse_text, mark_duplicates, currencies

BASE = """Supplier: Example Studio
Invoice # INV-4
Date: 2027-01-05
Line total: 40.00 USD
Line total: 60.00 USD
Total: 100.00 USD
"""


class MoneyTests(unittest.TestCase):
    def test_formats(self):
        for text, expected in [
            ("1 234,56", "1234.56"), ("1\u00a0234.56", "1234.56"),
            ("1,234.56", "1234.56"), ("1.234,56", "1234.56"),
            ("1234", "1234.00"), ("-12.5", "-12.50"), ("1,234,567", "1234567.00"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(money(text), Decimal(expected))

    def test_ambiguous_or_invalid(self):
        for text in ("", "abc", "0.123", "12,34,567", "1.2.3", "1e6", "99999999999999999"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                money(text)


class ParsingTests(unittest.TestCase):
    def test_english(self):
        r = parse_text("a.txt", BASE)
        self.assertEqual((r.supplier, r.invoice_id, r.date, r.total, r.currency),
                         ("Example Studio", "INV-4", "2027-01-05", Decimal("100.00"), "USD"))
        self.assertFalse(r.flags)

    def test_russian(self):
        r = parse_text("a.txt", "Поставщик: Бумага\nСчет № А-22\nДата: 05.01.2027\nИтого к оплате: 1 234,56 руб.")
        self.assertEqual((r.supplier, r.invoice_id, r.date, r.total, r.currency),
                         ("Бумага", "А-22", "2027-01-05", Decimal("1234.56"), "RUB"))
        self.assertFalse(r.flags)

    def test_missing_fields_never_invented(self):
        r = parse_text("a.txt", "Hello there")
        self.assertIsNone(r.total)
        self.assertEqual(r.supplier, "")
        self.assertEqual(r.public()["status"], "Review")
        self.assertGreaterEqual(len(r.flags), 3)

    def test_conflicting_totals(self):
        r = parse_text("a", BASE + "Amount due: 80.00 USD\n")
        self.assertIsNone(r.total)
        self.assertTrue(any("conflicting total" in f for f in r.flags))

    def test_line_mismatch(self):
        r = parse_text("a", BASE.replace("100.00 USD", "101.00 USD"))
        self.assertTrue(any("Line totals differ" in f for f in r.flags))

    def test_tax_is_not_a_total(self):
        r = parse_text("a", "Supplier: A\nDate: 2027-01-01\nTotal tax: 20.00 USD\n")
        self.assertIsNone(r.total)

    def test_ambiguous_date(self):
        r = parse_text("a", BASE.replace("2027-01-05", "03/04/2027"))
        self.assertFalse(r.date)
        self.assertTrue(any("Ambiguous" in f for f in r.flags))

    def test_unambiguous_slash_date(self):
        r = parse_text("a", BASE.replace("2027-01-05", "13/04/2027"))
        self.assertEqual(r.date, "2027-04-13")

    def test_invalid_date(self):
        r = parse_text("a", BASE.replace("2027-01-05", "2027-02-31"))
        self.assertFalse(r.date)
        self.assertTrue(any("Invalid date" in f for f in r.flags))

    def test_multiple_suppliers(self):
        r = parse_text("a", BASE + "Vendor: Other Studio\n")
        self.assertFalse(r.supplier)
        self.assertTrue(any("Conflicting suppliers" in f for f in r.flags))

    def test_multiple_currencies(self):
        r = parse_text("a", BASE.replace("100.00 USD", "100.00 USD EUR"))
        self.assertFalse(r.currency)
        self.assertTrue(any("Multiple currencies" in f for f in r.flags))

    def test_dollar_sign_not_assumed_usd(self):
        self.assertEqual(currencies("$100.00"), set())

    def test_dates_prefer_labeled(self):
        r = parse_text("a", BASE + "Payment scheduled 2027-02-01\n")
        self.assertEqual(r.date, "2027-01-05")

    def test_different_vendors_not_duplicate(self):
        a = parse_text("a", BASE)
        b = parse_text("b", BASE.replace("Example Studio", "Other Studio"))
        mark_duplicates([a, b])
        self.assertFalse(b.duplicate_of)

    def test_duplicate_invoice_with_different_total(self):
        a = parse_text("a", BASE)
        b = parse_text("b", BASE.replace("100.00 USD", "101.00 USD"))
        mark_duplicates([a, b])
        self.assertEqual(b.duplicate_of, "a")
        self.assertTrue(any("different total" in f for f in b.flags))
        self.assertTrue(a.flags)

    def test_exact_hash_duplicate(self):
        a = parse_text("a", "unstructured", "abc")
        b = parse_text("b", "unstructured", "abc")
        mark_duplicates([a, b])
        self.assertEqual(b.duplicate_of, "a")

    def test_fallback_duplicate_without_id(self):
        text = "Supplier: Studio\nDate: 2027-01-05\nTotal: 10.00 EUR"
        a, b = parse_text("a", text), parse_text("b", text)
        mark_duplicates([a, b])
        self.assertEqual(b.duplicate_of, "a")
