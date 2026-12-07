# B5 invoice pilot - defect register

CI evidence below applies only to the exact source SHA shown. At HEAD b04cb6d28e66cca637e2102c5c61d3014a3c545a, all 15 PR workflows and the push Python Package CI completed successfully; the full application suite and offline signed-approval contract suite passed. A single-invoice selector and its regression test were added after that SHA and require their own CI result before being treated as validated.

| ID | Priority | Status | Evidence / closure rule |
|---|---|---|---|
| B5-P0-01 strict paid service dispatch | P0 | CLOSED (regression CI) | Exact invoice.verify contract and exclusive paid dispatch remained covered; latest SHA Python package CI push run 47765870305 and PR run 47765876261 succeeded; the exclusive invoice.verify paid dispatch remains covered. |
| B5-P0-02 original PDF integrity | P0 | CLOSED (regression CI) | Original encrypted PDF, SHA-256, owner/tenant binding, storage version and tamper fail-closed tests passed in the full application suite on SHA 382fbb6; the 24-case spike now exercises the authenticated POST /documents route. |
| B5-P0-03 real Model A contract | P0 | CODE CONTRACT CLOSED; REAL INVOCATION OPEN | Deterministic fallback is rejected by production path; provider/model/response/prompt digest required. Mock spike is explicitly fixture/test_mock. No real provider invocation has been run. |
| B5-P0-04 IGOR source verification | P0 | CLOSED (mock fixture path) | The 24-case mock spike test passed on SHA 382fbb6; all 24 fixtures were uploaded through authenticated POST /documents and independently verified by IGOR against encrypted source PDFs, source citations, arithmetic and paid-order context. This is not a real-model quality claim. |
| B5-P0-05 customer decision report result | P0 | CLOSED (code/test) | The report implementation tests were first green on SHA 5ec0a5bf and were rerun in the full application suite on SHA 382fbb6; Python package CI push/PR and OLA Decision Evidence Gate succeeded. Tests assert the exact object checked by IGOR is the report object, the canonical business-result digest matches, a changed result is rejected, legacy reports retain their old body, and report_review digest detects tampering. Adding fields changes report_sha256 because it hashes the entire report body; signing/Human Gate/nonce algorithms were not changed. |
| B5-P0-06 real-model extraction quality | P0 | OPEN / REAL RUN BLOCKED BY ACCESS | Only close after all 24 cases pass a real provider run and extraction metrics are reviewed. In the current ChatGPT execution container, OLA_LLM_MODE, OLA_LLM_PROVIDER, OLA_LLM_MODEL, OPENAI_API_KEY and the Ollama model/endpoint settings were NOT_SET; the two document-key variables were also NOT_SET. No real request was made. Mock results do not close this item. |
| B5-P1-01 versioned business-result contract | P1 | CLOSED (regression CI) | ola.invoice-business-result.v1, service version and canonical digest validated by the full application suite on SHA 382fbb6. |
| B5-P1-02 source and context negative cases | P1 | CLOSED (regression CI) | On SHA 974c81c, Python package push/PR succeeded; tests cover source number formats, owner-scoped duplicate scan, future date, mixed currency, multi-rate limitation and missing required fields. Spike integration suite, authenticated upload counter and exact field-breakdown assertions passed on SHA 382fbb6. |
| B5-P1-03 PostgreSQL paid-order end-to-end | P1 | OPEN / STRIPE TEST ACCESS UNVERIFIED | OLA paid-order PostgreSQL contract workflow passed, but a real Stripe-test-mode invoice through paid worker, Human Gate, report review and customer delivery has not been demonstrated. In the current execution container STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET and OLA_STRIPE_PRICE_ID were NOT_SET; no Stripe account mode could be confirmed and no payment or webhook call was attempted. Repository code is sandbox-only: it rejects non-test keys, live-mode sessions/events and non-cs_test_ sessions. Some PostgreSQL integration tests may be skipped without OLA_TEST_POSTGRES_URL. |
| B5-P1-04 missing currency classification | P1 | CLOSED (Python package CI) | IGOR classifies absent/blank currency as UNRESOLVED, matching business_runtime; malformed non-empty currency remains DISCREPANCY. Regression test `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy` passed in Python package PR run 47773795657 on exact SHA 037ca668364d6c0dabe3c25e2fb0620cbcea4dea. |
| B5-P1-05 reviewer cannot preview report before approval | P1 | OPEN / OUT OF B5 SCOPE | The existing `POST /checkout-orders/{order_id}/review-report` accepts a digest and evidence tip but there is no separate customer-facing pre-approval report-preview endpoint. This branch does not change report-review/release behavior. Pilot requires a controlled out-of-band operator procedure to inspect the exact result and verify its digest before approval; a supported reviewer preview requires a separately authorized scope change. |
| B5-P1-06 provider spend cap is external to the spike | P1 | OPEN / NOT VERIFIABLE FROM RUNTIME | The adapter has no internal provider spend ceiling. The current execution environment has no provider key and no provider-console access, so an account/project hard cap cannot be confirmed. Real mode must remain blocked until an operator verifies a provider-side limit and approves the model/budget. |
| B5-P2-02 versioned customer example artifact | P2 | OPEN / GENERATOR VERIFIED | The spike runner generates `docs/invoice-pilot/examples/synthetic-customer-report.json` and `reports/invoice-spike/invoice-spike-mock.json` when `python scripts/invoice_spike.py --mode mock` runs; CI tests assert the files are generated. Only `docs/invoice-pilot/examples/README.md` is tracked in Git, and the run output is not retained as a CI artifact. The customer-pack example must be materialized from a verified clean checkout and committed as a synthetic-only report before presenting the repository itself as a self-contained client pack. No fabricated report was committed.
| B5-P2-01 decision.candidate in report evidence_ids | P2 | CLOSED (Python package CI) | A canonical UUID is reserved before decision_report sealing, included in evidence_ids, and passed to the existing V4 writer. The candidate payload stores report_sha256. No digest cycle, columns, V4 payload envelope, hash material, append-only policy, or Human Gate behavior changed. The NINA/IGOR integration and V4 writer tests passed in Python package PR run 47773795657 on exact SHA 037ca668364d6c0dabe3c25e2fb0620cbcea4dea. |

