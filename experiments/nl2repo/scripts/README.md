# Experiment Scripts

- `catalog_tasks.py`

  Validates the NL2RepoBench task metadata and writes the task inventory used
  by the experiment manifest.

- `run_codex_task.ps1`

  Renders a frozen prompt, starts an isolated Codex session, captures JSONL
  and stderr, supports an optional generation timeout, and supports an
  optional idle-stop after self-tests. Generation is unlimited by default,
  matching NL2RepoBench's long-horizon task design.

  Set `-MaxDurationSeconds` to a positive number only when a particular
  experiment explicitly defines a wall-clock budget. The default value `0`
  disables the wall-clock limit. Reaching a configured limit is an experimental
  budget outcome rather than
  a runner failure: the process is stopped, `runner.json` records
  `timed_out: true` and `stop_reason: max-duration`, and the generated
  workspace remains available for benchmark evaluation. Unexpected Codex exits
  still fail the runner.

  Relevant options:

  - `-Method single|saige`
  - `-CodexHome <directory>`
  - `-Workspace <directory>`
  - `-PromptTemplate <file>`
  - `-TaskSpecification <file>`
  - `-OutputDirectory <directory>`
  - `-CodexExecutable <file>`
  - `-MaxDurationSeconds <seconds>` (`0` means unlimited and is the default)
  - `-IdleStopSeconds <seconds>`
  - `-TaskCompleteGraceSeconds <seconds>` (defaults to `30`; after Codex emits
    `turn.completed`, allows natural shutdown before cleaning up a hung process)
  - `-AllowNonVSCodeTerminal`
  - `-SandboxMode workspace-write|danger-full-access` (defaults to
    `workspace-write`; use `danger-full-access` only in an externally isolated
    workspace when the Windows restricted-token sandbox cannot initialize)

The runner writes `prompt.md`, `codex-events.jsonl`, `codex-stderr.txt`, and
`runner.json` into the output directory.

- `batch_run.py`

  Loads the official `test_files/task_difficulty.csv` manifest and runs selected
  Single/SAIGE pairs through the frozen PowerShell runner. The default scope is
  all 26 Easy tasks (52 runs). Medium and Hard tasks are only selected when
  explicitly passed with `--difficulty`. Task pairs are the unit of
  concurrency, so the two methods for one task do not run simultaneously. It
  defaults to unlimited generation time and reproduces the benchmark's official
  Docker overlay and per-task test commands without modifying the generated
  workspace. Official commands run inside a fresh
  `venv --system-site-packages` environment so stale editable installs in the
  base image cannot corrupt `pip install -e .`. It writes a result after every
  run and incrementally updates the batch summary.

  Grading records `grading_stage`, `score_valid`,
  `infrastructure_failure`, and separate build/test attempt logs. Stages
  distinguish Docker build, environment setup, repository install, pytest
  collection, functional tests, and a passing run. Transient Docker daemon
  errors receive one retry by default. Configure this with
  `--grade-retries 0..3`; use `--grade-isolation none` only to reproduce the
  previous unisolated container behavior.

  Preview the complete plan without starting Codex or Docker:

  ```powershell
  python batch_run.py `
    --workspace-root E:\SAIGE\nl2repo-runs\full-easy `
    --benchmark-root E:\SAIGE\NL2RepoBench-official `
    --codex-home-root E:\SAIGE\nl2repo-runs\codex-homes `
    --codex-executable E:\SAIGE\nl2repo-runs\codex-bin\codex-0.150.0-alpha.8.exe `
    --dry-run
  ```

  Run the complete Easy experiment with two task pairs active:

  ```powershell
  python batch_run.py `
    --workspace-root E:\SAIGE\nl2repo-runs\full-easy `
    --benchmark-root E:\SAIGE\NL2RepoBench-official `
    --codex-home-root E:\SAIGE\nl2repo-runs\codex-homes `
    --codex-executable E:\SAIGE\nl2repo-runs\codex-bin\codex-0.150.0-alpha.8.exe `
    --run-id main-v1 --max-parallel 2
  ```

  Add `--resume` with the same run ID to skip runs that already have a
  `batch-result.json`. Use repeated `--task NAME` options for a pilot or a
  targeted rerun; `--method single` or `--method saige` restricts the method.
  Use `--grade-only` with the same run ID to rerun official Docker evaluation
  for existing workspaces without making another model request. Previous
  grading logs and `batch-result.json` are copied to
  `run/grading-history/<timestamp>/` before replacement.

  On Windows the batch runner avoids the Microsoft Store PowerShell executable,
  which crashed during the `easy-v1` run. It auto-selects Codex's bundled
  PowerShell 7.6.4. To pin it explicitly, add:

  ```powershell
  --powershell-executable C:\Users\Asus\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\powershell\pwsh.exe
  ```

  During `--resume`, a non-empty run without `batch-result.json` is never
  overwritten. It is renamed to
  `<run-id>-<method>.incomplete-YYYYMMDD-HHMMSS`, receives an
  `INCOMPLETE_RUN.json` marker, and the retry starts in a fresh workspace.
  The batch summary is rebuilt atomically from all completed result files after
  every run, so a later host crash does not omit the last completed method.

