from collections import Counter, defaultdict
from typing import Any, Dict, List


LABEL_IDS = [0, 1, 2]


def compute_confusion_matrix(gold: List[int], pred: List[int]) -> Dict[str, Dict[str, int]]:
    matrix = {str(label): {str(other): 0 for other in LABEL_IDS} for label in LABEL_IDS}
    for gold_label, pred_label in zip(gold, pred):
        matrix[str(gold_label)][str(pred_label)] += 1
    return matrix


def compute_accuracy(gold: List[int], pred: List[int]) -> float:
    if not gold:
        return 0.0
    correct = sum(1 for gold_label, pred_label in zip(gold, pred) if gold_label == pred_label)
    return correct / len(gold)


def compute_macro_f1(gold: List[int], pred: List[int]) -> float:
    if not gold:
        return 0.0
    f1_scores = []
    for label in LABEL_IDS:
        tp = sum(1 for g, p in zip(gold, pred) if g == label and p == label)
        fp = sum(1 for g, p in zip(gold, pred) if g != label and p == label)
        fn = sum(1 for g, p in zip(gold, pred) if g == label and p != label)
        if tp == 0 and fp == 0 and fn == 0:
            f1_scores.append(0.0)
            continue
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        f1_scores.append(f1)
    return sum(f1_scores) / len(f1_scores)


def compute_weighted_f1(gold: List[int], pred: List[int]) -> float:
    if not gold:
        return 0.0
    label_counts = Counter(gold)
    weighted_sum = 0.0
    total = len(gold)
    for label in LABEL_IDS:
        tp = sum(1 for g, p in zip(gold, pred) if g == label and p == label)
        fp = sum(1 for g, p in zip(gold, pred) if g != label and p == label)
        fn = sum(1 for g, p in zip(gold, pred) if g == label and p != label)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        weighted_sum += f1 * label_counts.get(label, 0)
    return weighted_sum / total if total else 0.0


def dcg(relevances: List[int], k: int) -> float:
    score = 0.0
    for index, rel in enumerate(relevances[:k], start=1):
        score += (2**rel - 1) / (index.bit_length() if index == 1 else 0)
    return score


def dcg_at_k(relevances: List[int], k: int) -> float:
    score = 0.0
    for idx, rel in enumerate(relevances[:k]):
        denominator = 1.0 if idx == 0 else __import__("math").log2(idx + 2)
        score += (2**rel - 1) / denominator
    return score


def ndcg_at_k(relevances: List[int], k: int) -> float:
    actual = dcg_at_k(relevances, k)
    ideal = dcg_at_k(sorted(relevances, reverse=True), k)
    return actual / ideal if ideal > 0 else 0.0


def reciprocal_rank(relevances: List[int]) -> float:
    for idx, rel in enumerate(relevances, start=1):
        if rel > 0:
            return 1.0 / idx
    return 0.0


def precision_at_1(relevances: List[int]) -> float:
    if not relevances:
        return 0.0
    return 1.0 if relevances[0] > 0 else 0.0


def recall_at_k(relevances: List[int], k: int) -> float:
    relevant_total = sum(1 for rel in relevances if rel > 0)
    if relevant_total == 0:
        return 0.0
    retrieved_relevant = sum(1 for rel in relevances[:k] if rel > 0)
    return retrieved_relevant / relevant_total


def compute_classification_metrics(predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
    gold = [item["gold_label_id"] for item in predictions]
    pred = [item["predicted_label_id"] for item in predictions]
    return {
        "accuracy": compute_accuracy(gold, pred),
        "macro_f1": compute_macro_f1(gold, pred),
        "weighted_f1": compute_weighted_f1(gold, pred),
        "confusion_matrix": compute_confusion_matrix(gold, pred),
    }


def compute_ranking_metrics(predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
    grouped = defaultdict(list)
    for item in predictions:
        grouped[item["receiver_id"]].append(item)

    ndcg3 = []
    ndcg5 = []
    mrr = []
    p1 = []
    r3 = []

    for items in grouped.values():
        ranked = sorted(items, key=lambda x: x["score"], reverse=True)
        relevances = [item["gold_label_id"] for item in ranked]
        ndcg3.append(ndcg_at_k(relevances, 3))
        ndcg5.append(ndcg_at_k(relevances, 5))
        mrr.append(reciprocal_rank(relevances))
        p1.append(precision_at_1(relevances))
        r3.append(recall_at_k(relevances, 3))

    def average(values: List[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    return {
        "ndcg@3": average(ndcg3),
        "ndcg@5": average(ndcg5),
        "mrr": average(mrr),
        "precision@1": average(p1),
        "recall@3": average(r3),
    }


def compute_routing_metrics(predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(predictions)
    route_accuracy = sum(1 for item in predictions if item["predicted_route"] == item["gold_route"]) / total if total else 0.0

    route_precisions = {}
    for route in ["full", "summary", "ignore"]:
        predicted_route_items = [item for item in predictions if item["predicted_route"] == route]
        if not predicted_route_items:
            route_precisions[f"{route}_precision"] = 0.0
            continue
        correct = sum(1 for item in predicted_route_items if item["gold_route"] == route)
        route_precisions[f"{route}_precision"] = correct / len(predicted_route_items)

    grouped = defaultdict(list)
    for item in predictions:
        grouped[item["receiver_id"]].append(item)

    avg_selected = 0.0
    if grouped:
        avg_selected = sum(
            sum(1 for item in items if item["predicted_route"] in {"full", "summary"})
            for items in grouped.values()
        ) / len(grouped)

    return {
        "route_accuracy": route_accuracy,
        **route_precisions,
        "avg_selected_messages_per_receiver": avg_selected,
    }


def compute_cost_metrics(predictions: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not predictions:
        return {"avg_latency_ms": 0.0, "avg_token_cost": 0.0, "estimated_read_cost": 0.0}

    avg_latency = sum(item.get("latency_ms", 0.0) for item in predictions) / len(predictions)
    avg_token_cost = sum(item.get("token_cost", 0.0) for item in predictions) / len(predictions)

    route_cost = {"full": 5.0, "summary": 1.0, "ignore": 0.0}
    estimated_read_cost = sum(route_cost.get(item["predicted_route"], 0.0) for item in predictions) / len(predictions)

    return {
        "avg_latency_ms": avg_latency,
        "avg_token_cost": avg_token_cost,
        "estimated_read_cost": estimated_read_cost,
    }
