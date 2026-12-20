import base64
import hashlib
import uuid

from fastapi.testclient import TestClient

from app.api_key_hashing import api_key_fingerprint
from app.database import SessionLocal
from app.main import app
from app.models import ApiKey, EvidenceRecord, Tenant
from app.document_store import find_duplicate_invoice_number, store_invoice_pdf


def _build_pdf(vat_amount="210.00", gross_amount="1210.00"):
    lines = [
        "Invoice Number: TEST-INV-001",
        "Supplier: Example GmbH",
        "Currency: EUR",
        "Net Amount: 1000.00",
        "VAT Rate: 21",
        f"VAT Amount: {vat_amount}",
        f"Gross Amount: {gross_amount}",
        f"Line Item: Consulting 1000.00 {vat_amount} {gross_amount}",
    ]

    commands = ["BT /F1 12 Tf 36 740 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -18 Td")
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append("(" + escaped + ") Tj")
    commands.append("ET")
    stream = (" ".join(commands) + "\n").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
        + stream + b"endstream",
    ]
    content = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n".encode("ascii"))
        content.extend(obj)
        content.extend(b"\nendobj\n")
    xref_offset = len(content)
    content.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    content.extend(
        b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"
        + str(xref_offset).encode("ascii") + b"\n%%EOF\n"
    )
    return bytes(content)


def _document_keyring():
    key = bytes(range(32))
    encoded = base64.urlsafe_b64encode(key).rstrip(b"=").decode("ascii")
    return '{"doc-test-1":"' + encoded + '"}'


def test_document_upload_stores_encrypted_original_and_returns_bound_intent(monkeypatch, tmp_path):
    tenant_id = str(uuid.uuid4())
    requester_id = str(uuid.uuid4())
    raw_key = "document-upload-" + uuid.uuid4().hex
    monkeypatch.setenv("OLA_DOCUMENT_STORE_PATH", str(tmp_path))
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", _document_keyring())
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", "doc-test-1")

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="invoice-document-upload-test"))
        db.add(ApiKey(
            id=requester_id,
            tenant_id=tenant_id,
            key_hash=api_key_fingerprint(raw_key),
        ))
        db.commit()

    source = _build_pdf()
    response = TestClient(app).post(
        "/documents",
        headers={
            "X-API-Key": raw_key,
            "Content-Type": "application/pdf",
        },
        content=source,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    document = body["document"]
    assert document["document_id"]
    assert document["sha256"] == hashlib.sha256(source).hexdigest()
    assert document["bytes"] == len(source)
    assert document["page_count"] == 1
    assert document["storage_version"]
    assert body["checkout_task"]
    assert "invoice.verify" in body["checkout_task"]

    stored_path = tmp_path / tenant_id / (document["document_id"] + ".pdf.enc")
    assert stored_path.exists()
    ciphertext = stored_path.read_bytes()
    assert ciphertext != source
    assert b"TEST-INV-001" not in ciphertext
    assert b"Example GmbH" not in ciphertext

    with SessionLocal() as db:
        evidence = db.query(EvidenceRecord).filter(
            EvidenceRecord.tenant_id == tenant_id
        ).all()
    assert evidence == []



def test_duplicate_invoice_number_scan_is_limited_to_same_tenant_and_owner(
    monkeypatch, tmp_path
):
    tenant_id = str(uuid.uuid4())
    owner_one = str(uuid.uuid4())
    owner_two = str(uuid.uuid4())
    monkeypatch.setenv("OLA_DOCUMENT_STORE_PATH", str(tmp_path))
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", _document_keyring())
    monkeypatch.setenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", "doc-test-1")

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="invoice-duplicate-owner-scope-test"))
        db.commit()

    first = store_invoice_pdf(tenant_id, owner_one, _build_pdf())
    duplicate = store_invoice_pdf(tenant_id, owner_one, _build_pdf())
    other_owner = store_invoice_pdf(tenant_id, owner_two, _build_pdf())

    assert find_duplicate_invoice_number(
        tenant_id, owner_one, first["document_id"], "TEST-INV-001"
    ) is True
    assert find_duplicate_invoice_number(
        tenant_id, owner_two, other_owner["document_id"], "TEST-INV-001"
    ) is False
    assert duplicate["owner_id"] == owner_one
