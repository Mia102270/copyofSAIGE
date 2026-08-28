param(
    [string]$CodexExecutable = "C:\Users\Asus\AppData\Local\OpenAI\Codex\bin\d5f4c71927a04589\codex.exe",
    [string]$CodexHome = "E:\SAIGE\nl2repo-runs\codex-homes\single",
    [string]$RunsRoot = "E:\SAIGE\nl2repo-runs",
    [ValidateRange(30, 600)]
    [int]$MaxDurationSeconds = 180
)

$ErrorActionPreference = "Stop"

if ($env:TERM_PROGRAM -ne "vscode") {
    throw "Run this script in a VS Code integrated PowerShell terminal."
}

$scriptRoot = $PSScriptRoot
$previousCodexHome = $env:CODEX_HOME
try {
    $env:CODEX_HOME = [System.IO.Path]::GetFullPath($CodexHome)
    $doctorJson = (& $CodexExecutable doctor --json 2>$null | Out-String)
} finally {
    $env:CODEX_HOME = $previousCodexHome
}
$doctorReport = $doctorJson | ConvertFrom-Json
$blockingSandboxChecks = @(
    $doctorReport.checks.PSObject.Properties |
        Where-Object { $_.Value.category -eq "sandbox" -and $_.Value.status -ne "ok" }
)
if ($blockingSandboxChecks.Count -gt 0) {
    $summaries = $blockingSandboxChecks | ForEach-Object { $_.Value.summary }
    throw "Windows sandbox is not ready: $($summaries -join '; '). Run /setup-default-sandbox first. No model request was made."
}

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$smokeRoot = Join-Path $RunsRoot "infrastructure\$timestamp-vscode-write-smoke"
$workspace = Join-Path $smokeRoot "workspace"
$runDirectory = Join-Path $smokeRoot "run"
New-Item -ItemType Directory -Force -Path $workspace | Out-Null
New-Item -ItemType Directory -Force -Path $runDirectory | Out-Null

& (Join-Path $scriptRoot "run_codex_task.ps1") `
    -Method single `
    -CodexHome $CodexHome `
    -Workspace $workspace `
    -PromptTemplate (Join-Path $scriptRoot "fixtures\write-smoke-template.md") `
    -TaskSpecification (Join-Path $scriptRoot "fixtures\write-smoke-task.md") `
    -OutputDirectory $runDirectory `
    -CodexExecutable $CodexExecutable `
    -MaxDurationSeconds $MaxDurationSeconds | Out-Host

$probePath = Join-Path $workspace "sandbox-write-probe.txt"
$stderrPath = Join-Path $runDirectory "codex-stderr.txt"
$stderrText = if (Test-Path -LiteralPath $stderrPath) {
    [System.IO.File]::ReadAllText($stderrPath)
} else {
    ""
}
$expectedText = "CODEX_SANDBOX_WRITE_OK`n"
$actualText = if (Test-Path -LiteralPath $probePath) {
    [System.IO.File]::ReadAllText($probePath)
} else {
    $null
}
$forbiddenDiagnostics = [regex]::Matches(
    $stderrText,
    "CreateRestrictedToken|read-only sandbox|Guardian",
    [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
) | ForEach-Object { $_.Value } | Select-Object -Unique

$passed = $actualText -ceq $expectedText -and $forbiddenDiagnostics.Count -eq 0
$result = [ordered]@{
    passed = $passed
    smoke_root = $smokeRoot
    probe_path = $probePath
    exact_content_match = $actualText -ceq $expectedText
    forbidden_diagnostics = @($forbiddenDiagnostics)
    stderr_path = $stderrPath
}
$result | ConvertTo-Json -Depth 4

if (-not $passed) {
    throw "VS Code write smoke test failed. Preserve $smokeRoot and inspect the recorded logs."
}
