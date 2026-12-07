#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet("qwen3.5:4b", "phi3:mini", "gemma4:12b")]
    [string]$Model = "qwen3.5:4b",
    [string]$CaseId = "invoice-003",
    [ValidateRange(1, 3)]
    [int]$MaxModelCalls = 3,
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$baseUrl = "http://127.0.0.1:11434"
$environmentNames = @(
    "OLA_LLM_MODE",
    "OLA_LLM_PROVIDER",
    "OLA_LLM_MODEL",
    "OLA_LLM_TIMEOUT",
    "OLA_OLLAMA_NUM_CTX",
    "OLA_OLLAMA_NUM_PREDICT",
    "OLLAMA_BASE_URL",
    "OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON",
    "OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID"
)
$previousEnvironment = @{}
foreach ($name in $environmentNames) {
    $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

$exitCode = 0
$locationPushed = $false

try {
    Push-Location $repoRoot
    $locationPushed = $true

    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        throw "Python was not found on PATH. Install Python and repository requirements first."
    }
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        throw "Ollama CLI was not found on PATH. Install/start local Ollama first."
    }

    $modelRows = @(& ollama list)
    if ($LASTEXITCODE -ne 0) {
        throw "ollama list failed. Start the local Ollama installation and retry."
    }
    $installedModels = @(
        $modelRows | Select-Object -Skip 1 | ForEach-Object {
            $parts = ("$_").Trim() -split "\s+"
            if ($parts.Length -gt 0) { $parts[0] }
        }
    )
    if ($installedModels -notcontains $Model) {
        throw "Model '$Model' is not installed locally. No model was downloaded. Install it deliberately, then rerun."
    }

    $null = Invoke-RestMethod -Uri "$baseUrl/api/tags" -Method Get -TimeoutSec 5

    $env:OLA_LLM_MODE = "required"
    $env:OLA_LLM_PROVIDER = "ollama"
    $env:OLA_LLM_MODEL = $Model
    $env:OLA_LLM_TIMEOUT = "180"
    $env:OLA_OLLAMA_NUM_CTX = "4096"
    $env:OLA_OLLAMA_NUM_PREDICT = "1024"
    $env:OLLAMA_BASE_URL = $baseUrl

    $keyCommands = @(& python scripts/invoice_spike_key.py)
    if ($LASTEXITCODE -ne 0 -or $keyCommands.Count -ne 2) {
        throw "Temporary test-key helper failed; no invoice run was started."
    }
    if (-not $keyCommands[0].StartsWith('$env:OLA_DOCUMENT_ENCRYPTION_KEYRING_JSON = ''') -or
        -not $keyCommands[1].StartsWith('$env:OLA_DOCUMENT_ENCRYPTION_ACTIVE_KEY_ID = ''invoice-spike-ephemeral''')) {
        throw "Temporary test-key helper returned an unexpected command shape."
    }
    Invoke-Expression ($keyCommands -join [Environment]::NewLine)
    $keyCommands = $null

    if ([string]::IsNullOrWhiteSpace($OutputDir)) {
        $safeModel = $Model -replace "[^A-Za-z0-9._-]", "-"
        $OutputDir = "reports/invoice-spike/$safeModel/smoke"
    }

    & python scripts/invoice_spike.py --mode real --case-id $CaseId --model $Model --max-model-calls $MaxModelCalls --output-dir $OutputDir
    $spikeExitCode = $LASTEXITCODE
    $reportPath = Join-Path $repoRoot (Join-Path $OutputDir "invoice-spike-real.json")
    if (-not (Test-Path -LiteralPath $reportPath)) {
        throw "Spike did not create its summary report. Python exit code: $spikeExitCode"
    }

    $report = Get-Content -LiteralPath $reportPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $case = @($report.case_results | Where-Object { $_.case_id -eq $CaseId } | Select-Object -First 1)
    if ($case.Count -eq 0) {
        throw "The summary report does not contain selected case '$CaseId'."
    }
    $case = $case[0]
    $mismatch = if ($case.field_mismatches) {
        $case.field_mismatches | ConvertTo-Json -Compress
    } else {
        "{}"
    }

    [pscustomobject]@{
        run_mode = $report.run_mode
        status = $report.status
        provider = $report.provider
        model = $report.model.name
        model_parameter_size = $report.model.parameter_size
        model_size_bytes = $report.model.model_size_bytes
        quantization = $report.model.quantization_level
        endpoint_scope = $report.model.endpoint_scope
        source_text_leaves_machine = $report.source_text_leaves_machine
        model_call_count = $report.model_call_count
        json_retry_count = $report.json_retry_count
        invoice_status = $case.observed_status
        field_mismatches = $mismatch
        source_citation_status = $case.source_citation_status
        source_reference_count = $case.source_reference_count
        source_reference_error_count = $case.source_reference_error_count
        igor_status = $case.igor_status
        report_contains_igor_result = $case.report_contains_igor_result
        fully_correct = $case.fully_correct
        elapsed_seconds = $case.elapsed_seconds
        report_path = $reportPath
        runner_exit_code = $spikeExitCode
    } | Format-List

    if ($spikeExitCode -ne 0) {
        $exitCode = $spikeExitCode
    }
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    $exitCode = 2
}
finally {
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], "Process")
    }
    if ($locationPushed) {
        Pop-Location
    }
}

if ($exitCode -ne 0) {
    exit $exitCode
}