## Mock spike result (CI, SHA 382fbb6)

- 24/24 synthetic PDFs passed authenticated HTTP POST /documents, encrypted document intake, business_runtime, IGOR and report-payload checks.
- 13/13 intentional defect cases were classified DISCREPANCY or UNRESOLVED.
- False alarms: 0. Missed intentional errors: 0.
- Field mismatches: none.
- IGOR verified: 24. IGOR blocked/failed: 0.
- Model evidence: fixture mock only; this does not establish model accuracy.
- Exact detected-anomaly field counts: invoice_number 5; supplier_name 1; currency 1; date 1; net_amount 1; vat_rate_percent 2; vat_amount 2; gross_amount 2.
- All 15 PR workflow gates and the push Python package CI completed successfully on this SHA: Python package, Decision Evidence, NINA/IGOR, paid-order PostgreSQL contract, Evidence Graph, NINA TDD, E2E, stress, provenance mutation/final, product, local staging rehearsal, state continuity, project continuity and Ollama runtime.
- The Ollama gate proves a general real six-agent runtime and standalone verification only. It does not invoke paid invoice.verify on the 24 PDFs and does not close B5-P0-06.
- PDF and expected JSON files are materialized by the CLI/tests into tests/fixtures/invoices; the generated binary/JSON corpus is not committed as 48 individual Git blobs.

## Immutable boundary

No new agents, replacement of NINA/IGOR, ledger redesign, Human Gate changes, signed-approval changes, nonce changes, report-release changes, Stripe changes, migrations, deployment or key provisioning are part of this branch.


## Candidate fix evidence (not yet CI-closed)

- `tests/test_igor_invoice_verify.py` now asserts canonical business-result bytes in `decision_report` equal the object captured at the IGOR verification boundary, checks the candidate ID appears in the report, and checks the candidate payload stores the resulting report digest.
- `tests/test_evidence_writer_v4.py` checks preallocated canonical UUID acceptance, invalid UUID rejection and unchanged V4 chain verification.
- `tests/test_igor_invoice_verify.py` adds the missing-currency regression: business_runtime emits `UNRESOLVED`, while IGOR verifies that classification rather than converting it to `DISCREPANCY` or `BLOCK`.
- Latest code/test SHA with successful Python package PR run: `037ca668364d6c0dabe3c25e2fb0620cbcea4dea` (`47773795657`). Critical lint, full application suite and offline signed-approval contract tests passed. Fourteen other PR gates were still queued; this is not a full release-gate pass.


## Access and CI verification — 7 December 2026

### Provider and document-key access

The current ChatGPT execution container was inspected using presence-only checks; values were not read or logged. The following required variables were all `NOT_SET`:

- OpenAI: `OLA_LLM_MODE`, `OLA_LLM_PROVIDER`, `OLA_LLM_MODEL`, `OPENAI_API_KEY`.
- Ollama: `OLLAMA_MODEL`, `OLLAMA_BASE_URL` (and no local OLA provider configuration was present).
- Document encryption: `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON`, `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`.

There was no local repository checkout in that container. A read-only Replit inspection was attempted twice but returned no response; therefore the Replit environment's variables and source revision remain unverified. The NOT_SET result applies only to this task's ChatGPT execution container, not to Replit or any separately provisioned staging host. No provider request was made and no model cost was incurred.

### Stripe access

The following variables were `NOT_SET` in the same execution container: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `OLA_STRIPE_PRICE_ID`. Therefore Stripe account access and credential mode could not be established; no checkout, payment or webhook call was made.

The repository itself is explicitly sandbox-only:
- `app/revenue.py` accepts only test secret-key types and rejects live-mode configuration.
- `app/main.py` requires a `cs_test_` Checkout Session.
- `app/stripe_webhook.py` rejects events/sessions where `livemode` is not false and requires the webhook secret and configured sandbox Price ID.

This source-level guard is not evidence that a test-mode Stripe credential is available.

### CI evidence at pre-selector HEAD

For exact HEAD `b04cb6d28e66cca637e2102c5c61d3014a3c545a`:
- 15/15 pull-request workflows completed successfully; the push Python Package CI also succeeded.
- Python Package CI PR run `47774388584` completed all steps successfully: critical lint reported zero selected errors, `pytest -q tests` completed successfully, and `PYTHONPATH=. pytest -q contract_tests` completed successfully. Some tests in the application suite were skipped.
- This is mock/regression CI evidence only. It is not a Model A invoice extraction run or a Stripe payment proof.

### Single-invoice selector added

The spike runner now accepts `--case-id invoice-003` to execute one named fixture, then the existing no-selector command executes all 24. A new test asserts exactly one authenticated PDF upload, one IGOR verification and fixture-mock labelling for the selected case. The new selector/test commit is not covered by the older `b04cb6d` CI evidence; its own latest branch CI must pass before this change is considered validated.

No secrets were inspected beyond presence checks. No values were printed, written to the ledger, added to files, or committed. No real provider request, Stripe operation, merge, migration, key provisioning or deployment was performed.
