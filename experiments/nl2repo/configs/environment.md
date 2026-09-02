# Evaluation Environment

## Benchmark

- Name: NL2RepoBench
- Source:
  <https://github.com/multimodal-art-projection/NL2RepoBench>
- Commit:
  `781a1da1ee41fb8edb0bed22f586d69111610edf`
- Evaluated task: `pyperclip`

## Model and CLI

- Model: DeepSeek-V4-Pro
- Model adapter: CC Switch routing proxy
- Codex wire API: Responses (CC Switch routes the upstream provider through a
  Chat Completions-compatible model configuration)
- Codex CLI: `0.150.0-alpha.8`
- SAIGE recursive depth: `1`
- SAIGE skills:
  - `progressive-task-decomposition`
  - `progressive-message-fetching`

The frozen Codex profiles are available in this directory. They assume a local
CC Switch adapter at `http://127.0.0.1:15721/v1`; adapt the route and model
catalog path when running in another environment.

NL2RepoBench is a long-horizon benchmark and the frozen upstream configuration
does not prescribe a task wall-clock limit. The local Codex runner therefore
defaults to unlimited generation time (`-MaxDurationSeconds 0`). A positive
limit may be supplied only for an experiment that explicitly defines one; the
same policy must be used for Single and SAIGE within a comparison.

## Evaluation

- Image:
  `ghcr.io/multimodal-art-projection/nl2repobench/pyperclip:1.0`
- Image digest:
  `sha256:a3cac678d154fc68b673495484f834c92daa4aa3db42e0008264a49c3f7d2769`
- Install command: `pip install -e .`
- Test command: `pytest --continue-on-collection-errors tests`
