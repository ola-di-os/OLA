"""Encrypted, owner-bound PDF storage for paid invoice verification."""
import base64
import binascii
import hashlib
import json
import os
import re
import uuid
from io import BytesIO
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pypdf import PdfReader

from .hashchain import canonical_json

MAX_PDF_BYTES = 12 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_PDF_TEXT_CHARS = 120_000
_ENVELOPE_PREFIX = b"OLADOC1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


class DocumentStoreError(ValueError):
    """The source PDF is invalid or is not accessible in this request scope."""

    code = 400


class DocumentStoreUnavailable(DocumentStoreError):
    """Required private document-storage security configuration is unavailable."""

    code = 503


def _root():
    root = Path(os.getenv("OLA_DOCUMENT_STORE_PATH", "/data/documents"))
    if not root.is_absolute():
        raise DocumentStoreUnavailable("document storage path must be absolute")
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or not root.is_dir():
            raise DocumentStoreUnavailable("document storage root is not a private directory")
        root.chmod(0o700)
    except DocumentStoreUnavailable:
        raise
    except OSError:
        raise DocumentStoreUnavailable("document storage root is unavailable") from None
    return root


def _keyring():
    raw = os.getenv("OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON", "")
    if not isinstance(raw, str) or not raw or len(raw) > 16_384:
        raise DocumentStoreUnavailable("document encryption keyring is not configured")
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise DocumentStoreUnavailable("document encryption keyring is invalid JSON") from None
    if not isinstance(value, dict) or not value:
        raise DocumentStoreUnavailable("document encryption keyring must be a non-empty object")
    for key_id, encoded in value.items():
        if not isinstance(key_id, str) or not _KEY_ID_RE.fullmatch(key_id):
            raise DocumentStoreUnavailable("document encryption key id is invalid")
        if not isinstance(encoded, str) or not encoded or len(encoded) > 128:
            raise DocumentStoreUnavailable("document encryption key encoding is invalid")
    return value


