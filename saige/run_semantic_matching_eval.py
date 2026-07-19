import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from evaluation_matchers import LABEL_ID_TO_NAME, LABEL_TO_ROUTE, build_matcher, predict_with_timing
from evaluation_metrics import (
    compute_classification_metrics,
    compute_cost_metrics,
    compute_ranking_metrics,
    compute_routing_metrics,
)


def load_dataset(dataset_path: Path) -> Dict[str, Any]:
    with dataset_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def flatten_dataset(dataset: Dict[str, Any]) -> List[Dict[str, Any]]:
    samples = []
    for group in dataset["receiver_groups"]:
        for publisher in group["publishers"]:
            label_id = publisher["label"]
            label_name = LABEL_ID_TO_NAME[label_id]
            samples.append(
                {
                    "sample_id": f"{group['receiver_id']}__{publisher['publisher_id']}",
                    "receiver_id": group["receiver_id"],
                    "task_type": group.get("task_type"),
                    "receiver_instruction": group["receiver_instruction"],
                    "receiver_context": group.get("receiver_context", ""),
                    "publisher_id": publisher["publisher_id"],
                    "publisher_domain": publisher.get("publisher_domain"),
                    "publisher_summary": publisher["publisher_summary"],
                    "publisher_output": publisher.get("publisher_output", ""),
                    "gold_label_id": label_id,
                    "gold_label": label_name,
                    "gold_route": LABEL_TO_ROUTE[label_name],
                    "rationale": publisher.get("rationale"),
                }
            )
    return samples


def ensure_output_dir(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_prediction_record(sample: Dict[str, Any], prediction: Dict[str, Any], matcher_name: str) -> Dict[str, Any]:
    return {
        "sample_id": sample["sample_id"],
        "receiver_id": sample["receiver_id"],
        "publisher_id": sample["publisher_id"],
        "task_type": sample.get("task_type"),
        "matcher_name": matcher_name,
        "score": prediction["score"],
        "predicted_label": prediction["label"],
        "predicted_label_id": prediction["label_id"],
        "predicted_route": prediction["route"],
        "gold_label": sample["gold_label"],
        "gold_label_id": sample["gold_label_id"],
        "gold_route": sample["gold_route"],
        "latency_ms": prediction["latency_ms"],
        "token_cost": prediction.get("metadata", {}).get("token_cost", 0.0),
        "reason": prediction.get("reason"),
        "metadata": prediction.get("metadata", {}),
        "receiver_instruction": sample["receiver_instruction"],
        "receiver_context": sample["receiver_context"],
        "publisher_domain": sample["publisher_domain"],
        "publisher_summary": sample["publisher_summary"],
        "publisher_output": sample["publisher_output"],
        "rationale": sample.get("rationale"),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run offline semantic matching evaluation.")
    parser.add_argument("--dataset", required=True, help="Path to semantic matching dataset JSON file")
    parser.add_argument("--matcher", required=True, choices=["jaccard", "tfidf", "bm25", "embedding", "llm_stub"])
    parser.add_argument("--model-name", default=None, help="Optional model name for embedding or LLM stub matcher")
    parser.add_argument("--input-config", default="summary_only", choices=["summary_only", "summary_output"])
    parser.add_argument("--high-threshold", type=float, default=0.75)
    parser.add_argument("--medium-threshold", type=float, default=0.4)
    parser.add_argument("--output-dir", required=True, help="Directory to write predictions and metrics")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    dataset_path = Path(args.dataset)
    output_dir = Path(args.output_dir)

    ensure_output_dir(output_dir)

    dataset = load_dataset(dataset_path)
    samples = flatten_dataset(dataset)

    matcher = build_matcher(
        matcher_type=args.matcher,
        input_config=args.input_config,
        high_threshold=args.high_threshold,
        medium_threshold=args.medium_threshold,
        samples=samples,
        model_name=args.model_name,
    )

    predictions = []
    for sample in samples:
        prediction = predict_with_timing(matcher, sample)
        predictions.append(build_prediction_record(sample, prediction, matcher.name))

    classification = compute_classification_metrics(predictions)
    ranking = compute_ranking_metrics(predictions)
    routing = compute_routing_metrics(predictions)
    cost = compute_cost_metrics(predictions)

    metrics = {
        "dataset_name": dataset.get("dataset_name"),
        "matcher_name": matcher.name,
        "matcher_type": args.matcher,
        "model_name": args.model_name,
        "input_config": args.input_config,
        "num_samples": len(predictions),
        "num_receiver_groups": len(dataset.get("receiver_groups", [])),
        "classification": classification,
        "ranking": ranking,
        "routing": routing,
        "cost": cost,
    }

    errors = [
        item for item in predictions if item["predicted_label_id"] != item["gold_label_id"]
    ]

    write_json(output_dir / "metrics.json", metrics)
    write_jsonl(output_dir / "predictions.jsonl", predictions)
    write_jsonl(output_dir / "errors.jsonl", errors)

    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
