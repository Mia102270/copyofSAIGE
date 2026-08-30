# pyperclip SAIGE Result

## Experiment

- Task: `pyperclip`
- Method: SAIGE
- Prompt version: `v3`
- Codex CLI: `0.150.0-alpha.8`
- Model: DeepSeek-V4-Pro
- Generation timeout: 900 seconds
- Idle-stop window after self-tests: 120 seconds

## Generation

- Actual task agents: 1
- Sub-agents: 0
- Self-tests: `23 passed`
- Duration: `746.468` seconds
- Timeout: no

## Official Evaluation

- Installation: success
- Collected tests: `92`
- Passed: `2`
- Failed: `0`
- Skipped: `90`
- Official score: `2/2`

The skipped tests are platform- and tool-specific tests that do not apply to
the official Linux evaluation environment.

## Metrics

- Input tokens: `2,384,082`
- Cached input tokens: `2,340,224`
- Output tokens: `42,854`
- Total tokens: `2,426,936`

## Repository Artifacts

- Generated repository:
  `../artifacts/pyperclip/saige/generated-repo/`
- Official test log:
  `pyperclip-saige/official-test.log`
- Machine-readable result:
  `pyperclip-saige/result.json`
- Normalized summary:
  `summary.csv`

The raw Codex trajectory is kept outside this repository and is not included
in the committed artifact.
