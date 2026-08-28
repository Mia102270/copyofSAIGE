# NL2RepoBench Experiments

This package contains the curated experiment configuration, prompts, scripts,
results, and selected generated repositories for evaluating Codex-based
methods on NL2RepoBench.

The evaluated task is `pyperclip`, an Easy NL2RepoBench repository-generation
task. The generated repository is scored with the official `pytest` command
provided by the benchmark.

## Evaluated Methods

| Method | SAIGE skills | Maximum recursive depth |
|---|---|---:|
| Single Agent | None | 0 |
| SAIGE | `progressive-task-decomposition`, `progressive-message-fetching` | 1 |

Both methods start from an empty workspace and receive the same
natural-language task specification. Generated workspaces and Codex trajectories
are kept outside this repository; only normalized results and approved
generated repositories are committed here.

## Layout

- `configs/`: benchmark versions, model adapter notes, and frozen Codex profiles
- `prompts/`: versioned prompt templates for Single Agent and SAIGE
- `scripts/`: task catalog and Codex generation runner
- `manifests/`: benchmark task inventory
- `results/`: normalized results and official test logs
- `artifacts/`: generated repositories selected for archival

## Current Result

The current SAIGE run achieves an official score of `2/2` on `pyperclip`.

- Prompt version: `v3`
- Self-tests: `23 passed`
- Official tests: `2 passed`, `90 skipped`
- Result document:
  `results/pyperclip-saige-2026-08-29.md`
- Generated repository:
  `artifacts/pyperclip/saige/generated-repo/`

Raw model trajectories, Docker layers, credentials, and official hidden tests
are intentionally not included in this repository.
