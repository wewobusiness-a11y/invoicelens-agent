# InvoiceLens

A local, review-first invoice and receipt triage tool. Give it a folder of documents and get a spreadsheet with extracted fields, possible duplicates, and totals that need checking.

**No payments, no cloud API, no changes to source files.** This is a conservative assistant, not an accounting system. It only extracts fields it can identify and marks uncertainty for human review.

## Quick demo

Requires Python 3.10 or later. From the repository directory:

~~~sh
python -m invoicelens examples --out demo-report
~~~

Open `demo-report/review.xlsx`, `review.csv`, or `review.json`. The output directory must be new. The example contains fictional data: one clean invoice, a duplicate pair, and an invoice whose line totals do not reconcile. No packages or API keys are needed for text files.

For a real folder:

~~~sh
python -m invoicelens path/to/invoices --out path/to/new-report
~~~

Use `--recursive` to include subfolders. Use `--fail-on-review` for a nonzero exit code when any document needs review.

## Desktop interface

On Windows, install Python 3.10+ with Tk support, then double-click `start-windows.bat`. On macOS or Linux, run:

~~~sh
python -m invoicelens.gui
~~~

Choose a folder or file, select **Проверить**, inspect the rows, then select **Экспорт отчёта**. Export creates a new timestamped folder under the location you choose. Source documents are never edited.

## PDF and image support

- **Text PDFs:** install the optional dependency with `python -m pip install ".[pdf]"`. Encrypted and scanned PDFs are flagged for review; scanned pages can be exported to images first.
- **Images:** install Tesseract locally and its language data, then pass `--ocr --language rus+eng` or enable OCR in the desktop interface. Tesseract must be on PATH. Only use language codes installed on your machine.
- Files are limited to 25 MiB, PDFs to 50 pages, and batches to 500 documents. Unreadable supported files are reported for review; unrelated file extensions are ignored.

Optional installation may download packages. Document processing itself does not call a network service.

## What is checked

- Explicit supplier, invoice number, date, total and currency labels in English and Russian.
- Common decimal formats, including 1 234,56 and 1,234.56. Ambiguous dates and conflicting totals are flagged rather than guessed.
- Exact file duplicates, and potential duplicates by supplier and invoice number. A weaker date/amount match is used when the document has no number.
- Explicit line totals versus the document total. Tax, shipping and discounts can explain differences; a person must verify them.
- CSV cells are escaped against spreadsheet formula injection; XLSX values are written as text or numeric cells, not formulas.

Results are only as reliable as the input and OCR. Always verify the original document before using an amount, approving an invoice, or making a payment. Extraction does not establish that an invoice is genuine.

## Privacy and security

Reports contain supplier names and amounts. Store them securely. The tool does not upload documents or perform payments. Do not commit real invoices, customer data or secrets to a public repository. Treat untrusted PDFs and images as untrusted input; local parsers and OCR tools should be kept up to date.

## Development

~~~sh
python -m unittest discover -s tests -v
~~~

The core has no runtime dependencies. CI runs tests on Windows, macOS and Linux. PDF tests run when `pypdf` is installed. Contributions with anonymized or synthetic examples are welcome; never attach real confidential documents to public issues.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Licensed under [MIT](LICENSE).
