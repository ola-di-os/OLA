# B5 invoice pilot - defect register

CI evidence below applies only to the exact source SHA shown. The latest validated code SHA is dfd3f04cd4f3ea868da1e1cbc307d36c158afe71.

| ID | Priority | Status | Evidence / closure rule |
|---|---|---|---|
| B5-P0-01 strict paid service dispatch | P0 | CLOSED (regression CI) | Exact invoice.verify contract and exclusive paid dispatch remained covered; current SHA Python package CI push run 47761783167 and PR run 47761792682 succeeded. |
| B5-P0-02 original PDF integrity | P0 | CLOSED (regression CI) | Original encrypted PDF, SHA-256, owner/tenant binding, storage version and tamper fail-closed tests passed in the full application suite on SHA dfd3f04. |
| B5-P0-03 real Model A contract | P0 | CODE CONTRACT CLOSED; REAL INVOCATION OPEN | Deterministic fallback is rejected by production path; provider/model/response/prompt digest required. Mock spike is explicitly fixture/test_mock. No real provider invocation has been run. |
| B5-P0-04 IGOR source verification | P0 | CLOSED (mock fixture path) | The 24-case mock spike test passed on SHA dfd3f04; all 24 fixtures were independently verified by IGOR against encrypted source PDFs, source citations, arithmetic and paid-order context. This is not a real-model quality claim. |
| B5-P0-05 customer decision report result | P0 | CLOSED (code/test) | On SHA 5ec0a5bf, Python package CI push/PR and OLA Decision Evidence Gate succeeded. Tests assert the exact object checked by IGOR is the report object, the canonical business-result digest matches, a changed result is rejected, legacy reports retain their old body, and report_review digest detects tampering. Adding fields changes report_sha256 because it hashes the entire report body; signing/Human Gate/nonce algorithms were not changed. |
| B5-P0-06 real-model extraction quality | P0 | OPEN | Only close after all 24 cases pass a real provider run and extraction metrics are reviewed. Mock results do not close this item. |
| B5-P1-01 versioned business-result contract | P1 | CLOSED (regression CI) | ola.invoice-business-result.v1, service version and canonical digest validated by the full application suite on SHA dfd3f04. |
| B5-P1-02 source and context negative cases | P1 | CLOSED (regression CI) | On SHA 974c81c, Python package push/PR succeeded; tests cover source number formats, owner-scoped duplicate scan, future date, mixed currency, multi-rate limitation and missing required fields. Spike integration suite passed on SHA dfd3f04. |
| B5-P1-03 PostgreSQL paid-order end-to-end | P1 | OPEN | OLA paid-order PostgreSQL contract workflow run 47761792963 succeeded, but a real Stripe-test-mode invoice through paid worker, Human Gate, report review and customer delivery has not been demonstrated. Some PostgreSQL integration tests were skipped without OLA_TEST_POSTGRES_URL. |
| B5-P2-01 decision.candidate in report evidence_ids | P2 | OPEN / intentionally deferred | The candidate is appended after the report is hashed and itself contains decision_report_sha256. Including its record ID in that report would create a digest cycle. Do not change the ledger format or append order in this scope. |

## Mock spike result (CI, SHA dfd3f04)

- 24/24 synthetic PDFs passed encrypted document intake, business_runtime, IGOR and report-payload checks.
- 13/13 intentional defect cases were classified DISCREPANCY or UNRESOLVED.
- False alarms: 0. Missed intentional errors: 0.
- Field mismatches: none.
- IGOR verified: 24. IGOR blocked/failed: 0.
- Model evidence: fixture mock only; this does not establish model accuracy.

## Immutable boundary

No new agents, replacement of NINA/IGOR, ledger redesign, Human Gate changes, signed-approval changes, nonce changes, report-release changes, Stripe changes, migrations, deployment or key provisioning are part of this branch.
