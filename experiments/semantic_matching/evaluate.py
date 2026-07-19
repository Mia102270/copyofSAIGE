import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(REPO_ROOT / "saige"))

from evaluation_matchers import BM25Matcher, TfidfMatcher
from matchers import MatcherResult, get_matcher


DEFAULT_DATASET = SCRIPT_DIR / "data" / "semantic_matching_dev.jsonl"


@dataclass
class RankedCandidate:
    agent_id: str
    score: float
    note: str


def load_jsonl(path: Path) -> List[Dict]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc
    return rows


def build_bm25_samples(example: Dict) -> List[Dict]:
    samples = []
    for candidate in example["candidates"]:
        samples.append(
            {
                "receiver_id": example["id"],
                "receiver_instruction": example["receiver_instruction"],
                "receiver_context": "",
                "publisher_summary": candidate["summary"],
                "publisher_output": "",
                "agent_id": candidate["agent_id"],
            }
        )
    return samples


def build_tfidf_samples(example: Dict) -> List[Dict]:
    samples = []
    for candidate in example["candidates"]:
        samples.append(
            {
                "receiver_instruction": example["receiver_instruction"],
                "receiver_context": "",
                "publisher_summary": candidate["summary"],
                "publisher_output": "",
                "agent_id": candidate["agent_id"],
            }
        )
    return samples


def resolve_matcher(matcher_name: str) -> Tuple[str, str]:
    if matcher_name in {"naive", "naive_jaccard"}:
        return "naive", "naive"
    if matcher_name == "naive_bm25":
        return "naive", "naive_bm25"
    if matcher_name == "naive_tfidf":
        return "naive", "naive_tfidf"
    return matcher_name, matcher_name


def rank_candidates(example: Dict, matcher_name: str) -> List[RankedCandidate]:
    matcher_family, matcher_variant = resolve_matcher(matcher_name)
    if matcher_family == "naive" and matcher_variant == "naive_bm25":
        samples = build_bm25_samples(example)
        matcher = BM25Matcher(
            name="naive_bm25",
            input_config="summary_only",
            high_threshold=1.0,
            medium_threshold=0.0,
            grouped_samples={example["id"]: samples},
        )
        ranked = [
            RankedCandidate(
                agent_id=sample["agent_id"],
                score=matcher.predict(sample)["score"],
                note="",
            )
            for sample in samples
        ]
        ranked.sort(key=lambda item: (-item.score, item.agent_id))
        return ranked

    if matcher_family == "naive" and matcher_variant == "naive_tfidf":
        samples = build_tfidf_samples(example)
        matcher = TfidfMatcher(
            name="naive_tfidf",
            input_config="summary_only",
            high_threshold=1.0,
            medium_threshold=0.0,
            samples=samples,
        )
        ranked = [
            RankedCandidate(
                agent_id=sample["agent_id"],
                score=matcher.predict(sample)["score"],
                note="",
            )
            for sample in samples
        ]
        ranked.sort(key=lambda item: (-item.score, item.agent_id))
        return ranked

    matcher = get_matcher(matcher_variant)
    ranked = []

    for candidate in example["candidates"]:
        result: MatcherResult = matcher(
            example["receiver_instruction"],
            candidate["summary"],
        )
        ranked.append(
            RankedCandidate(
                agent_id=candidate["agent_id"],
                score=result.score,
                note=result.note,
            )
        )

    ranked.sort(key=lambda item: (-item.score, item.agent_id))
    return ranked


def reciprocal_rank(ranked: Sequence[RankedCandidate], positives: set) -> float:
    for index, candidate in enumerate(ranked, start=1):
        if candidate.agent_id in positives:
            return 1.0 / index
    return 0.0


