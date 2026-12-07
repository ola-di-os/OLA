# Known limitations and pilot decisions

1. **No OCR:** only source PDFs with a usable text layer are supported. Scanned/image-only documents are rejected; no OCR fallback exists.
2. **One test jurisdiction profile:** the test harness uses an internal PL-Test label only. It does not implement Polish VAT legislation or any statutory rate table.
3. **One invoice-level VAT rate:** schema ola.invoice-extraction.v1 carries one VAT rate. Multiple rates are detected only when explicitly declared in source text and are returned as UNRESOLVED; no per-line tax-rate calculation exists.
4. **Test arithmetic policy only:** decimal arithmetic and a two-decimal ROUND_HALF_UP rule are implemented. The 0%, 6%, 12% and 21% corpus examples are synthetic tests, not jurisdictional rate validation.
5. **No legal or tax opinion:** tax eligibility, place-of-supply rules, exemptions, reverse charge, invoice mandatory clauses, VAT registration and statutory retention are outside the service.
6. **No authenticity assurance:** no supplier registry, certificate, signature, payment account or external source is checked.
7. **Bounded duplicate search:** duplicate invoice-number detection is limited to 100 stored source documents for the same owner and tenant. A scan that cannot complete becomes UNRESOLVED; it does not claim global uniqueness.
8. **Currency:** a currency code is checked for its basic three-letter shape and compared with line-item citations when a code is explicit. No exchange-rate or multi-currency conversion logic exists.
9. **Text extraction constraints:** PDF size, page count and text length are bounded by the current document store; encrypted source PDFs are rejected.
10. **Human Gate:** the pilot requires manual human review outside the model/runtime: an authorized operator must inspect the original PDF and the proposed result, then complete the existing execution approval and a distinct report-review step. No model or mock may approve an invoice, sign an approval, or release a report autonomously. The synthetic spike does not exercise those approvals, signed release or delivery.
11. **Database coverage:** the synthetic spike runs against isolated SQLite. PostgreSQL-specific tests may be skipped when OLA_TEST_POSTGRES_URL is not configured; a complete paid-order PostgreSQL end-to-end path is not demonstrated.
12. **Provider quality:** fixture/mock outputs are controlled inputs. Only the --mode real run with a configured provider can measure actual extraction quality.
13. **No payment action:** invoice verification never authorizes or triggers payment.
14. **Complex-table semantics not yet established:** IGOR checks that each cited quote exists in the source PDF and contains the extracted value, but a real-model test is still needed to prove that similar amounts in dense multi-column tables are mapped to the correct row and column. The mock fixture supplies the intended extraction and cannot prove that semantic mapping.
