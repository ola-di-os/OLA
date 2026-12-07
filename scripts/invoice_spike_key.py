#!/usr/bin/env python3
"""Print temporary PowerShell assignments for an in-memory invoice-spike AES-256 key."""

import base64
import json
import secrets


def main():
    key_id = "invoice-spike-ephemeral"
    key = secrets.token_bytes(32)
    encoded = base64.urlsafe_b64encode(key).rstrip(b"=").decode("ascii")
    keyring = json.dumps({key_id: encoded}, separators=(",", ":"))
    # The output is designed to be piped to PowerShell Invoke-Expression.
    # No key or configuration is written to disk or sent to application logs.
    print("$env:OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON = '" + keyring + "'")
    print("$env:OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID = '" + key_id + "'")


if __name__ == "__main__":
    main()
