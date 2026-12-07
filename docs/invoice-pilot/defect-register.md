# B5 invoice pilot - defect register

CI evidence below applies only to the exact source SHA shown. On 7 December 2026, the latest implementation candidate is `b4adeeb9397681e3609a26db8a2236a81de93120`; its Python Package CI and other selected workflows have not yet completed at the time of this update. The earlier fully green HEAD `4314be5ea2e87123bb25d8c59a6744e5a78cbece` passed 16/16 workflows, including Python application and contract tests, but it does not cover the current Ollama adapter, retry, model-call budget, metadata or key-helper changes.

| ID | Priority | Status | Evidence / closure rule |
|---|---|---|---|
| B5-P0-01 strict paid service dispatch | P0 | CLOSED (regression CI) | Exact invoice.verify contract and exclusive paid dispatch remained covered; latest SHA Python package CI push run 47765870305 and PR run 47765876261 succeeded; the exclusive invoice.verify paid dispatch remains covered. |
| B5-P0-02 original PDF integrity | P0 | CLOSED (regression CI) | Original encrypted PDF, SHA-256, owner/tenant binding, storage version and tamper fail-closed tests passed in the full application suite on SHA 382fbb6; the 24-case spike now exercises the authenticated POST /documents route. |
| B5-P0-03 real Model A contract | P0 | PARTIAL / REAL INVOICE RUN OPEN | The invoice path fails closed without real provider/model/response provenance. OpenAI still requires its provider response ID. Ollama now derives and labels a response fingerprint from provider, model, created_at and response content; this is explicitly not a provider-issued ID. Structured JSON schema, 4096 context, 1024 output-token default and 180s invoice timeout are implemented. New tests are pending CI on HEAD b4adeeb; no local real invoice has been run. |
| B5-P0-04 IGOR source verification | P0 | CLOSED (mock fixture path) | The 24-case mock spike test passed on SHA 382fbb6; all 24 fixtures were uploaded through authenticated POST /documents and independently verified by IGOR against encrypted source PDFs, source citations, arithmetic and paid-order context. This is not a real-model quality claim. |
| B5-P0-05 customer decision report result | P0 | CLOSED (code/test) | The report implementation tests were first green on SHA 5ec0a5bf and were rerun in the full application suite on SHA 382fbb6; Python package CI push/PR and OLA Decision Evidence Gate succeeded. Tests assert the exact object checked by IGOR is the report object, the canonical business-result digest matches, a changed result is rejected, legacy reports retain their old body, and report_review digest detects tampering. Adding fields changes report_sha256 because it hashes the entire report body; signing/Human Gate/nonce algorithms were not changed. |
| B5-P0-06 real-model extraction quality | P0 | OPEN / USER LOCAL RUN REQUIRED | Only close after the user runs first one synthetic invoice, then all 24, using local Ollama and reviews source citations, extracted fields, IGOR and error metrics. No access to the Windows laptop is available to this executor; no real invoice or model request has been run here. The selected `qwen3.5:4b` run measures only that model and does not prove a future production model or real customer-document accuracy. |
| B5-P1-01 versioned business-result contract | P1 | CLOSED (regression CI) | ola.invoice-business-result.v1, service version and canonical digest validated by the full application suite on SHA 382fbb6. |
| B5-P1-02 source and context negative cases | P1 | CLOSED (regression CI) | On SHA 974c81c, Python package push/PR succeeded; tests cover source number formats, owner-scoped duplicate scan, future date, mixed currency, multi-rate limitation and missing required fields. Spike integration suite, authenticated upload counter and exact field-breakdown assertions passed on SHA 382fbb6. |
| B5-P1-03 PostgreSQL paid-order end-to-end | P1 | OPEN / STRIPE TEST ACCESS UNVERIFIED | OLA paid-order PostgreSQL contract workflow passed, but a real Stripe-test-mode invoice through paid worker, Human Gate, report review and customer delivery has not been demonstrated. In the current execution container STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET and OLA_STRIPE_PRICE_ID were NOT_SET; no Stripe account mode could be confirmed and no payment or webhook call was attempted. Repository code is sandbox-only: it rejects non-test keys, live-mode sessions/events and non-cs_test_ sessions. Some PostgreSQL integration tests may be skipped without OLA_TEST_POSTGRES_URL. |
| B5-P1-04 missing currency classification | P1 | CLOSED (Python package CI) | IGOR classifies absent/blank currency as UNRESOLVED, matching business_runtime; malformed non-empty currency remains DISCREPANCY. Regression test `test_igor_classifies_missing_currency_as_unresolved_not_discrepancy` passed in Python package PR run 47773795657 on exact SHA 037ca668364d6c0dabe3c25e2fb0620cbcea4dea. |
| B5-P1-05 reviewer cannot preview report before approval | P1 | OPEN / OUT OF B5 SCOPE | The existing `POST /checkout-orders/{order_id}/review-report` accepts a digest and evidence tip but there is no separate customer-facing pre-approval report-preview endpoint. This branch does not change report-review/release behavior. Pilot requires a controlled out-of-band operator procedure to inspect the exact result and verify its digest before approval; a supported reviewer preview requires a separately authorized scope change. |
| B5-P1-06 provider spend cap is external to the spike | P1 | PARTIAL / OPEN FOR REMOTE PROVIDERS | Real spike now has a hard inference-call cap: default one call per selected invoice, configurable with `--max-model-calls`; use 3 for a one-invoice smoke with two retries and 72 for 24 invoices with two retries each. This limits requests, not provider spend. OpenAI/remote model budgets still require an operator-confirmed provider-side cap; local Ollama uses laptop resources instead of provider API billing. |
| B5-P1-07 Ollama JSON retry and inference-call cap | P1 | CODE AND TESTS ADDED / CI PENDING | Invalid JSON or wrong exact schema may be retried at most twice; source/value/arithmetic/IGOR failures are not retried. Call cap stops before the next inference request. Test coverage added for one retry, exhaustion with zero ledger write, and cap enforcement; verify exact HEAD CI before closure. |
| B5-P2-03 local key helper and model metadata | P2 | CODE AND TESTS ADDED / CI PENDING | `scripts/invoice_spike_key.py` prints only temporary PowerShell assignments for a random 256-bit document key and writes no file; tests assert key format and no file writes. Ollama `/api/show` and `/api/tags` metadata captures parameter size, quantization and model file size when available; local/cloud data scope is included in the run report. No real key was generated or actual Ollama machine inspected by this executor. |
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


