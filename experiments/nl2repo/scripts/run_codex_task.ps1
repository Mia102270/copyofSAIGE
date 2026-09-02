param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("single", "saige")]
    [string]$Method,

    [Parameter(Mandatory = $true)]
    [string]$CodexHome,

    [Parameter(Mandatory = $true)]
    [string]$Workspace,

    [Parameter(Mandatory = $true)]
    [string]$PromptTemplate,

    [Parameter(Mandatory = $true)]
    [string]$TaskSpecification,

    [Parameter(Mandatory = $true)]
    [string]$OutputDirectory,

    [string]$CodexExecutable = "",

    [switch]$AllowNonVSCodeTerminal,

    [ValidateSet("workspace-write", "danger-full-access")]
    [string]$SandboxMode = "workspace-write",

    [ValidateRange(0, 86400)]
    [int]$MaxDurationSeconds = 0,

    [ValidateRange(0, 600)]
    [int]$IdleStopSeconds = 0,

    [ValidateRange(5, 600)]
    [int]$TaskCompleteGraceSeconds = 30
)

$ErrorActionPreference = "Stop"

$resolvedCodexHome = [System.IO.Path]::GetFullPath($CodexHome)
$resolvedWorkspace = [System.IO.Path]::GetFullPath($Workspace)
$resolvedOutput = [System.IO.Path]::GetFullPath($OutputDirectory)
$resolvedTemplate = [System.IO.Path]::GetFullPath($PromptTemplate)
$resolvedSpecification = [System.IO.Path]::GetFullPath($TaskSpecification)

foreach ($requiredPath in @($resolvedCodexHome, $resolvedWorkspace)) {
    if (-not [System.IO.Directory]::Exists($requiredPath)) {
        throw "Required directory does not exist: $requiredPath"
    }
}
foreach ($requiredFile in @($resolvedTemplate, $resolvedSpecification)) {
    if (-not [System.IO.File]::Exists($requiredFile)) {
        throw "Required file does not exist: $requiredFile"
    }
}

[System.IO.Directory]::CreateDirectory($resolvedOutput) | Out-Null

$isVSCodeTerminal = $env:TERM_PROGRAM -eq "vscode"
if (-not $isVSCodeTerminal -and -not $AllowNonVSCodeTerminal) {
    throw @"
Reproducible runs should be launched from a VS Code integrated PowerShell
terminal. Set TERM_PROGRAM=vscode or pass -AllowNonVSCodeTerminal when using
another controlled command-line environment.
"@
}

$templateText = [System.IO.File]::ReadAllText($resolvedTemplate)
$specificationText = [System.IO.File]::ReadAllText($resolvedSpecification)
$promptTemplateSha256 = (Get-FileHash -LiteralPath $resolvedTemplate -Algorithm SHA256).Hash
$taskSpecificationSha256 = (Get-FileHash -LiteralPath $resolvedSpecification -Algorithm SHA256).Hash
$configPath = [System.IO.Path]::Combine($resolvedCodexHome, "config.toml")
$configSha256 = if ([System.IO.File]::Exists($configPath)) {
    (Get-FileHash -LiteralPath $configPath -Algorithm SHA256).Hash
} else { $null }
if (-not $templateText.Contains("{{TASK_SPECIFICATION}}")) {
    throw "Prompt template is missing {{TASK_SPECIFICATION}}: $resolvedTemplate"
}
$promptText = $templateText.Replace("{{TASK_SPECIFICATION}}", $specificationText)
$promptPath = [System.IO.Path]::Combine($resolvedOutput, "prompt.md")
[System.IO.File]::WriteAllText($promptPath, $promptText)

$codexCommand = if ([string]::IsNullOrWhiteSpace($CodexExecutable)) {
    Get-Command codex -ErrorAction Stop
} else {
    $resolvedCodexExecutable = [System.IO.Path]::GetFullPath($CodexExecutable)
    if (-not [System.IO.File]::Exists($resolvedCodexExecutable)) {
        throw "Codex executable does not exist: $resolvedCodexExecutable"
    }
    Get-Command $resolvedCodexExecutable -ErrorAction Stop
}
$codexVersion = (& $codexCommand.Source --version 2>&1 | Out-String).Trim()
$codexSha256 = (Get-FileHash -LiteralPath $codexCommand.Source -Algorithm SHA256).Hash
$processInfo = [System.Diagnostics.ProcessStartInfo]::new()
$processInfo.FileName = $codexCommand.Source
$processInfo.UseShellExecute = $false
$processInfo.RedirectStandardInput = $true
$processInfo.RedirectStandardOutput = $true
$processInfo.RedirectStandardError = $true
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$processInfo.StandardInputEncoding = $utf8NoBom
$processInfo.StandardOutputEncoding = $utf8NoBom
$processInfo.StandardErrorEncoding = $utf8NoBom
$processInfo.CreateNoWindow = $true

