# Environment Record

## Current Protocol

- Benchmark: NL2Repo-Bench
- Benchmark checkout: `E:/SAIGE/NL2RepoBench-official`
- Benchmark commit: `781a1da1ee41fb8edb0bed22f586d69111610edf`
- Task under test: `pyperclip`
- Backbone model: DeepSeek-V4-Pro
- Model adapter: CC Switch routing proxy
- Model route: `http://127.0.0.1:15721/v1`
- Codex CLI: `0.150.0-alpha.8`
- Codex executable:
  `C:/Users/Asus/AppData/Local/OpenAI/Codex/bin/d5f4c71927a04589/codex.exe`
- Prompt version: `v3`
- SAIGE recursion depth: `1`
- SAIGE skills:
  - `progressive-task-decomposition`
  - `progressive-message-fetching`

## Active Homes

- Single: `E:/SAIGE/nl2repo-runs/codex-homes/single`
- SAIGE: `E:/SAIGE/nl2repo-runs/codex-homes/saige`

Both homes are clean and pass the elevated Windows sandbox helper check for
the real user `Asus`.

## Evaluation

- Selected image:
  `ghcr.io/multimodal-art-projection/nl2repobench/pyperclip:1.0`
- Image digest:
  `sha256:a3cac678d154fc68b673495484f834c92daa4aa3db42e0008264a49c3f7d2769`
- Install command: `pip install -e .`
- Test command: `pytest --continue-on-collection-errors tests`

Never write credentials or API keys in this file.
