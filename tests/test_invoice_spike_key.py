
import base64
import json
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_key_helper_prints_only_session_scoped_powershell_assignments(tmp_path):
    script = ROOT / "scripts" / "invoice_spike_key.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )

    lines = result.stdout.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith(
        "$env:OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON = '"
    )
    assert lines[1] == (
        "$env:OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID = 'invoice-spike-ephemeral'"
    )
    encoded_json = lines[0].split(" = '", 1)[1][:-1]
    keyring = json.loads(encoded_json)
    encoded_key = keyring["invoice-spike-ephemeral"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", encoded_key)
    raw_key = base64.urlsafe_b64decode(encoded_key + "=")
    assert len(raw_key) == 32
    assert result.stderr == ""
    assert list(tmp_path.iterdir()) == []