- `patch_multi_agent_catalog.py`

  Patches CC Switch's generated `deepseek-v4-pro` catalog entry with
  `multi_agent_version: v1`, which is required for Codex CLI to register the
  native `multi_agent_v1` namespace. `batch_run.py` applies it immediately
  before launching paired experiments because switching providers may regenerate
  the catalog.

- `run_easy_validation.py` / `run_easy_validation.ps1`

  Runs representative repeated Easy comparisons after a SAIGE change. Single
  remains frozen and is rerun only as the paired control. Profiles are selected
  by behavior class rather than customized prompts:

  - `smoke`: three tasks, one repeat by default;
  - `confirm`: six tasks, three repeats by default;
  - `full`: all 26 Easy tasks and both methods, producing 52 fresh runs;
  - `regrade`: regrades existing `easy-v1` workspaces without model calls.

  Preview without starting Codex or Docker:

  ```powershell
  .\run_easy_validation.ps1 -Mode smoke -DryRun
  ```

  Run the initial smoke campaign:

  ```powershell
  .\run_easy_validation.ps1 `
    -Mode smoke `
    -CampaignId saige-v6-smoke `
    -MaxParallel 1
  ```

  After the smoke is healthy, run three paired repetitions:

  ```powershell
  .\run_easy_validation.ps1 `
    -Mode confirm `
    -CampaignId saige-v6-confirm `
    -Repeats 3 `
    -MaxParallel 1
  ```

  After the staged checks are healthy, generate and grade the complete 52-run
  Easy comparison in a fresh campaign:

  ```powershell
  .\run_easy_validation.ps1 `
    -Mode full `
    -CampaignId saige-v6-full `
    -MaxParallel 1
  ```

  `full` leaves the task filter empty when invoking `batch_run.py`, which means
  all 26 Easy tasks are selected. The default methods remain `single saige`, so
  exactly 52 repositories are freshly generated and officially graded. Use a
  new campaign ID for a new experiment; add `-Resume` only to continue that same
  campaign after interruption.

  Resume with the same campaign ID by adding `-Resume`. The orchestrator writes
  `<campaign>-campaign-summary.json` with score validity, infrastructure
  failures, macro/micro pass rates, paired deltas, duration, spawn count, SAIGE
  treatment validity, integration-gate counts, and artifact/clean-install gate
  counts.

  On Windows, `run_easy_validation.cmd` is the execution-policy-independent
  entry point. Prefer it when PowerShell rejects unsigned `.ps1` files. It
  invokes the same Python orchestrator and forwards every argument unchanged:

  ```powershell
  .\run_easy_validation.cmd --mode smoke --dry-run
  .\run_easy_validation.cmd --mode confirm --campaign-id saige-v7-confirm --repeats 3
  ```

  Validate P0 against all existing Easy workspaces without consuming model
  quota:

  ```powershell
  .\run_easy_validation.ps1 -Mode regrade -MaxParallel 1
  ```
