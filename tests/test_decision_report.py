import hashlib

import pytest

from app.decision_report import build_decision_report, evaluate_policy
from app.hashchain import canonical_json


def test_unknown_never_becomes_verified():
    result = evaluate_policy(
        nina_status="VERIFIED",
        igor_status="UNKNOWN",
        evidence_count=6,
        replay_status="VERIFIED",
        human_approved=True,
    )
    assert result.status == "BLOCK"


def test_policy_requires_replay():
    result = evaluate_policy(
        nina_status="VERIFIED",
        igor_status="VERIFIED",
        evidence_count=6,
        replay_status="UNKNOWN",
        human_approved=True,
    )
    assert result.status == "BLOCK"


def test_policy_candidate_is_verified_independently_of_human_gate():
    result = evaluate_policy(
        nina_status="VERIFIED",
        igor_status="VERIFIED",
        evidence_count=6,
        replay_status="PASS",
        human_approved=False,
    )
    assert result.status == "VERIFIED"


def test_report_is_sealed_with_sha256():
    report = build_decision_report(
        task_id="task-1",
        run_id="run-1",
        task="Calculate 17 * 23",
        nina={"status": "VERIFIED"},
        igor={"status": "VERIFIED"},
        replay={"status": "VERIFIED"},
        human_gate={"status": "BLOCK"},
        evidence_ids=["e1", "e2"],
        human_approved=False,
        human_actor="",
        human_reason="pending owner review",
    )
    assert report["schema"] == "ola.decision-report.v1"
    assert report["policy"]["status"] == "VERIFIED"
    assert len(report["report_sha256"]) == 64



def _report_kwargs():
    return {
        "task_id": "invoice-task-1",
        "run_id": "invoice-run-1",
        "task": '{"service_id":"invoice.verify"}',
        "nina": {"status": "VERIFIED"},
        "igor": {"status": "VERIFIED"},
        "replay": {"status": "UNKNOWN"},
        "human_gate": {"status": "REVIEW_REQUIRED"},
        "evidence_ids": ["evidence-1"],
        "human_approved": False,
        "human_actor": "",
        "human_reason": "awaiting independent human review",
    }


def _sample_business_result():
    return {
        "schema": "ola.invoice-business-result.v1",
        "service_id": "invoice.verify",
        "service_version": "1.0.0",
        "verification_status": "CONSISTENT",
        "invoice": {
            "invoice_number": "SYN-REPORT-001",
            "supplier_name": "Fictional Vendor Report",
            "currency": "EUR",
            "net_amount": "100.00",
            "vat_rate_percent": "21",
            "vat_amount": "21.00",
            "gross_amount": "121.00",
            "line_items": [],
        },
        "payment_action": "NONE",
    }


def test_customer_report_contains_the_same_igor_result_object_and_digest():
    business_result = _sample_business_result()
    result_digest = hashlib.sha256(
        canonical_json(business_result).encode("utf-8")
    ).hexdigest()

    report = build_decision_report(
        **_report_kwargs(),
        business_result=business_result,
        business_result_sha256=result_digest,
    )

    assert report["business_result"] is business_result
    assert report["business_result_sha256"] == result_digest
    material = dict(report)
    supplied_report_digest = material.pop("report_sha256")
    assert hashlib.sha256(
        canonical_json(material).encode("utf-8")
    ).hexdigest() == supplied_report_digest


def test_customer_report_rejects_a_one_byte_business_result_change():
    verified_result = _sample_business_result()
    verified_digest = hashlib.sha256(
        canonical_json(verified_result).encode("utf-8")
    ).hexdigest()
    altered_result = _sample_business_result()
    altered_result["invoice"]["gross_amount"] = "121.01"

    with pytest.raises(ValueError, match="business_result digest"):
        build_decision_report(
            **_report_kwargs(),
            business_result=altered_result,
            business_result_sha256=verified_digest,
        )


def test_legacy_report_without_new_result_fields_remains_compatible():
    report = build_decision_report(**_report_kwargs())

    assert "business_result" not in report
    assert "business_result_sha256" not in report
    material = dict(report)
    digest = material.pop("report_sha256")
    assert digest == hashlib.sha256(
        canonical_json(material).encode("utf-8")
    ).hexdigest()


def test_report_package_digest_scope_includes_business_result_and_detects_tampering():
    from app.report_review import _verified_report_digest

    business_result = _sample_business_result()
    digest = hashlib.sha256(
        canonical_json(business_result).encode("utf-8")
    ).hexdigest()
    report = build_decision_report(
        **_report_kwargs(),
        business_result=business_result,
        business_result_sha256=digest,
    )
    verified = _verified_report_digest({"decision_report": report})
    assert verified == report["report_sha256"]

    report["business_result"]["invoice"]["gross_amount"] = "121.02"
    assert _verified_report_digest({"decision_report": report}) is None


def test_business_result_digest_cannot_be_supplied_without_result():
    with pytest.raises(ValueError, match="without business_result"):
        build_decision_report(
            **_report_kwargs(),
            business_result_sha256="a" * 64,
        )
