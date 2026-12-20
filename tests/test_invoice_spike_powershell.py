import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_invoice_spike.ps1"


def test_invoice_spike_powershell_wrapper_has_safe_local_only_defaults():
    content = SCRIPT.read_text(encoding="utf-8")
    assert '[string]$Model = "qwen3.5:4b"' in content
    assert '[string]$CaseId = "invoice-003"' in content
    assert '[int]$MaxModelCalls = 3' in content
    assert 'http://127.0.0.1:11434' in content
    assert 'ollama list' in content
    assert 'python scripts/invoice_spike_key.py' in content
    assert 'gemma4:cloud' not in content
    assert 'Invoke-Expression ($keyCommands -join [Environment]::NewLine)' in content
    assert '[Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], "Process")' in content


@pytest.mark.skipif(os.name != "nt", reason="PowerShell parser validation runs in Windows CI")
def test_invoice_spike_powershell_wrapper_parses_on_windows():
    powershell = shutil.which("pwsh") or shutil.which("powershell")
    if not powershell:
        pytest.skip("PowerShell is not installed on this Windows runner")
    quoted_path = str(SCRIPT).replace("'", "''")
    command = (
        "$tokens=$null; $parseErrors=$null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{quoted_path}',"
        "[ref]$tokens,[ref]$parseErrors) | Out-Null; "
        "if ($parseErrors.Count -gt 0) { $parseErrors | ForEach-Object { "
        "[Console]::Error.WriteLine($_.Message) }; exit 1 }"
    )
    result = subprocess.run(
        [powershell, "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
