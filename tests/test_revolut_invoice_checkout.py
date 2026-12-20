import pytest
from fastapi import HTTPException

from app import main


def test_revolut_checkout_rejects_non_invoice_service_before_provider_setup(monkeypatch):
    monkeypatch.setattr(
        main,
        "identity_from_key",
        lambda *_args, **_kwargs: ("tenant-test", "requester-test"),
    )

    def unexpected_provider_setup():
        pytest.fail("unsupported service intent reached Revolut provider configuration")

    monkeypatch.setattr(main, "validate_revolut_configuration", unexpected_provider_setup)

    with pytest.raises(HTTPException) as exc:
        main.create_revolut_checkout_session(
            {"task": "Run a generic workflow"},
            "tenant-api-key",
            "revolut-idempotency-key",
        )

    assert exc.value.status_code == 400
    assert "invoice.verify" in str(exc.value.detail)


def test_revolut_checkout_rejects_malformed_invoice_intent_before_provider_setup(monkeypatch):
    monkeypatch.setattr(
        main,
        "identity_from_key",
        lambda *_args, **_kwargs: ("tenant-test", "requester-test"),
    )

    def unexpected_provider_setup():
        pytest.fail("malformed invoice intent reached Revolut provider configuration")

    monkeypatch.setattr(main, "validate_revolut_configuration", unexpected_provider_setup)

    with pytest.raises(HTTPException) as exc:
        main.create_revolut_checkout_session(
            {"task": '{"service_id":"invoice.verify","service_version":"999"}'},
            "tenant-api-key",
            "revolut-idempotency-key",
        )

    assert exc.value.status_code == 400
