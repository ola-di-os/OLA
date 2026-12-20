# Synthetic customer report example

Run python scripts/invoice_spike.py --mode mock from the repository root.

After the synthetic PDF corpus has passed business-runtime and IGOR checks, the script writes synthetic-customer-report.json here. The JSON includes the explicit business_result, its business_result_sha256 and the report report_sha256.

The file is deliberately marked by its model.invocation_type = test_mock and provider = fixture. It is an example of report structure and source-citation presentation, not evidence that a real model can read invoices, not a Human Gate approval and not a customer report that has been released.
