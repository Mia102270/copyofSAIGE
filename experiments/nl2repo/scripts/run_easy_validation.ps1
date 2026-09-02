param(
    [ValidateSet("smoke", "confirm", "full", "regrade")]
    [string]$Mode = "smoke",

    [ValidateRange(0, 20)]
    [int]$Repeats = 0,

    [ValidateRange(1, 3)]
    [int]$MaxParallel = 1,

    [string]$CampaignId = "",

    [ValidateSet("single", "saige")]
    [string[]]$Method = @("single", "saige"),

    [string[]]$Task = @(),

    [switch]$Resume,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$scriptPath = Join-Path $PSScriptRoot "run_easy_validation.py"
$arguments = @(
    $scriptPath,
    "--mode", $Mode,
    "--repeats", $Repeats,
    "--max-parallel", $MaxParallel,
    "--method"
)
$arguments += $Method
foreach ($taskGroup in $Task) {
    foreach ($taskName in ($taskGroup -split ",")) {
        $trimmedTask = $taskName.Trim()
        if (-not [string]::IsNullOrWhiteSpace($trimmedTask)) {
            $arguments += @("--task", $trimmedTask)
        }
    }
}
if (-not [string]::IsNullOrWhiteSpace($CampaignId)) {
    $arguments += @("--campaign-id", $CampaignId)
}
if ($Resume) { $arguments += "--resume" }
if ($DryRun) { $arguments += "--dry-run" }

& python @arguments
exit $LASTEXITCODE
