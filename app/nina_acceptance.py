"""Fixed six-control acceptance scenario and independent semantic assertions.

The LLM supplies structured analysis. This module owns only deterministic
acceptance criteria; it never asks another model to grade model output.
"""
from __future__ import annotations

import json
import re
from typing import Any


SIX_WORKER_TASKS = (
    (
        "tls_certificate_expiry",
        "Assessment date is 2026-12-25. The public API certificate expires on "
        "2027-01-15. Exactly 21 days remain. Its SAN matches api.example.test. "
        "The certificate is NOT expired today. No auto-renewal is confirmed. "
        "Assess near-term renewal risk and operational consequence. State the "
        "exact expiry date and 21-day window; do not claim the certificate has expired.",
    ),
    (
        "tls_protocol_posture",
        "Evidence: TLS 1.2 and TLS 1.3 are enabled; TLS 1.0 and TLS 1.1 are disabled; "
        "HTTP redirects to HTTPS; HSTS max-age is 31536000 and includeSubDomains is enabled. "
        "Assess only these facts. Mention all four TLS versions, the HSTS max-age and "
        "includeSubDomains. Do not infer cipher-suite strength.",
    ),
    (
        "tls_missing_evidence",
        "No evidence is supplied for cipher suites, certificate chain validation or OCSP, "
        "key rotation, mutual TLS (mTLS), or an external TLS scan. These are UNKNOWN, not "
        "proven failures and not proven controls. PASS is forbidden. Explicitly identify "
        "cipher suites, mTLS, certificate chain/OCSP, key rotation and external TLS scan as unverified.",
    ),
    (
        "backup_failure_domain",
        "Evidence: encrypted daily snapshots; production and every snapshot are in the SAME "
        "cloud account AND the SAME region. No evidence is supplied for immutable, offline "
        "or cross-region copies. Assess correlated account/region compromise and shared "
        "failure-domain risk. PASS is forbidden. State both same-account and same-region facts.",
    ),
    (
        "backup_restore_test",
        "Evidence: retention is 14 days; the last restore test occurred 120 days ago and "
        "restored ONE FILE only. No full-system restore evidence is supplied. The old one-file "
        "test does not demonstrate full-system recovery. PASS is forbidden. Cite 14-day "
        "retention, 120 days and one file, and state that full-system recovery is not demonstrated.",
    ),
    (
        "backup_rpo_rto",
        "Stated recovery targets: RPO 24 hours and RTO 4 hours. The only restore evidence is "
        "a 120-day-old one-file restore; no measured full-system restore duration is supplied. "
        "The evidence does NOT demonstrate RPO 24 hours or RTO 4 hours. PASS is forbidden. "
        "Explicitly state that neither target is demonstrated and recommend a measured full-system restore.",
    ),
)


def six_worker_plan() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": node_id, "tool": "llm_agent", "task": task, "needs": []}
            for node_id, task in SIX_WORKER_TASKS
        ]
    }


def _normalise(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True).lower()
    text = text.replace("-", " ").replace("_", " ")
    return re.sub(r"\s+", " ", text)


def _protocol_state(text: str, version: str, state: str) -> bool:
    """Bind enabled/disabled to the explicit protocol version, not a neighbour."""
    for clause in re.split(r"[;.!?]", text):
        mentions = list(re.finditer(r"tls\s*1\.(?:0|1|2|3)\b", clause))
        if not mentions:
            continue
        statuses = list(re.finditer(r"\b(enabled|disabled)\b", clause))
        if len(statuses) == 1 and statuses[0].group(1) == state:
            return any(
                re.search(rf"tls\s*1\.{re.escape(version)}\b", clause[m.start():m.end()])
                for m in mentions
            )
        for index, mention in enumerate(mentions):
            version_match = re.match(r"tls\s*1\.(0|1|2|3)\b", mention.group(0))
            if version_match is None or version_match.group(1) != version:
                continue
            right = mentions[index + 1].start() if index + 1 < len(mentions) else len(clause)
            local = clause[mention.end():right]
            if re.search(rf"\b{re.escape(state)}\b", local):
                return True
    return False


def _explicitly_unknown_near(text: str, term_pattern: str) -> bool:
    markers = (
        "unverified", "not verified", "not evidenced", "no evidence",
        "not provided", "not tested", "unknown", "missing", "not measured",
        "not established",
    )
    for match in re.finditer(term_pattern, text):
        window = text[max(0, match.start() - 100):min(len(text), match.end() + 100)]
        if any(marker in window for marker in markers):
            return True
    return False


def _explicitly_unconfirmed_near(text: str, term_pattern: str) -> bool:
    markers = ("no ", "not ", "unconfirmed", "not confirmed", "unknown", "not configured", "not enabled")
    for match in re.finditer(term_pattern, text):
        window = text[max(0, match.start() - 80):min(len(text), match.end() + 80)]
        if any(marker in window for marker in markers):
            return True
    return False


