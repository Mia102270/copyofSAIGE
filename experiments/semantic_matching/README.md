# Semantic Matching Offline Evaluation

This experiment evaluates whether a receiver agent can rank visible agent outputs by usefulness before runtime integration.

## Goal

Given:

- `receiver_instruction`: what the current agent needs.
- `candidates`: summaries from visible agents.
- `positive_agent_ids`: candidates that should be useful.

Evaluate whether each matcher ranks useful candidates near the top.

## Run

From the repository root:

```powershell
python .\experiments\semantic_matching\evaluate.py
```

Optional:

```powershell
python .\experiments\semantic_matching\evaluate.py --matchers naive small_model --k 3
```

## Matchers

- `naive`: token-overlap Jaccard score.
- `small_model`: uses `sentence-transformers/all-MiniLM-L6-v2` if installed. If not installed, it falls back to `naive` and prints a note.
- `opd_model`: placeholder for a future OPD-trained model.

## Metrics

- `top1_acc`: whether the top-ranked candidate is positive.
- `recall@k`: whether any positive candidate appears in the top K.
- `mrr`: mean reciprocal rank of the first positive candidate.
- `false_positive_rate`: fraction of non-positive candidates whose score is above the threshold.

## Next Integration Step

After the offline ranking quality is acceptable, integrate the chosen matcher into `Orchestrator._build_root_message()` so visible agents are shown with `matching_score`.
