# B5 invoice pilot - defect register

CI evidence below applies only to the exact source SHA shown. The latest previously CI-validated code/test SHA is 382fbb6d42746b9d8d8f8e4695bc59292ebb5437. Candidate fixes are on 2e3880d835ca1bde56c230a944fe77d07b622a7f; the corresponding PR CI was queued when this register was updated.

| ID | Priority | Status | Evidence / closure rule |
|---|---|---|---|
| B5-P0-01 strict paid service dispatch | P0 | CLOSED (regression CI) | Exact invoice.verify contract and exclusive paid dispatch remained covered; latest SHA Python package CI push run 47765870305 and PR run 47765876261 succeeded; the exclusive invoice.verify paid dispatch remains covered. |
| B5-P0-02 original PDF integrity | P0 | CLOSED (regression CI) | Original encrypted PDF, SHA-256, owner/tenant binding, storage version and tamper fail-closed tests passed in the full application suite on SHA 382fbb6; the 24-case spike now exercises the authenticated POST /documents route. |
| B5-P0-03 real Model A contract | P0 | CODE CONTRACT CLOSED; REAL INVOCATION OPEN | Deterministic fallback is rejected by production path; provider/model/response/prompt digest required. Mock spike is explicitly fixture/test_mock. No real provider invocation has been run. |
| B5-P0-04 IGOR source verification | P0 | CLOSED (mock fixture path) | The 24-case mock spike test passed on SHA 382fbb6; all 24 fixtures were uploaded through authenticated POST /documents and independently verified by IGOR against encrypted source PDFs, source citations, arithmetic and paid-order context. This is not a real-model quality claim. |
| B5-P0-05 customer decision report result | P0 | CLOSED (code/test) | The report implementation tests were first green on SHA 5ec0a5bf and were rerun in the full application suite on SHA 382fbb6; Python package CI push/PR and OLA Decision Evidence Gate succeeded. Tests assert the exact object checked by IGOR is the report object, the canonical business-result digest matches, a changed result is rejected, legacy reports retain their old body, and report_review digest detects tampering. Adding fields changes report_sha256 because it hashes the entire report body; signing/Human Gate/nonce algorithms were not changed. |
| B5-P0-06 real-model extraction quality | P0 | OPEN | Only close after all 24 cases pass a real provider run and extraction metrics are reviewed. Mock results do not close this item. |
| B5-P1-01 versioned business-result contract | P1 | CLOSED (regression CI) | ola.invoice-business-result.v1, service version and canonical digest validated by the full application suite on SHA 382fbb6. |
| B5-P1-02 source and context negative cases | P1 | CLOSED (regression CI) | On SHA 974c81c, Python package push/PR succeeded; tests cover source number formats, owner-scoped duplicate scan, future date, mixed currency, multi-rate limitation and missing required fields. Spike integration suite, authenticated upload counter and exact field-breakdown assertions passed on SHA 382fbb6. |
| B5-P1-03 PostgreSQL paid-order end-to-end | P1 | OPEN | OLA paid-order PostgreSQL contract workflow run 47765876212 succeeded, but a real Stripe-test-mode invoice through paid worker, Human Gate, report review and customer delivery has not been demonstrated. Some PostgreSQL integration tests were skipped without OLA_TEST_POSTGRES_URL. |
| B5-P1-04 missing currency classification | P1 | IMPLEMENTED; CI PENDING | IGOR previously classified a missing currency as a discrepancy while business_runtime classified it as UNRESOLVED. IGOR now independently classifies absent/blank currency as UNRESOLVED and malformed non-empty currency as DISCREPANCY. Regression test added in tests/test_igor_invoice_verify.py; CI confirmation pending for candidate SHA 2e3880d. |
| B5-P1-05 reviewer cannot preview report before approval | P1 | OPEN / OUT OF B5 SCOPE | The existing `POST /checkout-orders/{order_id}/review-report` accepts a digest and evidence tip but there is no separate customer-facing pre-approval report-preview endpoint. This branch does not change report-review/release behavior. Pilot requires a controlled out-of-band operator procedure to inspect the exact result and verify its digest before approval; a supported reviewer preview requires a separately authorized scope change. |
| B5-P2-01 decision.candidate in report evidence_ids | P2 | IMPLEMENTED; CI PENDING | A canonical UUID is reserved before decision_report sealing, added to evidence_ids, and passed to the existing V4 writer. The candidate payload then stores report_sha256. The UUID is not part of V4 record-hash material, so there is no digest cycle; no evidence columns, V4 payload envelope, hash algorithm, append-only policy, or Human Gate behavior changed. Unit and NINA/IGOR integration tests cover the reserved ID, chain validity and report-digest linkage. CI confirmation pending for candidate SHA 2e3880d. |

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
- Latest code/test candidate SHA: `2e3880d835ca1bde56c230a944fe77d07b622a7f`. PR workflows were queued; no success claim is made until they complete on the candidate SHA.
