# Experiment Scripts

- `catalog_tasks.py`

  Validates the NL2RepoBench task metadata and writes the task inventory used
  by the experiment manifest.

- `run_codex_task.ps1`

  Renders a frozen prompt, starts an isolated Codex session, captures JSONL
  and stderr, enforces the generation timeout, and supports an optional
  idle-stop after self-tests.

  Relevant options:

  - `-Method single|saige`
  - `-CodexHome <directory>`
  - `-Workspace <directory>`
  - `-PromptTemplate <file>`
  - `-TaskSpecification <file>`
  - `-OutputDirectory <directory>`
  - `-CodexExecutable <file>`
  - `-MaxDurationSeconds <seconds>`
  - `-IdleStopSeconds <seconds>`
  - `-AllowNonVSCodeTerminal`

The runner writes `prompt.md`, `codex-events.jsonl`, `codex-stderr.txt`, and
`runner.json` into the output directory.
