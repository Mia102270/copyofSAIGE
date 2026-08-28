# Gate D SAIGE v4 - 2026-08-29

## Run

- Task: `pyperclip`
- Difficulty: Easy
- Method: SAIGE
- Prompt version: `v3`
- Codex CLI: `0.150.0-alpha.8`
- Model: `deepseek-v4-pro`, reasoning effort `medium`
- Launch surface: command-line diagnostic, not VS Code integrated terminal
- Generation controller: `IdleStopSeconds=120`
- Benchmark commit: `781a1da1ee41fb8edb0bed22f586d69111610edf`
- SAIGE commit: `217cbd850d256f7ce3f5d733ae34ff4142479a66`

## Generation

- Actual task agents: 1 root agent
- Spawned sub-agents: 0
- Self-tests: `23 passed`
- Controller result: early stop after test activity became idle
- Stop reason: `workspace-idle-after-tests`
- Duration: `746.468` seconds
- Timeout: no

## Official Result

- Install: exit `0`
- Collected: `92`
- Passed: `2`
- Failed: `0`
- Skipped: `90`
- Official score: `2/2`

## Metrics

- Input tokens: `2,384,082`
- Cached input tokens: `2,340,224`
- Output tokens: `42,854`
- Total tokens: `2,426,936`

## Evidence

- Committed artifact:
  `artifacts/pyperclip/saige/generated-repo/`
- Curated result files:
  `results/pyperclip-saige-v4/official-test.log`
  `results/pyperclip-saige-v4/result.json`
- Workspace: `E:/SAIGE/nl2repo-runs/gate-d/pyperclip/20260829-saige-v4-run/workspace`
- Official test log: `E:/SAIGE/nl2repo-runs/gate-d/pyperclip/20260829-saige-v4-run/grading/official-test.log`
- Root rollout: `E:/SAIGE/nl2repo-runs/codex-homes/saige/sessions/2026/08/29/rollout-2026-08-29T01-12-53-01a0495c-3108-7183-8c46-4d43b4d3a0cb.jsonl`
- Metadata: `E:/SAIGE/nl2repo-runs/gate-d/pyperclip/20260829-saige-v4-run/metadata.json`
