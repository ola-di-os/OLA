# Opal orchestration boundary for OLA

Status: integration contract and workflow design. No external Opal workspace,
agent, connector, credential, or Flow is claimed as configured by this document.

## Responsibility split

Opal is an external coordination and review plane. OLA remains the local
execution, policy, evidence, and release-control plane.

- Opal Agents can decompose work, run independent reviews, challenge findings,
  and assemble an acceptance recommendation.
- Opal Flows coordinate those review steps. They are not the six-worker
  parallel execution engine.
- NINA plans a validated local DAG and starts one fresh OS process per LLM
  worker. Six workers remain six distinct processes even when provider
  inference concurrency is limited to two.
- The OLA provider adapters select OpenAI or local Ollama according to an
  explicit local route. Provider failures do not silently switch model,
  provider, schema, or temperature.
- The worker schema validator enforces structure. Scenario-specific semantic
  assertions remain independent and deterministic.
- IGOR runs in a fresh process and independently recomputes the evidence chain,
  process identities, provider provenance, prompt digests, process/inference
  intervals, terminal state, and tamper rejection.
- The OLA Human Gate records a second-identity review. Opal recommendations
  never constitute approval or deployment authorization.

## Proposed Opal Agent team

Create the following agents in the external Opal workspace:

1. **System Architect** — read-only architecture map, dependency graph,
   runtime/source identity comparison, and smallest safe change proposal.
2. **Code Auditor** — read-only review of changed files, call sites, dead code,
   error paths, schema compatibility, and regression blast radius.
3. **Security Auditor** — process isolation, prompt injection, secret handling,
   provider allowlists, tenant boundaries, IPC limits, and fail-closed paths.
4. **QA Reviewer** — review test coverage and CI artifacts; reject mock-only
   claims for real provider execution or process identity.
5. **Release Reviewer** — compare all evidence against the exact candidate SHA
   and return PASS, FAIL, or UNKNOWN. It cannot change the gate or promote an
   image.

The agents must not share credentials or receive production write tools.

## Flow contract

The intended Flow is:

1. Accept an OLA candidate identifier and immutable source SHA.
2. Request a sanitized inventory and component map from the OLA HTTPS bridge.
3. Run Architect, Code Auditor, and Security Auditor as separate review steps.
4. Submit a bounded work package to the local OLA NINA endpoint. NINA alone
   decides the plan under its local allowlist and executes the required worker
   processes.
5. Retrieve a sanitized execution summary and evidence references. Do not send
   raw tenant records or raw model prompts to Opal.
6. Run QA Reviewer against the exact source SHA, CI run IDs, and exported
   evidence artifacts.
7. Run Release Reviewer against the hard acceptance contract. Any missing,
   stale, or contradictory proof yields BLOCK.
8. Return the result and evidence references to the OLA Human Gate. Human
   review remains separate; no Opal output is deployment authorization.

Opal Flows are orchestration steps. They must not be used to fake six local
worker PIDs or claim overlapping local model inference.

## HTTPS/MCP bridge contract

Opal should call a narrow remote HTTPS tool or remote MCP server. Do not expose
a workstation-local MCP endpoint directly.

Allow only operations equivalent to:

- `candidate.read_status(candidate_id, source_sha)`
- `candidate.submit_review(candidate_id, source_sha, review_type, findings)`
- `workflow.start_acceptance(candidate_id, source_sha, scenario_id)`
- `workflow.read_report(run_id)`
- `evidence.read_manifest(run_id)`

The bridge must enforce:

- OIDC/JWKS authentication, audience and issuer validation, short-lived
  credentials, and tenant-scoped authorization;
- explicit allowlists for action names and candidate source SHAs;
- request and response JSON Schema validation, bounded bodies, and bounded
  execution time;
- idempotency keys for start requests;
- rate limits, audit records, and redaction before any result is returned;
- no arbitrary shell, filesystem, Docker, SQL, Git write, secret read, or
  deployment tools;
- no direct Opal access to OpenAI keys, Ollama host credentials, API keys,
  signing keys, or tenant evidence payloads.

A failed bridge authentication, policy check, or evidence lookup is BLOCK,
never a best-effort ALLOW.

## Data handling

The Opal-facing payload may include source SHA, build/image digest, candidate
and run IDs, sanitized finding summaries, result statuses, evidence record
IDs, and SHA-256 digests.

It must not include plaintext secrets, API keys, raw customer data, unredacted
prompts, full tenant evidence chains, or unrestricted source archives. Provide
artifact access only through expiring, scoped links where the customer policy
permits it.

## Release gate

The external Flow may recommend PASS only when all OLA-side checks are already
present for the same candidate SHA:

- six distinct worker PIDs, each parented by the same workflow coordinator;
- full approved worker context and valid structured responses;
- six independent semantic assertions passing;
- distinct provider response IDs and prompt digests;
- measured overlap of the required worker processes and model inference;
- a fresh IGOR process independently verifying the full evidence chain;
- a tamper mutation rejected by IGOR;
- required regression tests and controlled candidate runtime checks passing;
- a separate, explicit human review.

Missing evidence is UNKNOWN/BLOCK. Opal cannot waive any item or write a
successful OLA verification event.

## Deployment note

This repository can version the bridge contract and review Flow design, but
external Opal resources require an authenticated Opal workspace and its own
deployment operation. Until that is connected and independently tested, this
document is a design/contract, not proof of an active Opal integration.