def _decode_key(encoded):
    try:
        raw = base64.b64decode(
            encoded + "=" * ((4 - len(encoded) % 4) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (ValueError, binascii.Error):
        raise DocumentStoreUnavailable("document encryption key must be canonical base64url") from None
    canonical = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    if len(raw) != 32 or canonical != encoded:
        raise DocumentStoreUnavailable("document encryption key must be a canonical 256-bit AES key")
    return raw


def _active_key():
    key_id = os.getenv("OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID", "")
    if not isinstance(key_id, str) or not _KEY_ID_RE.fullmatch(key_id):
        raise DocumentStoreUnavailable("active document encryption key id is not configured")
    keyring = _keyring()
    if key_id not in keyring:
        raise DocumentStoreUnavailable("active document encryption key is missing from the keyring")
    return key_id, _decode_key(keyring[key_id])


def _key_for_id(key_id):
    if not isinstance(key_id, str) or not _KEY_ID_RE.fullmatch(key_id):
        raise DocumentStoreUnavailable("stored document encryption key id is invalid")
    keyring = _keyring()
    encoded = keyring.get(key_id)
    if encoded is None:
        raise DocumentStoreUnavailable("stored document encryption key is unavailable")
    return _decode_key(encoded)


def _tenant_dir(tenant_id):
    try:
        normalized = str(uuid.UUID(tenant_id))
    except (TypeError, ValueError, AttributeError):
        raise DocumentStoreError("tenant identity is invalid") from None
    if normalized != tenant_id:
        raise DocumentStoreError("tenant identity must be canonical")
    directory = _root() / normalized
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise DocumentStoreError("tenant document directory is invalid")
        directory.chmod(0o700)
    except DocumentStoreError:
        raise
    except OSError:
        raise DocumentStoreUnavailable("tenant document directory is unavailable") from None
    return directory


def _inspect_pdf(content):
    if not isinstance(content, bytes) or not content:
        raise DocumentStoreError("PDF body is empty")
    if len(content) > MAX_PDF_BYTES:
        raise DocumentStoreError("PDF exceeds the 12 MiB size limit")
    if not content.startswith(b"%PDF-"):
        raise DocumentStoreError("content is not a PDF")
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise DocumentStoreError("encrypted source PDFs are not supported")
        page_count = len(reader.pages)
        if page_count < 1 or page_count > MAX_PDF_PAGES:
            raise DocumentStoreError("PDF page count is outside the supported range")
        pages = []
        total_text = 0
        for page in reader.pages:
            text = page.extract_text() or ""
            if not isinstance(text, str):
                raise DocumentStoreError("PDF text layer could not be decoded")
            total_text += len(text)
            if total_text > MAX_PDF_TEXT_CHARS:
                raise DocumentStoreError("extracted PDF text exceeds the processing limit")
            pages.append(text)
    except DocumentStoreError:
        raise
    except Exception:
        raise DocumentStoreError("PDF structure or text layer could not be validated") from None
    if total_text < 40:
        raise DocumentStoreError("PDF has no usable text layer; scanned PDFs are not supported")
    return page_count, pages


def _aad(manifest):
    return canonical_json({
        "tenant_id": manifest["tenant_id"],
        "owner_id": manifest["owner_id"],
        "document_id": manifest["document_id"],
        "sha256": manifest["sha256"],
        "bytes": manifest["bytes"],
        "page_count": manifest["page_count"],
        "storage_version": manifest["storage_version"],
        "media_type": manifest["media_type"],
        "encryption": manifest["encryption"],
        "encryption_key_id": manifest["encryption_key_id"],
    }).encode("utf-8")


def _write_new_file(path, content):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(path), flags, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise DocumentStoreUnavailable("document storage write failed") from None


def _read_regular_file(path, max_bytes):
    if path.is_symlink():
        raise DocumentStoreError("document storage contains an unexpected symbolic link")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(path), flags)
        with os.fdopen(descriptor, "rb") as stream:
            content = stream.read(max_bytes + 1)
    except OSError:
        raise DocumentStoreError("document file is unavailable") from None
    if len(content) > max_bytes:
        raise DocumentStoreError("stored document exceeds its size limit")
    return content


def store_invoice_pdf(tenant_id, owner_id, content):
    """Validate and encrypt an original PDF without writing its contents to the ledger."""
    try:
        normalized_owner = str(uuid.UUID(owner_id))
    except (TypeError, ValueError, AttributeError):
        raise DocumentStoreError("document owner identity is invalid") from None
    if normalized_owner != owner_id:
        raise DocumentStoreError("document owner identity must be canonical")

    key_id, key = _active_key()
    page_count, _pages = _inspect_pdf(content)
    document_id = str(uuid.uuid4())
    directory = _tenant_dir(tenant_id)
    pdf_path = directory / (document_id + ".pdf.enc")
    manifest_path = directory / (document_id + ".json")
    manifest = {
        "document_id": document_id,
        "tenant_id": tenant_id,
        "owner_id": owner_id,
        "sha256": hashlib.sha256(content).hexdigest(),
        "bytes": len(content),
        "page_count": page_count,
        "storage_version": str(uuid.uuid4()),
        "media_type": "application/pdf",
        "encryption": "AES-256-GCM",
        "encryption_key_id": key_id,
    }

    nonce = os.urandom(12)
    encrypted = _ENVELOPE_PREFIX + nonce + AESGCM(key).encrypt(
        nonce, content, _aad(manifest)
    )
    manifest_bytes = canonical_json(manifest).encode("utf-8")
    try:
        _write_new_file(pdf_path, encrypted)
        _write_new_file(manifest_path, manifest_bytes)
    except Exception:
        for path in (pdf_path, manifest_path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return manifest


def get_invoice_document(tenant_id, owner_id, document_id, expected_sha256):
    """Re-open, authenticate and hash-check the exact owner-bound source PDF."""
    try:
        normalized_id = str(uuid.UUID(document_id))
        normalized_owner = str(uuid.UUID(owner_id))
    except (TypeError, ValueError, AttributeError):
        raise DocumentStoreError("document or owner identity is invalid") from None
    if normalized_id != document_id or normalized_owner != owner_id:
        raise DocumentStoreError("document and owner identities must be canonical")
    if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256):
        raise DocumentStoreError("expected document digest is invalid")

    directory = _tenant_dir(tenant_id)
    manifest_path = directory / (document_id + ".json")
    pdf_path = directory / (document_id + ".pdf.enc")
    manifest_bytes = _read_regular_file(manifest_path, 16 * 1024)
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (TypeError, ValueError, UnicodeError):
        raise DocumentStoreError("document manifest is invalid") from None
    if (
        not isinstance(manifest, dict)
        or canonical_json(manifest).encode("utf-8") != manifest_bytes
        or manifest.get("document_id") != document_id
        or manifest.get("tenant_id") != tenant_id
        or manifest.get("owner_id") != owner_id
        or manifest.get("media_type") != "application/pdf"
        or manifest.get("encryption") != "AES-256-GCM"
    ):
        raise DocumentStoreError("document is not available to this requester")
    if manifest.get("sha256") != expected_sha256:
        raise DocumentStoreError("document digest does not match the paid service intent")

    encrypted = _read_regular_file(pdf_path, MAX_PDF_BYTES + 64)
    if len(encrypted) < len(_ENVELOPE_PREFIX) + 12 + 16 or not encrypted.startswith(_ENVELOPE_PREFIX):
        raise DocumentStoreError("stored encrypted PDF envelope is invalid")
    key = _key_for_id(manifest.get("encryption_key_id"))
    nonce_start = len(_ENVELOPE_PREFIX)
    nonce = encrypted[nonce_start:nonce_start + 12]
    try:
        content = AESGCM(key).decrypt(
            nonce, encrypted[nonce_start + 12:], _aad(manifest)
        )
    except (InvalidTag, ValueError, TypeError):
        raise DocumentStoreError("stored PDF authentication tag verification failed") from None

    actual_sha256 = hashlib.sha256(content).hexdigest()
    if (
        actual_sha256 != expected_sha256
        or actual_sha256 != manifest.get("sha256")
        or len(content) != manifest.get("bytes")
    ):
        raise DocumentStoreError("stored PDF integrity check failed")
    page_count, pages = _inspect_pdf(content)
    if page_count != manifest.get("page_count"):
        raise DocumentStoreError("stored PDF page count changed")
    return {"metadata": manifest, "pages": pages}


MAX_OWNER_DUPLICATE_SCAN_DOCUMENTS = 100


def find_duplicate_invoice_number(tenant_id, owner_id, document_id, invoice_number):
    """Find an exact invoice-number occurrence in another encrypted source PDF.

    The scan is restricted to this tenant and document owner. It returns True
    for a possible duplicate, False when the bounded scan is complete, and
    None when the scan cannot be completed safely. No invoice number is
    persisted or logged.
    """
    try:
        normalized_owner = str(uuid.UUID(owner_id))
        normalized_document = str(uuid.UUID(document_id))
    except (TypeError, ValueError, AttributeError):
        raise DocumentStoreError("document or owner identity is invalid") from None
    if normalized_owner != owner_id or normalized_document != document_id:
        raise DocumentStoreError("document and owner identities must be canonical")
    if not isinstance(invoice_number, str) or not invoice_number.strip() or len(invoice_number) > 300:
        raise DocumentStoreError("invoice number is invalid")

    directory = _tenant_dir(tenant_id)
    candidates = []
    for manifest_path in sorted(directory.glob("*.json")):
        try:
            manifest_bytes = _read_regular_file(manifest_path, 16 * 1024)
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except (DocumentStoreError, OSError, UnicodeError, ValueError, TypeError):
            return None
        if (
            not isinstance(manifest, dict)
            or canonical_json(manifest).encode("utf-8") != manifest_bytes
            or manifest.get("tenant_id") != tenant_id
            or not isinstance(manifest.get("document_id"), str)
            or not isinstance(manifest.get("owner_id"), str)
        ):
            return None
        if manifest.get("owner_id") != owner_id or manifest.get("document_id") == document_id:
            continue
        candidates.append(manifest)
        if len(candidates) > MAX_OWNER_DUPLICATE_SCAN_DOCUMENTS:
            return None

    needle = " ".join(invoice_number.split()).casefold()
    duplicate_pattern = re.compile(
        r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    )
    for manifest in candidates:
        try:
            stored = get_invoice_document(
                tenant_id, owner_id, manifest["document_id"], manifest["sha256"]
            )
        except (DocumentStoreError, KeyError, TypeError):
            return None
        source = " ".join(" ".join(page.split()) for page in stored["pages"]).casefold()
        if duplicate_pattern.search(source):
            return True
    return False
