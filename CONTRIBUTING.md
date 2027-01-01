# Contributing

Issues and pull requests are welcome. Use synthetic or fully anonymized examples only; never upload invoices containing personal or business data.

1. Reproduce the problem with a small text fixture in `examples/` or a test.
2. Run `python -m unittest discover -s tests -v`.
3. Describe the expected and actual output and any limitations in your pull request.

Changes should preserve local-only processing, avoid modifying source documents, and flag uncertain values instead of guessing. For new document formats, add tests for malformed and ambiguous inputs as well as a successful example.
