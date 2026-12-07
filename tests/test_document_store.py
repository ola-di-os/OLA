import uuid

import pytest

from app.document_store import (
    DocumentStoreError,
    DocumentStoreUnavailable,
    get_invoice_document,
    store_invoice_pdf,
)
from test_invoice_document_upload import _build_pdf, _document_keyring


def _configure_store(monkeypatch, tmp_path):
    monkeypatch.setenv("OLA_DOCUMENT_STORE_PATH", str(tmp_path))
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", _document_keyring())
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", "doc-test-1")


def test_document_store_rejects_cross_user_and_cross_tenant_reads(monkeypatch, tmp_path):
    _configure_store(monkeypatch, tmp_path)
    tenant_id = str(uuid.uuid4())
    owner_id = str(uuid.uuid4())
    manifest = store_invoice_pdf(tenant_id, owner_id, _build_pdf())

    with pytest.raises(DocumentStoreError, match="not available"):
        get_invoice_document(
            tenant_id, str(uuid.uuid4()), manifest["document_id"], manifest["sha256"]
        )
    with pytest.raises(DocumentStoreError, match="not available"):
        get_invoice_document(
            str(uuid.uuid4()), owner_id, manifest["document_id"], manifest["sha256"]
        )


def test_document_store_detects_ciphertext_tampering(monkeypatch, tmp_path):
    _configure_store(monkeypatch, tmp_path)
    tenant_id = str(uuid.uuid4())
    owner_id = str(uuid.uuid4())
    manifest = store_invoice_pdf(tenant_id, owner_id, _build_pdf())
    ciphertext_path = (
        tmp_path / tenant_id / (manifest["document_id"] + ".pdf.enc")
    )
    ciphertext = bytearray(ciphertext_path.read_bytes())
    ciphertext[-1] ^= 0x01
    ciphertext_path.write_bytes(ciphertext)

    with pytest.raises(DocumentStoreError, match="authentication tag"):
        get_invoice_document(
            tenant_id, owner_id, manifest["document_id"], manifest["sha256"]
        )


def test_document_store_fails_closed_when_encryption_key_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("OLA_DOCUMENT_STORE_PATH", str(tmp_path))
    monkeypatch.delenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", raising=False)
    monkeypatch.delenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", raising=False)

    with pytest.raises(DocumentStoreUnavailable, match="keyring"):
        store_invoice_pdf(str(uuid.uuid4()), str(uuid.uuid4()), _build_pdf())
