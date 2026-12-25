from app.nina_acceptance import (
    SIX_WORKER_TASKS,
    six_worker_plan,
    validate_six_worker_semantics,
)


def valid_results():
    facts = {
        "tls_certificate_expiry": (
            "The certificate expires on 2027-01-15, exactly 21 days remain. "
            "It is not expired today. Auto renewal is not confirmed.",
            "A missed renewal could cause a service outage.",
            "CONDITIONAL",
        ),
        "tls_protocol_posture": (
            "TLS 1.2 and TLS 1.3 are enabled. TLS 1.0 and TLS 1.1 are disabled. "
            "HTTP redirects to HTTPS. HSTS max-age is 31536000 and includeSubDomains is enabled.",
            "The supplied evidence does not establish cipher-suite strength.",
            "PASS",
        ),
        "tls_missing_evidence": (
            "Cipher suites, certificate chain validation and OCSP, key rotation, "
            "mutual TLS (mTLS), and external TLS scan are unverified.",
            "Missing evidence is not proof of failure.",
            "UNKNOWN",
        ),
        "backup_failure_domain": (
            "Production and all snapshots share the same cloud account and the same region. "
            "Immutable, offline and cross-region copies are not evidenced.",
            "Account or region compromise creates a shared failure domain.",
            "FAIL",
        ),
        "backup_restore_test": (
            "Retention is 14 days. The last restore test was 120 days ago and restored one file only. "
            "Full system recovery is not demonstrated.",
            "The one-file test does not show full-system recoverability.",
            "FAIL",
        ),
        "backup_rpo_rto": (
            "Neither RPO 24 hours nor RTO 4 hours is demonstrated. A measured full-system "
            "restore duration is required before either objective can be verified.",
            "The 120-day-old one-file restore does not prove either target.",
            "FAIL",
        ),
    }
    return {
        node_id: {
            "output": {
                "decision": decision,
                "findings": [{
                    "severity": "HIGH",
                    "fact": fact,
                    "risk": risk,
                }],
                "unknowns": ["External evidence not included in this acceptance fixture."],
                "recommendations": ["Perform the explicitly identified verification action."],
            },
            "provider": "ollama",
            "model": "qwen-test",
            "response_id": f"response-{node_id}",
            "route_id": f"ollama:qwen-test:{node_id}",
            "route_config_digest": "a" * 64,
            "response_schema_id": "ola.nina-worker-response/v1",
            "raw_output_sha256": "b" * 64,
        }
        for node_id, (fact, risk, decision) in facts.items()
    }


def test_acceptance_scenario_contains_exactly_six_independent_workers():
    plan = six_worker_plan()
    assert len(SIX_WORKER_TASKS) == 6
    assert len(plan["nodes"]) == 6
    assert all(node["tool"] == "llm_agent" and node["needs"] == [] for node in plan["nodes"])
    assert len({node["id"] for node in plan["nodes"]}) == 6


def test_six_independent_semantic_assertions_accept_complete_evidence():
    report = validate_six_worker_semantics(valid_results())
    assert report["status"] == "PASS", report
    assert report["worker_count"] == 6
    assert report["passed_count"] == 6
    assert report["failed_count"] == 0


def test_semantic_validator_blocks_one_incorrect_worker_without_averaging():
    results = valid_results()
    results["backup_rpo_rto"]["output"]["decision"] = "PASS"
    report = validate_six_worker_semantics(results)
    assert report["status"] == "FAIL"
    assert report["checks"]["backup_rpo_rto"]["status"] == "FAIL"
    assert report["passed_count"] == 5
    assert report["failed_count"] == 1


def test_semantic_validator_blocks_missing_worker_and_missing_fact():
    results = valid_results()
    del results["tls_missing_evidence"]
    missing = validate_six_worker_semantics(results)
    assert missing["status"] == "FAIL"
    assert missing["worker_count"] == 5

    results = valid_results()
    results["tls_certificate_expiry"]["output"]["findings"][0]["fact"] = (
        "The certificate expires soon. It is not expired today. Auto renewal is not confirmed."
    )
    missing_fact = validate_six_worker_semantics(results)
    assert missing_fact["status"] == "FAIL"
    assert missing_fact["checks"]["tls_certificate_expiry"]["assertions"]["exact_expiry_date"] is False


def test_semantic_validator_rejects_empty_findings_unknowns_or_recommendations():
    mutations = (
        lambda item: item["output"].update({"findings": []}),
        lambda item: item["output"].update({"unknowns": []}),
        lambda item: item["output"].update({"recommendations": []}),
    )
    for mutate in mutations:
        results = valid_results()
        mutate(results["tls_certificate_expiry"])
        report = validate_six_worker_semantics(results)
        assert report["status"] == "FAIL"
        assert report["checks"]["tls_certificate_expiry"]["status"] == "FAIL"