# Remove inherited task-context variables so the isolated CODEX_HOME is
# authoritative for this run.
$ambientCodexVariables = @(
    $processInfo.Environment.Keys |
        Where-Object { $_ -like "CODEX_*" -and $_ -ne "CODEX_HOME" }
)
foreach ($variableName in $ambientCodexVariables) {
    $processInfo.Environment.Remove($variableName) | Out-Null
}
$processInfo.Environment["CODEX_HOME"] = $resolvedCodexHome

foreach ($argument in @(
    "exec",
    "-c", 'approval_policy="never"',
    "-s", $SandboxMode,
    "--strict-config",
    "-C", $resolvedWorkspace,
    "--skip-git-repo-check",
    "--json",
    "-"
)) {
    $processInfo.ArgumentList.Add($argument)
}

$startedAt = [DateTimeOffset]::Now
$process = [System.Diagnostics.Process]::new()
$process.StartInfo = $processInfo
if (-not $process.Start()) {
    throw "Failed to start Codex"
}

$stdoutBuilder = [System.Text.StringBuilder]::new()
$stdoutReadTask = $process.StandardOutput.ReadLineAsync()
$stdoutClosed = $false
$stderrTask = $process.StandardError.ReadToEndAsync()
$stdinWriteError = ""
try {
    $process.StandardInput.Write($promptText)
}
catch {
    $stdinWriteError = $_.Exception.Message
}
finally {
    $process.StandardInput.Close()
}

$mailResultPath = [System.IO.Path]::Combine(
    $resolvedWorkspace,
    ".mails",
    "root",
    "result.txt"
)
$lastWorkspaceSnapshot = $null
$lastWorkspaceActivityAt = $startedAt
$timedOut = $false
$earlyControllerStop = $false
$taskCompleteSeen = $false
$taskCompleteSeenAt = $null
$taskCompleteForcedExit = $false
$stopReason = ""
$deadline = if ($MaxDurationSeconds -gt 0) {
    $startedAt.AddSeconds($MaxDurationSeconds)
} else {
    $null
}

while (-not $process.HasExited) {
    while (-not $stdoutClosed -and $stdoutReadTask.IsCompleted) {
        $stdoutLine = $stdoutReadTask.GetAwaiter().GetResult()
        if ($null -eq $stdoutLine) {
            $stdoutClosed = $true
            break
        }
        [void]$stdoutBuilder.AppendLine($stdoutLine)
        if (-not $taskCompleteSeen -and $stdoutLine -match '"type"\s*:\s*"turn\.completed"') {
            $taskCompleteSeen = $true
            $taskCompleteSeenAt = [DateTimeOffset]::Now
        }
        $stdoutReadTask = $process.StandardOutput.ReadLineAsync()
    }

    if ($process.WaitForExit(1000)) {
        break
    }

    $now = [DateTimeOffset]::Now
    try {
        $fileLines = @(
            [System.IO.Directory]::EnumerateFiles(
                $resolvedWorkspace,
                "*",
                [System.IO.SearchOption]::AllDirectories
            ) | ForEach-Object {
                $fileInfo = [System.IO.FileInfo]::new($_)
                "$($fileInfo.FullName)|$($fileInfo.Length)|$($fileInfo.LastWriteTimeUtc.Ticks)"
            }
        )
        $snapshotText = ($fileLines | Sort-Object) -join "`n"
        $snapshotBytes = [System.Text.Encoding]::UTF8.GetBytes($snapshotText)
        $sha256 = [System.Security.Cryptography.SHA256]::Create()
        try {
            $snapshot = [Convert]::ToHexString($sha256.ComputeHash($snapshotBytes))
        }
        finally {
            $sha256.Dispose()
        }
        if ($null -ne $snapshot -and $snapshot -ne $lastWorkspaceSnapshot) {
            $lastWorkspaceSnapshot = $snapshot
            $lastWorkspaceActivityAt = $now
        }
    }
    catch {
        $snapshot = $null
    }

    $pytestRan = (
        Test-Path -LiteralPath ([System.IO.Path]::Combine($resolvedWorkspace, ".pytest_cache"))
    ) -or (
        Test-Path -LiteralPath ([System.IO.Path]::Combine($resolvedWorkspace, "tests", "__pycache__"))
    )
    if (
        $IdleStopSeconds -gt 0 -and
        $pytestRan -and
        (($now - $lastWorkspaceActivityAt).TotalSeconds -ge $IdleStopSeconds)
    ) {
        $stopReason = "workspace-idle-after-tests"
        break
    }

    if ($null -ne $deadline -and $now -ge $deadline) {
        $timedOut = $true
        $stopReason = "max-duration"
        break
    }

    if (
        $taskCompleteSeen -and
        (($now - $taskCompleteSeenAt).TotalSeconds -ge $TaskCompleteGraceSeconds)
    ) {
        $taskCompleteForcedExit = $true
        $stopReason = "task-complete-grace-expired"
        break
    }
}

