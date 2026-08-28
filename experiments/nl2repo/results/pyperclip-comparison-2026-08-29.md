# pyperclip Single Agent vs SAIGE

## Experimental Setup

- Task: `pyperclip`
- Model: DeepSeek-V4-Pro
- Codex CLI: `0.150.0-alpha.8`
- Prompt version: `v3`
- Generation timeout: 900 seconds
- Idle-stop window after self-tests: 120 seconds

Each method ran once in a fresh workspace.

## Results

| Method | Official score | Passed | Total | Duration | Tokens | Agents |
|---|---|---:|---:|---:|---:|---:|
| Single | 2/2 | 2 | 2 | 819.4 s | 1,626,413 | 1 |
| SAIGE | 2/2 | 2 | 2 | 746.5 s | 2,426,936 | 1 |

Both methods created no sub-agents.

## Observations

The Easy task is saturated: both methods achieve the full official score.
On this task, SAIGE uses more total tokens than Single without creating
sub-agents, so the current run does not demonstrate a multi-agent efficiency
or correctness benefit.