## Local Ollama spike preparation — 7 December 2026

### Code and test changes (candidate; CI pending)

- `app/agent_runtime.py`: Ollama invoice requests use the exact extraction JSON schema via structured output, with defaults `OLA_OLLAMA_NUM_CTX=4096`, `OLA_OLLAMA_NUM_PREDICT=1024` and `OLA_LLM_TIMEOUT=180`. Values are bounded and invalid values are rejected before the request. Non-invoice Ollama behavior retains its previous token budget and timeout limits.
- Ollama response provenance is `response_id_kind=derived_response_fingerprint`; the derived ID hashes provider, selected model, Ollama `created_at` and output content. Missing content or `created_at` blocks the run. OpenAI remains `provider_response_id` and missing OpenAI IDs fail closed.
- `app/business_runtime.py`: invalid JSON or wrong exact schema may receive at most two retries (three attempts total). Each attempt contributes response ID, response-ID kind, prompt/output digests, timestamp and provider timing/token counts to the business result. Source quote, field and arithmetic checks still run after JSON parses; IGOR remains required.
- `scripts/invoice_spike.py`: `--case-id`, `--model` and `--max-model-calls`; the call cap is checked before each inference request. By default the cap equals the number of selected invoices; 3 allows the initial request plus two retries for one invoice, 72 allows up to three requests per each of 24 invoices. A blocked invoice is excluded from accuracy counters. Report includes attempted/completed/not processed counts, per-invoice run time, average/max, provider, mode, model metadata, retry and request counts, and whether prompt source text left the machine. Timing covers runtime + IGOR + report construction, not PDF upload or metadata lookup.
- `scripts/invoice_spike_key.py`: creates a temporary AES-256 key in memory and prints two session-scoped PowerShell assignments; it writes no key file. The helper is exclusively for the user's synthetic local test.
- Tests: Ollama derived response ID and missing timestamp; exact JSON schema and token/context defaults; invalid budgets; retry success and exhaustion; IGOR response-kind checks; model-call hard cap; key helper output and no-file property; model metadata/data-location labelling.
- Latest implementation HEAD before this defect-register update: `15b9f5bc0221049d77558a8cd3af12fa98fb84a9`. Its 15 PR workflows were queued at last inspection; the Python Package CI run had not started. No PASS claim is made for the new Ollama/retry/cap changes.

### User-operated local run

The Windows laptop and Ollama daemon are not accessible to this executor. No real model request, local key generation, installation, model pull, Windows command or file operation was performed. After this candidate passes CI, the user will check `ollama list`, run `Invoke-Expression (python scripts/invoice_spike_key.py | Out-String)`, set the Ollama environment variables in the same PowerShell session, run one `invoice-003` with `--max-model-calls 3`, inspect the result, and then run 24 invoices with `--max-model-calls 72`. Local `qwen3.5:4b` results are not evidence of target-model or real-customer accuracy. Use separate report folders for `qwen3.5:4b` and `gemma4:12b`; do not use `gemma4:cloud` with anything except synthetic PDFs.

No local/real run result has been supplied yet. Mock and real results must remain separate.
