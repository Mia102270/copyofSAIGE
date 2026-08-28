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

    [ValidateRange(1, 86400)]
    [int]$MaxDurationSeconds = 900,

    [ValidateRange(0, 600)]
    [int]$IdleStopSeconds = 0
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
Formal NL2Repo runs must be launched from a VS Code integrated terminal.
Open E:\SAIGE\SAIGE in VS Code, create a PowerShell terminal, and run this script there.
Use -AllowNonVSCodeTerminal only for explicitly labelled infrastructure diagnostics.
"@
}

$templateText = [System.IO.File]::ReadAllText($resolvedTemplate)
$specificationText = [System.IO.File]::ReadAllText($resolvedSpecification)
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

# A CLI launched from Codex Desktop can inherit the parent task's managed
# permission profile and silently override this experiment's sandbox flags.
# Formal runs must behave like a standalone CLI process from VS Code.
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
    "-c", 'default_permissions=":workspace"',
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

$stdoutTask = $process.StandardOutput.ReadToEndAsync()
$stderrTask = $process.StandardError.ReadToEndAsync()
$process.StandardInput.Write($promptText)
$process.StandardInput.Close()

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
$stopReason = ""
$deadline = $startedAt.AddSeconds($MaxDurationSeconds)

while (-not $process.HasExited) {
    if ($process.WaitForExit(1000)) {
        break
    }

    $now = [DateTimeOffset]::Now
    if ($Method -eq "saige") {
        $mailResultRoot = [System.IO.Path]::Combine(
            $resolvedWorkspace,
            ".mails",
            "root"
        )
        $mailResultFile = Get-ChildItem `
            -LiteralPath $mailResultRoot `
            -Recurse `
            -File `
            -Filter "result.txt" `
            -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($null -ne $mailResultFile) {
            $mailText = [System.IO.File]::ReadAllText($mailResultFile.FullName)
            if ($mailText -match "(?im)^Status:\s*(success|failure|failed|terminated)\s*$") {
                $stopReason = "mail-result"
                break
            }
        }
    }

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

    if ($now -ge $deadline) {
        $timedOut = $true
        $stopReason = "max-duration"
        break
    }
}

if (-not $process.HasExited) {
    if ($stopReason -eq "max-duration") {
        $timedOut = $true
    }
    else {
        $earlyControllerStop = $true
    }
    $process.Kill($true)
    $process.WaitForExit()
}
$stdoutText = $stdoutTask.GetAwaiter().GetResult()
$stderrText = $stderrTask.GetAwaiter().GetResult()
$completedAt = [DateTimeOffset]::Now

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
    permission_profile = ":workspace"
    removed_ambient_codex_variables = $ambientCodexVariables
    codex_home = $resolvedCodexHome
    workspace = $resolvedWorkspace
    prompt_path = $promptPath
    started_at = $startedAt.ToString("o")
    completed_at = $completedAt.ToString("o")
    duration_seconds = [Math]::Round(($completedAt - $startedAt).TotalSeconds, 3)
    max_duration_seconds = $MaxDurationSeconds
    idle_stop_seconds = $IdleStopSeconds
    early_controller_stop = $earlyControllerStop
    stop_reason = $stopReason
    timed_out = $timedOut
    exit_code = $process.ExitCode
}
[System.IO.File]::WriteAllText(
    [System.IO.Path]::Combine($resolvedOutput, "runner.json"),
    ($runRecord | ConvertTo-Json -Depth 4)
)

Write-Output ($runRecord | ConvertTo-Json -Compress)
if (-not $earlyControllerStop -and $process.ExitCode -ne 0) {
    throw "Codex exited with code $($process.ExitCode). See $resolvedOutput for logs."
}
