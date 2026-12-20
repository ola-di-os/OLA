# Synthetic invoice fixtures

This directory is populated by the invoice spike runner with 24 fully fictional, single-page, text-layer PDF invoices and one expected-result JSON file per PDF. All supplier names and invoice references are invented. The corpus covers English, Polish and French labels; EUR, PLN, USD and GBP; 0%, 6%, 12% and 21% arithmetic rates; discounts, multiple line items, ambiguous nearby amounts, a credit note, missing fields and intentional inconsistencies.

The PDFs are uploaded via the existing authenticated HTTP POST /documents route and stored by the encrypted document store. Expected JSON files are mock-provider fixtures and do not represent ground-truth performance of an LLM.

Materialize the files by running `python scripts/invoice_spike.py --mode mock` from the repository root, or by running the invoice spike test. The aggregate result and one example decision report are written under reports/invoice-spike/ and docs/invoice-pilot/examples/.