def evaluate_matcher(
    examples: Sequence[Dict],
    matcher_name: str,
    k: int,
    false_positive_threshold: float,
) -> Dict[str, float]:
    top1_hits = 0
    recall_hits = 0
    reciprocal_ranks = []
    false_positive_count = 0
    negative_count = 0
    fallback_notes = set()

    for example in examples:
        positives = set(example["positive_agent_ids"])
        ranked = rank_candidates(example, matcher_name)

        if ranked and ranked[0].agent_id in positives:
            top1_hits += 1

        top_k = ranked[:k]
        if any(candidate.agent_id in positives for candidate in top_k):
            recall_hits += 1

        reciprocal_ranks.append(reciprocal_rank(ranked, positives))

        for candidate in ranked:
            if candidate.note:
                fallback_notes.add(candidate.note)
            if candidate.agent_id not in positives:
                negative_count += 1
                if candidate.score >= false_positive_threshold:
                    false_positive_count += 1

    total = len(examples)
    return {
        "examples": total,
        "top1_acc": top1_hits / total if total else 0.0,
        f"recall@{k}": recall_hits / total if total else 0.0,
        "mrr": sum(reciprocal_ranks) / total if total else 0.0,
        "false_positive_rate": (
            false_positive_count / negative_count if negative_count else 0.0
        ),
        "notes": "; ".join(sorted(fallback_notes)),
    }


def print_table(results: Dict[str, Dict[str, float]], k: int) -> None:
    headers = [
        "matcher",
        "examples",
        "top1_acc",
        f"recall@{k}",
        "mrr",
        "false_positive_rate",
        "notes",
    ]
    widths = {header: len(header) for header in headers}

    rows = []
    for matcher_name, metrics in results.items():
        row = {
            "matcher": matcher_name,
            "examples": str(metrics["examples"]),
            "top1_acc": f"{metrics['top1_acc']:.3f}",
            f"recall@{k}": f"{metrics[f'recall@{k}']:.3f}",
            "mrr": f"{metrics['mrr']:.3f}",
            "false_positive_rate": f"{metrics['false_positive_rate']:.3f}",
            "notes": str(metrics["notes"]),
        }
        rows.append(row)
        for header, value in row.items():
            widths[header] = max(widths[header], len(value))

    print("  ".join(header.ljust(widths[header]) for header in headers))
    print("  ".join("-" * widths[header] for header in headers))
    for row in rows:
        print("  ".join(row[header].ljust(widths[header]) for header in headers))


def print_misses(examples: Sequence[Dict], matcher_names: Sequence[str]) -> None:
    print("\nTop-1 misses")
    print("------------")
    has_miss = False

    for matcher_name in matcher_names:
        matcher_has_miss = False
        for example in examples:
            ranked = rank_candidates(example, matcher_name)
            positives = set(example["positive_agent_ids"])
            if ranked and ranked[0].agent_id not in positives:
                if not matcher_has_miss:
                    print(f"\n[{matcher_name}]")
                    matcher_has_miss = True
                has_miss = True
                ranked_text = ", ".join(
                    f"{candidate.agent_id}:{candidate.score:.3f}" for candidate in ranked
                )
                print(
                    f"- {example['id']} positives={sorted(positives)} "
                    f"ranked=[{ranked_text}]"
                )

    if not has_miss:
        print("No Top-1 misses.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate semantic matching rankers.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--matchers", nargs="+", default=["naive", "small_model"])
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--false-positive-threshold", type=float, default=0.5)
    parser.add_argument("--show-misses", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    examples = load_jsonl(args.dataset)
    results = {}

    for matcher_name in args.matchers:
        try:
            results[matcher_name] = evaluate_matcher(
                examples=examples,
                matcher_name=matcher_name,
                k=args.k,
                false_positive_threshold=args.false_positive_threshold,
            )
        except NotImplementedError as exc:
            print(f"Skipping {matcher_name}: {exc}")

    print_table(results, args.k)
    if args.show_misses:
        print_misses(examples, list(results.keys()))


if __name__ == "__main__":
    main()
