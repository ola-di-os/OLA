# Invoice verification - pilot runbook

## 1. Prepare an isolated checkout

Use a clean checkout of the B5 branch. Do not point the spike at a production database. The CLI creates a separate local SQLite database when the application database has not already been imported by the process.

Install the repository dependencies:

    python -m pip install -r requirements.txt

## 2. Run the deterministic mock spike

From the repository root:

    python scripts/invoice_spike.py --mode mock

For a single-fixture mock smoke run:

    python scripts/invoice_spike.py --mode mock --case-id invoice-003 --output-dir reports/invoice-spike/mock-smoke

The single-case selector uploads and processes only the named fixture. It still materializes the deterministic 24-file fixture corpus locally, but does not invoke or charge a model provider in mock mode.

The full command materializes 24 fictional, text-layer PDF files under tests/fixtures/invoices/pdf/ and an individual expected-result JSON file under tests/fixtures/invoices/expected/ for every PDF. It then creates a temporary requester API identity in the isolated SQLite test database and sends each PDF through the existing authenticated HTTP POST /documents endpoint. The endpoint returns the canonical checkout_task bound to the uploaded PDF; the runner uses that exact task for business_runtime, IGOR source/arithmetic validation and customer decision-report payload construction. No checkout or payment endpoint is called.

Mock mode creates an ephemeral AES-256 document key in process memory, uses a local temporary document store and does not call an LLM provider. It does not run Stripe, Human Gate, signed report approval, release or delivery.

The command writes:
- reports/invoice-spike/invoice-spike-mock.json - aggregate metrics and per-case outcomes, without invoice field values or PDF text;
- docs/invoice-pilot/examples/synthetic-customer-report.json - one synthetic report payload with explicit business_result, when the IGOR check for that example passes.

The example is not an approved or released customer report. The mock provider is labelled fixture / test_mock. CI has already executed the same mock path in the test suite; the command above materializes the PDF/expected files and human-readable JSON report in the working checkout.

## 3. Configure a real Model A invocation

Run this only in an isolated pilot environment after selecting a provider/model and accepting its costs. Never commit secrets, paste them into source files, or place them in the Evidence Ledger.

Required document-key settings:
- OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON: keyring JSON loaded from the approved secret manager; each key must be canonical base64url for a 256-bit AES key;
- OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID: ID of the active key present in that keyring.

Required OpenAI settings:
- OLA_LLM_MODE=required;
- OLA_LLM_PROVIDER=openai;
- OLA_LLM_MODEL set to the exact model approved for the pilot;
- OPENAI_API_KEY injected at runtime by the secret manager.

PowerShell example (replace placeholders through the secret manager; do not put actual values in this file):

    $env:OLA_LLM_MODE = "required"
    $env:OLA_LLM_PROVIDER = "openai"
    $env:OLA_LLM_MODEL = "<approved-model-id>"
    $env:OPENAI_API_KEY = "<injected-secret>"
    $env:OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON = "<injected-keyring-json>"
    $env:OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID = "<active-key-id>"

First run exactly one selected synthetic invoice:

    python scripts/invoice_spike.py --mode real --case-id invoice-003 --output-dir reports/invoice-spike/real-smoke

Only after reviewing that result, run all 24:

    python scripts/invoice_spike.py --mode real --output-dir reports/invoice-spike/real-24

For a local Ollama provider, use OLA_LLM_PROVIDER=ollama, OLA_LLM_MODE=required, OLA_LLM_MODEL (or OLLAMA_MODEL) and a permitted OLLAMA_BASE_URL. The document-key variables remain required. Do not set OPENAI_API_KEY for Ollama. A local model is a real model invocation for this path, but may have hardware/runtime costs.

Real mode does not silently fall back to fixtures. It refuses to start if the required provider/document-key configuration is missing. The single-case command makes one Model A extraction call for one invoice; the full command processes all 24 and may make one provider request per invoice. The script uses a temporary document directory for the spike; it does not provision or persist a staging key or change staging configuration.

The script has no internal spend-limit control. Before either real command, independently confirm that the selected provider account/project has an appropriate hard spending cap or approved budget. The environment check in this task could not inspect any provider billing limit, so no real request was made.

## 4. Review the real-model report

Inspect reports/invoice-spike/invoice-spike-real.json. Review:
- fully correct source extraction count and error count;
- field mismatches, false alarms and missed intentional defects;
- whether the multi-rate, duplicate-number, future-date, currency, discount and correction cases were handled as expected;
- whether IGOR verified each business result;
- whether the generated report carries the same business-result digest.

A successful mock run is not a release gate for a real model. Do not use the example report as evidence of real-model quality.

## 5. Separate paid-flow pilot gates

This spike intentionally stops before Stripe checkout and the paid-order worker. A later end-to-end pilot must use Stripe test mode only and demonstrate the real paid order, existing Human Gate approval, worker, IGOR, report review and customer delivery. Human Gate and signed report release remain enabled; this runbook does not permit bypassing them.

No migration, deploy, key provisioning or production configuration change is included here.