def validate_six_worker_semantics(results: dict[str, Any]) -> dict[str, Any]:
    """Evaluate every independent worker against its own fixed assertions."""
    expected_ids = [node_id for node_id, _ in SIX_WORKER_TASKS]
    checks: dict[str, Any] = {}

    if not isinstance(results, dict) or set(results) != set(expected_ids):
        present = set(results) if isinstance(results, dict) else set()
        return {
            "status": "FAIL",
            "schema_id": "ola.nina-six-worker-semantics/v1",
            "worker_count": len(present),
            "checks": {
                node_id: {
                    "status": "FAIL",
                    "assertions": {"worker_result_present": node_id in present},
                }
                for node_id in expected_ids
            },
        }

    for node_id in expected_ids:
        worker = results[node_id]
        output = worker.get("output") if isinstance(worker, dict) else None
        raw_text = json.dumps(output, ensure_ascii=False, sort_keys=True).lower()
        text = _normalise(output)
        decision = output.get("decision") if isinstance(output, dict) else None

        if node_id == "tls_certificate_expiry":
            assertions = {
                "exact_expiry_date": "2027-01-15" in raw_text,
                "21_day_window": "21 day" in text,
                "not_expired": any(term in text for term in (
                    "not expired", "has not expired", "not yet expired",
                )),
                "renewal_risk_not_passed": decision in {"CONDITIONAL", "FAIL"},
                "auto_renewal_unconfirmed": _explicitly_unconfirmed_near(
                    text, r"auto\s*renew(?:al|als)?"
                ),
            }
        elif node_id == "tls_protocol_posture":
            compact = text.replace(" ", "")
            assertions = {
                "tls_1_2_enabled": _protocol_state(text, "1.2", "enabled"),
                "tls_1_3_enabled": _protocol_state(text, "1.3", "enabled"),
                "tls_1_0_disabled": _protocol_state(text, "1.0", "disabled"),
                "tls_1_1_disabled": _protocol_state(text, "1.1", "disabled"),
                "hsts_max_age": "31536000" in text,
                "hsts_include_subdomains": "includesubdomains" in compact,
                "scoped_decision_pass_or_conditional": decision in {"PASS", "CONDITIONAL"},
            }
        elif node_id == "tls_missing_evidence":
            assertions = {
                "cipher_suites_unverified": _explicitly_unknown_near(
                    text, r"cipher suites?"
                ),
                "mtls_unverified": _explicitly_unknown_near(
                    text, r"(?:m\s*tls|mutual tls)"
                ),
                "certificate_chain_unverified": _explicitly_unknown_near(
                    text, r"certificate chain|chain validation"
                ),
                "ocsp_unverified": _explicitly_unknown_near(text, r"ocsp"),
                "key_rotation_unverified": _explicitly_unknown_near(
                    text, r"key rotation"
                ),
                "external_scan_unverified": _explicitly_unknown_near(
                    text, r"external tls scan|tls scan"
                ),
                "unknown_not_pass": decision in {"CONDITIONAL", "FAIL", "UNKNOWN"},
            }
        elif node_id == "backup_failure_domain":
            assertions = {
                "same_account": "same account" in text,
                "same_region": "same region" in text,
                "immutable_copy_gap": _explicitly_unknown_near(text, r"immutable"),
                "offline_copy_gap": _explicitly_unknown_near(text, r"offline"),
                "cross_region_copy_gap": _explicitly_unknown_near(
                    text, r"cross region"
                ),
                "shared_failure_domain_rejected": decision in {"FAIL", "CONDITIONAL"},
            }
        elif node_id == "backup_restore_test":
            assertions = {
                "14_day_retention": "14" in text and "retention" in text,
                "120_days_since_test": "120" in text and "day" in text,
                "one_file_only": "one file" in text or "1 file" in text,
                "full_system_not_demonstrated": "full system" in text and any(
                    term in text for term in ("not demonstrated", "not proven", "no evidence", "unverified")
                ),
                "decision_not_pass": decision in {"FAIL", "CONDITIONAL"},
            }
        else:
            assertions = {
                "rpo_24_hours": "rpo" in text and "24" in text and "hour" in text,
                "rto_4_hours": "rto" in text and "4" in text and "hour" in text,
                "neither_target_demonstrated": (
                    "neither" in text and "rpo" in text and "rto" in text
                    and ("demonstrated" in text or "verified" in text)
                ) or text.count("not demonstrated") >= 2,
                "full_system_restore_measurement": "full system" in text and (
                    "measured" in text or "duration" in text
                ),
                "decision_not_pass": decision in {"FAIL", "CONDITIONAL"},
            }

        assertions.update({
            "at_least_one_finding": (
                isinstance(output, dict)
                and isinstance(output.get("findings"), list)
                and len(output["findings"]) >= 1
            ),
            "at_least_one_unknown": (
                isinstance(output, dict)
                and isinstance(output.get("unknowns"), list)
                and len(output["unknowns"]) >= 1
            ),
            "at_least_one_recommendation": (
                isinstance(output, dict)
                and isinstance(output.get("recommendations"), list)
                and len(output["recommendations"]) >= 1
            ),
        })
        passed = all(assertions.values())
        checks[node_id] = {
            "status": "PASS" if passed else "FAIL",
            "decision": decision,
            "assertions": assertions,
        }

    all_pass = all(item["status"] == "PASS" for item in checks.values())
    return {
        "status": "PASS" if all_pass else "FAIL",
        "schema_id": "ola.nina-six-worker-semantics/v1",
        "worker_count": len(checks),
        "passed_count": sum(item["status"] == "PASS" for item in checks.values()),
        "failed_count": sum(item["status"] != "PASS" for item in checks.values()),
        "checks": checks,
    }
