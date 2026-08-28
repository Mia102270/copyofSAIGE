param(
    [string]$CodexExecutable = "",
    [string]$CodexHome = "E:\SAIGE\nl2repo-runs\codex-homes\single",
    [switch]$AllowNonVSCodeTerminal
)

$ErrorActionPreference = "Stop"

$isVSCodeTerminal = $env:TERM_PROGRAM -eq "vscode"
if (-not $isVSCodeTerminal -and -not $AllowNonVSCodeTerminal) {
    throw "This preflight must be run in a VS Code integrated terminal (TERM_PROGRAM=vscode)."
}

$codexCommand = if ([string]::IsNullOrWhiteSpace($CodexExecutable)) {
    Get-Command codex -ErrorAction Stop
} else {
    $resolvedCodexExecutable = [System.IO.Path]::GetFullPath($CodexExecutable)
    if (-not [System.IO.File]::Exists($resolvedCodexExecutable)) {
        throw "Codex executable does not exist: $resolvedCodexExecutable"
    }
    Get-Command $resolvedCodexExecutable -ErrorAction Stop
}

$version = (& $codexCommand.Source --version 2>&1 | Out-String).Trim()
$execHelp = (& $codexCommand.Source exec --help 2>&1 | Out-String)
$requiredOptions = @("--json", "--strict-config")
$missingOptions = @($requiredOptions | Where-Object { -not $execHelp.Contains($_) })
$ccSwitchReachable = Test-NetConnection -ComputerName 127.0.0.1 -Port 15721 -InformationLevel Quiet
$previousCodexHome = $env:CODEX_HOME
try {
    $env:CODEX_HOME = [System.IO.Path]::GetFullPath($CodexHome)
    $doctorJson = (& $codexCommand.Source doctor --json 2>$null | Out-String)
} finally {
    $env:CODEX_HOME = $previousCodexHome
}
$doctorReport = $doctorJson | ConvertFrom-Json
$sandboxChecks = @(
    $doctorReport.checks.PSObject.Properties |
        Where-Object { $_.Value.category -eq "sandbox" }
)
$sandboxReady = $sandboxChecks.Count -gt 0 -and @(
    $sandboxChecks | Where-Object { $_.Value.status -ne "ok" }
).Count -eq 0
$ambientCodexVariables = @(
    Get-ChildItem Env: |
        Where-Object { $_.Name -like "CODEX_*" -and $_.Name -ne "CODEX_HOME" } |
        Select-Object -ExpandProperty Name
)

$result = [ordered]@{
    passed = $isVSCodeTerminal -and $missingOptions.Count -eq 0 -and $ccSwitchReachable -and $sandboxReady
    launch_surface = if ($isVSCodeTerminal) { "vscode-integrated-terminal" } else { "non-vscode-diagnostic" }
    term_program = $env:TERM_PROGRAM
    codex_executable = $codexCommand.Source
    codex_version = $version
    codex_sha256 = (Get-FileHash -LiteralPath $codexCommand.Source -Algorithm SHA256).Hash
    required_cli_options_present = $missingOptions.Count -eq 0
    missing_cli_options = $missingOptions
    cc_switch_127_0_0_1_15721 = $ccSwitchReachable
    elevated_windows_sandbox_ready = $sandboxReady
    sandbox_checks = @($sandboxChecks | ForEach-Object {
        [ordered]@{
            id = $_.Name
            status = $_.Value.status
            summary = $_.Value.summary
        }
    })
    ambient_codex_variables_to_be_removed = $ambientCodexVariables
    recommended_invocation = 'codex exec -c approval_policy="never" -c default_permissions=":workspace" ...'
}

$result | ConvertTo-Json -Depth 4
if (-not $result.passed) {
    exit 1
}