if (-not $process.HasExited) {
    if ($stopReason -eq "max-duration") {
        $timedOut = $true
    }
    elseif (-not $taskCompleteForcedExit) {
        $earlyControllerStop = $true
    }
    try {
        $process.Kill($true)
        $process.WaitForExit()
    }
    catch [System.InvalidOperationException] {
        # The process exited between the HasExited check and Kill.
    }
}

while (-not $stdoutClosed) {
    $stdoutLine = $stdoutReadTask.GetAwaiter().GetResult()
    if ($null -eq $stdoutLine) {
        $stdoutClosed = $true
        break
    }
    [void]$stdoutBuilder.AppendLine($stdoutLine)
    if (-not $taskCompleteSeen -and $stdoutLine -match '"type"\s*:\s*"turn\.completed"') {
        $taskCompleteSeen = $true
        $taskCompleteSeenAt = [DateTimeOffset]::Now
    }
    $stdoutReadTask = $process.StandardOutput.ReadLineAsync()
}
$stdoutText = $stdoutBuilder.ToString()
$stderrText = $stderrTask.GetAwaiter().GetResult()
$completedAt = [DateTimeOffset]::Now
$childResultCount = 0
$rootResultText = ""
$rootResultStatus = $null
$rootResultFields = @{}
if ($Method -eq "saige") {
    $mailRoot = [System.IO.Path]::Combine($resolvedWorkspace, ".mails", "root")
    if ([System.IO.Directory]::Exists($mailRoot)) {
        $childResultCount = @(
            Get-ChildItem -LiteralPath $mailRoot -Recurse -File -Filter "result.txt" -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -ne $mailResultPath }
        ).Count
    }
    if ([System.IO.File]::Exists($mailResultPath)) {
        $rootResultText = [System.IO.File]::ReadAllText($mailResultPath)
        foreach ($line in ($rootResultText -split "`r?`n")) {
            if ($line -match '^([A-Za-z][A-Za-z-]*):\s*(.*?)\s*$') {
                $rootResultFields[$Matches[1]] = $Matches[2]
            }
        }
        $rootResultStatus = $rootResultFields["Status"]
    }
}
$multiAgentVersion = $null
if ($Method -eq "saige") {
    $catalogPath = [System.IO.Path]::Combine($resolvedCodexHome, "cc-switch-model-catalog.json")
    if ([System.IO.File]::Exists($catalogPath)) {
        $catalog = [System.IO.File]::ReadAllText($catalogPath) | ConvertFrom-Json
        $activeModel = $catalog.models | Where-Object { $_.slug -eq "deepseek-v4-pro" } | Select-Object -First 1
        $multiAgentVersion = $activeModel.multi_agent_version
    }
}
$spawnAgentCallCount = @(
    $stdoutText -split "`r?`n" | Where-Object {
        $_ -match '"type"\s*:\s*"item.completed"' -and
        $_ -match '"(?:name|tool)"\s*:\s*"spawn_agent"'
    }
).Count
$saigeCapabilityValid = if ($Method -eq "saige") { $multiAgentVersion -eq "v1" } else { $null }
$contractResultPath = [System.IO.Path]::Combine(
    $resolvedWorkspace, ".mails", "root", "contract", "result.txt"
)
$saigeDelegationObserved = if ($Method -eq "saige") { $spawnAgentCallCount -gt 0 } else { $null }
$saigeContractObserved = if ($Method -eq "saige") {
    if (-not [System.IO.File]::Exists($contractResultPath)) {
        $false
    }
    else {
        # Early SAIGE agents sometimes produced a complete contract with a
        # Markdown heading, `Status: complete`, or `Status: Ready` instead of
        # the later machine-readable `Status: success` spelling.  Presence of
        # a non-empty contract proves that the independent contract agent ran;
        # only an explicit negative status invalidates the treatment.
        $contractText = [System.IO.File]::ReadAllText($contractResultPath)
        (-not [System.String]::IsNullOrWhiteSpace($contractText)) -and
        ($contractText -notmatch '(?im)^Status:\s*(failure|failed|terminated)\s*$')
    }
} else { $null }
$saigeTreatmentValid = if ($Method -eq "saige") {
    $saigeCapabilityValid -and $saigeDelegationObserved -and $saigeContractObserved
} else { $null }
$saigeIntegrationGatePassed = if ($Method -eq "saige") {
    $rootResultFields["Integration-Gate"] -eq "passed"
} else { $null }
$saigeResultStructured = if ($Method -eq "saige") {
    @(
        "Status", "SAIGE-Delegation", "Contract-Agent", "Children-Spawned",
        "Children-Integrated", "Integration-Gate", "Artifact-Build", "Artifact-Audit",
        "Clean-Install", "Clean-Import", "Dependency-Audit", "Self-Tests",
        "Contract-Review", "Requirement-Coverage", "Summary", "Risks"
    ).Where({ -not $rootResultFields.ContainsKey($_) }).Count -eq 0
} else { $null }

