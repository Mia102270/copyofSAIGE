# Single Agent vs SAIGE Comparison

## Experimental Setup

- Model: DeepSeek-V4-Pro
- Codex CLI: 0.150.0-alpha.8
- Prompt version: v3
- Generation timeout: 900 seconds
- Idle-stop window after self-tests: 120 seconds

Each method ran once in a fresh workspace for each task.

## Results

### Easy Task: pyperclip

| Method | Official score | Passed | Total | Duration | Tokens | Agents |
|---|---|---:|---:|---:|---:|---:|
| Single | 2/2 | 2 | 2 | 819.4 s | 1,626,413 | 1 |
| SAIGE | 2/2 | 2 | 2 | 746.5 s | 2,426,936 | 1 |

### Medium Task: icecream

| Method | Official score | Passed | Total | Duration | Tokens | Agents |
|---|---|---:|---:|---:|---:|---:|
| Single | 20/40 | 20 | 40 | 900.2 s | 3,657,617 | 1 |
| SAIGE | 5/40 | 5 | 40 | 854.5 s | 2,738,002 | 1 |

Both methods created no sub-agents in any of these runs.

## Main Observations

- The Easy task is saturated: both methods achieve 2/2.
- On the Easy task, SAIGE does not create sub-agents and uses more total tokens than Single.
- On the Medium task, Single achieves a higher pass rate than SAIGE.
- The Medium failures are concentrated in IceCream source-context extraction and output formatting, not installation or environment setup.
- These results do not support a multi-agent performance benefit on the two tested tasks.

## Limitation

Only one run per cell was performed. Additional tasks and repeated runs are required before drawing general conclusions about SAIGE.