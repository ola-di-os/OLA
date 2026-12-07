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

## 3. Real Model A — local Ollama on Windows PowerShell (synthetic PDFs only)

The current first-choice local model is `qwen3.5:4b`. This is a user-selected model for the first synthetic test, not a confirmed extraction-quality result. In PowerShell, check that the model is installed before starting:

    ollama list

After dependencies are installed and the B5 branch is checked out, the one-command wrapper performs the local preflight, creates an ephemeral test key only in the current process, runs the single synthetic invoice, and prints a redacted numeric summary:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\run_invoice_spike.ps1

To compare the local 12B model without overwriting the 4B result, use a separate run and output directory:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\run_invoice_spike.ps1 -Model gemma4:12b -OutputDir reports/invoice-spike/gemma4-12b/smoke

The wrapper does not download or replace models, refuses cloud tags, and restores/removes all temporary OLA/Ollama key and runtime environment variables when it exits. Its output summary contains counts/statuses only, not PDF text or source quotes.

Do not automatically download or replace models during the spike. Confirm the local Ollama daemon is running and verify that the intended model tag appears in the list.

On the Quadro RTX 3000 with 6 GB VRAM, begin with the 4B model. The user-provided alternative `gemma4:12b` is larger than available VRAM and may offload work to RAM/CPU, so expect slower execution. Do not use `gemma4:cloud` with anything except these synthetic PDFs; a cloud model sends the prompt outside the laptop.

### Create an ephemeral document-encryption key

From the repository root, in the same PowerShell window that will run the spike:

    Invoke-Expression (python scripts/invoice_spike_key.py | Out-String)

The helper generates a new 256-bit key in memory and prints only two PowerShell assignments for `OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON` and `OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID`. The output is evaluated in the current PowerShell session; no key file is created. Do not copy the commands or key into Git, a log, Evidence Ledger or chat. Close the PowerShell window after the spike to discard the session variables. **This is an ephemeral test-only key for the synthetic invoice spike. It is not a production key, must not protect customer documents, and does not provision or rotate any deployed key.**

### Configure local Ollama

    $env:OLA_LLM_MODE = "required"
    $env:OLA_LLM_PROVIDER = "ollama"
    $env:OLA_LLM_MODEL = "qwen3.5:4b"
    $env:OLA_LLM_TIMEOUT = "180"
    $env:OLA_OLLAMA_NUM_CTX = "4096"
    $env:OLA_OLLAMA_NUM_PREDICT = "1024"

With no `OLLAMA_BASE_URL` override, the adapter uses `http://127.0.0.1:11434`. Keep it local for the local-data path. Do not set `OPENAI_API_KEY` for Ollama. The local invoice defaults are a 180-second request timeout, 4096 context tokens and up to 1024 generated tokens. `OLA_OLLAMA_NUM_CTX` accepts 2048–32768; `OLA_OLLAMA_NUM_PREDICT` accepts 128–2048 for invoice verification. These defaults are a conservative starting configuration for the 4B/6 GB laptop, not a promise of speed or extraction quality.

### First run exactly one invoice

Allow up to two JSON retries (maximum three inference requests):

    python scripts/invoice_spike.py --mode real --case-id invoice-003 --model qwen3.5:4b --max-model-calls 3 --output-dir reports/invoice-spike/qwen3.5-4b/smoke

Review `reports/invoice-spike/qwen3.5-4b/smoke/invoice-spike-real.json`. Check the extracted fields against the original synthetic PDF and expected fixture, the source quotes, IGOR result, JSON retry count, duration and model metadata. A syntactically valid JSON response does not itself mean that the values are correct.

### Then run the 24-case set

Allow up to three requests per invoice (one initial request plus at most two JSON retries):

    python scripts/invoice_spike.py --mode real --model qwen3.5:4b --max-model-calls 72 --output-dir reports/invoice-spike/qwen3.5-4b/real-24

To compare the larger local model, use a separate output directory so the reports cannot overwrite one another:

    python scripts/invoice_spike.py --mode real --model gemma4:12b --max-model-calls 72 --output-dir reports/invoice-spike/gemma4-12b/real-24

The `--model` parameter overrides `OLA_LLM_MODEL` for that run only. The report records provider, model name, available parameter/file size and quantization metadata, per-invoice elapsed seconds, average and maximum duration, inference-call count and JSON retries. Per-invoice timing covers `business_runtime` + IGOR + decision-report construction; it excludes PDF upload and model metadata lookups. Model metadata is queried from Ollama's `/api/show` and `/api/tags`; those metadata lookups do not count as inference calls. If metadata is unavailable, the report marks it unavailable rather than guessing.

### Hard cap and retry behavior

`--max-model-calls` is a hard limit on actual inference requests. If omitted, it defaults to the number of selected invoices (1 for `--case-id`, 24 for the full set). A request that would exceed the limit is not sent; the run stops and writes a report with `BLOCKED_MODEL_CALL_LIMIT`. Use 3 for the one-invoice smoke test and 72 for the full 24-case set when permitting two retries per invoice.

Only invalid JSON or a JSON object with the wrong exact schema is eligible for retry, at most twice. Source quote mismatches, missing source values, arithmetic discrepancies, unsupported VAT structure and IGOR failures are not retried or rewritten. They remain visible as `UNRESOLVED`, `DISCREPANCY` or `BLOCK`. If Ollama returns a response without a timestamp needed for a derived response fingerprint, the invocation fails closed.

### OpenAI alternative

For OpenAI, use a separately approved model and runtime-injected `OPENAI_API_KEY`, together with `OLA_LLM_MODE=required`, `OLA_LLM_PROVIDER=openai` and `OLA_LLM_MODEL`. The document-key variables from the helper are still required. OpenAI receives the invoice text outside the laptop; provider terms, retention, processing region and a hard spending cap must be approved before using any customer document.

Real mode never falls back to fixtures. Mock mode remains separate and never calls a model provider. A local Ollama run is real-model evidence for the selected local model, but it does not establish accuracy on real customer invoices or demonstrate the quality of a future production model. The synthetic spike still stops before checkout, Stripe, Human Gate, signed report approval, release and delivery.

The script has no provider-side billing or account spending control. For OpenAI, independently confirm a provider hard cap before making requests. For local Ollama, inference requests run on the configured Ollama endpoint and consume local hardware resources.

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