[System.IO.File]::WriteAllText(
    [System.IO.Path]::Combine($resolvedOutput, "codex-events.jsonl"),
    $stdoutText
)
[System.IO.File]::WriteAllText(
    [System.IO.Path]::Combine($resolvedOutput, "codex-stderr.txt"),
    $stderrText
)

$runRecord = [ordered]@{
    method = $Method
    launch_surface = if ($isVSCodeTerminal) { "vscode-integrated-terminal" } else { "non-vscode-diagnostic" }
    term_program = $env:TERM_PROGRAM
    codex_executable = $codexCommand.Source
    codex_version = $codexVersion
    codex_sha256 = $codexSha256
    approval_policy = "never"
    sandbox_mode = $SandboxMode
    removed_ambient_codex_variables = $ambientCodexVariables
    stdin_write_error = $stdinWriteError
    codex_home = $resolvedCodexHome
    workspace = $resolvedWorkspace
    prompt_path = $promptPath
    prompt_template_sha256 = $promptTemplateSha256
    task_specification_sha256 = $taskSpecificationSha256
    config_sha256 = $configSha256
    started_at = $startedAt.ToString("o")
    completed_at = $completedAt.ToString("o")
    duration_seconds = [Math]::Round(($completedAt - $startedAt).TotalSeconds, 3)
    max_duration_seconds = $MaxDurationSeconds
    idle_stop_seconds = $IdleStopSeconds
    task_complete_grace_seconds = $TaskCompleteGraceSeconds
    task_complete_seen = $taskCompleteSeen
    task_complete_seen_at = if ($null -ne $taskCompleteSeenAt) { $taskCompleteSeenAt.ToString("o") } else { $null }
    task_complete_forced_exit = $taskCompleteForcedExit
    early_controller_stop = $earlyControllerStop
    stop_reason = $stopReason
    timed_out = $timedOut
    exit_code = $process.ExitCode
    child_result_count = $childResultCount
    spawn_agent_call_count = $spawnAgentCallCount
    multi_agent_version = $multiAgentVersion
    root_result_present = if ($Method -eq "saige") { [System.IO.File]::Exists($mailResultPath) } else { $null }
    root_result_status = $rootResultStatus
    saige_capability_valid = $saigeCapabilityValid
    saige_delegation_observed = $saigeDelegationObserved
    saige_contract_observed = $saigeContractObserved
    saige_treatment_valid = $saigeTreatmentValid
    saige_result_structured = $saigeResultStructured
    saige_integration_gate_passed = $saigeIntegrationGatePassed
    saige_artifact_build = $rootResultFields["Artifact-Build"]
    saige_artifact_audit = $rootResultFields["Artifact-Audit"]
    saige_clean_install = $rootResultFields["Clean-Install"]
    saige_clean_import = $rootResultFields["Clean-Import"]
    saige_dependency_audit = $rootResultFields["Dependency-Audit"]
    saige_contract_review = $rootResultFields["Contract-Review"]
    saige_valid = $saigeTreatmentValid
}
[System.IO.File]::WriteAllText(
    [System.IO.Path]::Combine($resolvedOutput, "runner.json"),
    ($runRecord | ConvertTo-Json -Depth 4)
)

Write-Output ($runRecord | ConvertTo-Json -Compress)
if (
    -not $timedOut -and
    -not $earlyControllerStop -and
    -not $taskCompleteForcedExit -and
    $process.ExitCode -ne 0
) {
    throw "Codex exited with code $($process.ExitCode). See $resolvedOutput for logs."
}
