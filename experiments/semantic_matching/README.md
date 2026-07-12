# Semantic Matching Offline Evaluation

This experiment evaluates offline whether a receiver agent can rank visible agent summaries by usefulness before integrating semantic matching into runtime orchestration.

## Goal

Each example contains:

- `receiver_instruction`: the current agent's information need
- `candidates`: summaries from visible agents
- `positive_agent_ids`: candidates that should be considered useful

The evaluation checks whether a matcher can assign higher scores to useful candidates and rank them near the top.

## Dataset

The default dataset is:

- `experiments/semantic_matching/data/semantic_matching_dev.jsonl`

It uses JSONL format, where each line is one evaluation example with:

- `id`
- `receiver_instruction`
- `candidates`
  - `agent_id`
  - `summary`
- `positive_agent_ids`

## Matchers

### Naive lexical family

These methods do not use a learned semantic model.

- `naive` / `naive_jaccard`
  - Token-overlap Jaccard score.
  - Implemented in `experiments/semantic_matching/matchers.py`.

- `naive_tfidf`
  - TF-IDF cosine similarity over the current example's candidate summaries.
  - Reuses `TfidfMatcher` from `saige/evaluation_matchers.py`.

- `naive_bm25`
  - BM25 lexical ranking over the current example's candidate summaries.
  - Reuses `BM25Matcher` from `saige/evaluation_matchers.py`.

For `naive_tfidf` and `naive_bm25`, the script builds per-example candidate statistics before scoring, so the ranking is computed relative to the current candidate set rather than by an independent pairwise scorer.

### Embedding model

- `small_model`
  - Uses `sentence-transformers/all-MiniLM-L6-v2` if available.
  - If `sentence-transformers` is not installed, it falls back to `naive` and reports that fallback in the output notes.

### Placeholder

- `opd_model`
  - Reserved for a future OPD-trained matcher.
  - Currently raises `NotImplementedError`.

## Metrics

The script reports:

- `top1_acc`: whether the top-ranked candidate is positive
- `recall@k`: whether at least one positive candidate appears in the top K
- `mrr`: mean reciprocal rank of the first positive candidate
- `false_positive_rate`: fraction of non-positive candidates whose score is above the configured threshold
- `notes`: fallback or matcher-specific notes

## Run

From the repository root:

```powershell
python .\experiments\semantic_matching\evaluate.py
```

This uses the default matcher list from the script:

- `naive`
- `small_model`

To compare all current lexical baselines and the embedding baseline:

```powershell
python .\experiments\semantic_matching\evaluate.py --matchers naive_jaccard naive_tfidf naive_bm25 small_model --k 3
```

To run a single matcher:

```powershell
python .\experiments\semantic_matching\evaluate.py --matchers naive_tfidf
```

To print Top-1 failure cases for error analysis:

```powershell
python .\experiments\semantic_matching\evaluate.py --matchers naive_jaccard naive_tfidf naive_bm25 small_model --show-misses
```

## Output behavior

The script prints a summary table to stdout with one row per matcher. When `--show-misses` is enabled, it also prints examples where the top-ranked candidate is not a positive one.

## Current code path

Main entrypoint:

- `experiments/semantic_matching/evaluate.py`

Key behaviors:

- `load_jsonl(...)` loads the dataset
- `rank_candidates(...)` handles matcher-specific ranking
- `naive_tfidf` and `naive_bm25` are adapted into per-example sample sets before scoring
- `evaluate_matcher(...)` computes ranking metrics
- `print_misses(...)` prints Top-1 error cases

Simple pairwise matchers are defined in:

- `experiments/semantic_matching/matchers.py`

Reusable lexical ranking implementations are imported from:

- `saige/evaluation_matchers.py`

## Interpretation

This experiment is intended as a lightweight offline screening step. A matcher that performs well here is a better candidate for runtime integration, where semantic matching can be used to decide which visible agent outputs should be surfaced to the current agent.

## Next step

Once offline ranking quality is good enough, the selected matcher can be integrated into runtime message construction so visible agent outputs are annotated or filtered using semantic matching scores.
