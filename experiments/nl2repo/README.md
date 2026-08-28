# NL2Repo-Bench Experiments

This directory contains the reproducible, sanitized artifacts for evaluating
Single Agent and SAIGE on NL2Repo-Bench with DeepSeek-V4-Pro.

Raw generated workspaces, unfiltered Codex rollouts, Docker data, credentials,
and the upstream NL2RepoBench checkout do not belong in this repository. They
are kept outside the repository under `E:/SAIGE/nl2repo-runs` and
`E:/SAIGE/NL2RepoBench-official`.

## Initial comparison

| Method | Skills | Maximum recursive depth |
|---|---|---:|
| Single Agent | None | 0 |
| SAIGE | `progressive-task-decomposition`, `progressive-message-fetching` | 1 |

Both methods must use the same task specification, model, timeout, tool
permissions, and official evaluator. Each method starts from a separate empty
workspace and a fresh Codex session.

## Layout

- `configs/`: frozen, secret-free environment and version records.
- `prompts/`: versioned prompt templates for each method.
- `scripts/`: adapters and metric/rollout collection utilities.
- `manifests/`: task selection and run-status tables.
- `results/`: normalized metrics, test output, and trajectory analysis.
- `artifacts/`: generated repositories selected for team archival.

## Evaluation integrity

During generation, the agent receives only the natural-language task
specification and an empty workspace. Do not expose the target source
repository or official tests. Run the official evaluator only after generation
has terminated and the workspace has been frozen.

Do not commit API keys, CC Switch credentials, `.env` files, unfiltered rollout
JSONL, virtual environments, caches, Docker layers, or upstream hidden tests.

## Current protocol

- Benchmark: official `NL2RepoBench` checkout.
- Task under test: `pyperclip`, Easy.
- Backbone model: DeepSeek-V4-Pro.
- Codex CLI: `0.150.0-alpha.8`.
- Prompt version: `v3`.
- SAIGE recursion depth: `1`.
- SAIGE skills: `progressive-task-decomposition`,
  `progressive-message-fetching`.

The current SAIGE `pyperclip` result and evidence are recorded in
`results/gate-d-2026-08-29-saige-v4.md` and `results/summary.csv`.
