import json
import math
import re
import time
from abc import ABC, abstractmethod
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

try:
    from sentence_transformers import SentenceTransformer
    import torch
except ImportError:
    SentenceTransformer = None
    torch = None


LABEL_ID_TO_NAME = {2: "high", 1: "medium", 0: "low"}
LABEL_NAME_TO_ID = {v: k for k, v in LABEL_ID_TO_NAME.items()}
LABEL_TO_ROUTE = {"high": "full", "medium": "summary", "low": "ignore"}
TOKEN_PATTERN = re.compile(r"\b\w+\b")


def score_to_label(score: float, high_threshold: float, medium_threshold: float) -> str:
    if score >= high_threshold:
        return "high"
    if score >= medium_threshold:
        return "medium"
    return "low"


_EMBEDDING_MODELS: Dict[str, Any] = {}


def compute_embedding_similarity(text1: str, text2: str, model_name: str) -> float:
    if not text1 or not text2:
        return 0.0

    if SentenceTransformer is None or torch is None:
        return compute_fallback_similarity(text1, text2)

    try:
        if model_name not in _EMBEDDING_MODELS:
            _EMBEDDING_MODELS[model_name] = SentenceTransformer(model_name)
        model = _EMBEDDING_MODELS[model_name]
        embeddings = model.encode([text1, text2], convert_to_tensor=True)
        similarity = torch.nn.functional.cosine_similarity(
            embeddings[0].unsqueeze(0),
            embeddings[1].unsqueeze(0),
        )
        score = float(similarity.cpu().numpy())
        return max(0.0, min(score, 1.0))
    except Exception:
        return compute_fallback_similarity(text1, text2)


def normalize_prediction(
    raw: Dict[str, Any],
    high_threshold: float,
    medium_threshold: float,
) -> Dict[str, Any]:
    score = float(raw.get("score", 0.0))
    score = max(0.0, min(score, 1.0))

    label = raw.get("label")
    if label not in LABEL_NAME_TO_ID:
        label = score_to_label(score, high_threshold, medium_threshold)

    route = raw.get("route")
    if route not in {"full", "summary", "ignore"}:
        route = LABEL_TO_ROUTE[label]

    return {
        "score": score,
        "label": label,
        "label_id": LABEL_NAME_TO_ID[label],
        "route": route,
        "reason": raw.get("reason"),
        "metadata": raw.get("metadata", {}),
    }


def tokenize(text: str) -> List[str]:
    return TOKEN_PATTERN.findall((text or "").lower())


def compute_fallback_similarity(text1: str, text2: str) -> float:
    tokens1 = set(tokenize(text1))
    tokens2 = set(tokenize(text2))
    if not tokens1 or not tokens2:
        return 0.0
    return len(tokens1 & tokens2) / len(tokens1 | tokens2)


def build_matcher_texts(sample: Dict[str, Any], input_config: str) -> Dict[str, str]:
    receiver_parts = [sample["receiver_instruction"]]
    if sample.get("receiver_context"):
        receiver_parts.append(sample["receiver_context"])
    receiver_text = "\n".join(receiver_parts)

    if input_config == "summary_only":
        publisher_text = sample["publisher_summary"]
    elif input_config == "summary_output":
        publisher_text = "\n".join(
            part for part in [sample["publisher_summary"], sample.get("publisher_output", "")] if part
        )
    else:
        raise ValueError(f"Unsupported input_config: {input_config}")

    return {
        "receiver_text": receiver_text,
        "publisher_text": publisher_text,
    }


class BaseMatcher(ABC):
    def __init__(self, name: str, input_config: str, high_threshold: float, medium_threshold: float):
        self.name = name
        self.input_config = input_config
        self.high_threshold = high_threshold
        self.medium_threshold = medium_threshold

    @abstractmethod
    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        pass


class JaccardMatcher(BaseMatcher):
    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        texts = build_matcher_texts(sample, self.input_config)
        left = set(tokenize(texts["receiver_text"]))
        right = set(tokenize(texts["publisher_text"]))

        if not left or not right:
            score = 0.0
        else:
            score = len(left & right) / len(left | right)

        return normalize_prediction(
            {
                "score": score,
                "metadata": {"input_config": self.input_config},
            },
            self.high_threshold,
            self.medium_threshold,
        )


class TfidfMatcher(BaseMatcher):
    def __init__(self, name: str, input_config: str, high_threshold: float, medium_threshold: float, samples: List[Dict[str, Any]]):
        super().__init__(name, input_config, high_threshold, medium_threshold)
        self.doc_freq = Counter()
        self.num_docs = 0
        self._fit(samples)

    def _fit(self, samples: List[Dict[str, Any]]) -> None:
        docs = []
        for sample in samples:
            texts = build_matcher_texts(sample, self.input_config)
            docs.append(texts["receiver_text"])
            docs.append(texts["publisher_text"])

        self.num_docs = len(docs)
        for doc in docs:
            terms = set(tokenize(doc))
            for term in terms:
                self.doc_freq[term] += 1

    def _vectorize(self, text: str) -> Dict[str, float]:
        terms = tokenize(text)
        if not terms:
            return {}
        counts = Counter(terms)
        total = len(terms)
        vector = {}
        for term, count in counts.items():
            tf = count / total
            idf = math.log((1 + self.num_docs) / (1 + self.doc_freq.get(term, 0))) + 1.0
            vector[term] = tf * idf
        return vector

    def _cosine(self, left: Dict[str, float], right: Dict[str, float]) -> float:
        if not left or not right:
            return 0.0
        dot = sum(left.get(term, 0.0) * right.get(term, 0.0) for term in set(left) | set(right))
        left_norm = math.sqrt(sum(value * value for value in left.values()))
        right_norm = math.sqrt(sum(value * value for value in right.values()))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return dot / (left_norm * right_norm)

    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        texts = build_matcher_texts(sample, self.input_config)
        receiver_vector = self._vectorize(texts["receiver_text"])
        publisher_vector = self._vectorize(texts["publisher_text"])
        score = self._cosine(receiver_vector, publisher_vector)

        return normalize_prediction(
            {
                "score": score,
                "metadata": {"input_config": self.input_config},
            },
            self.high_threshold,
            self.medium_threshold,
        )


class BM25Matcher(BaseMatcher):
    def __init__(self, name: str, input_config: str, high_threshold: float, medium_threshold: float, grouped_samples: Dict[str, List[Dict[str, Any]]]):
        super().__init__(name, input_config, high_threshold, medium_threshold)
        self.k1 = 1.5
        self.b = 0.75
        self.group_stats = {}
        self._fit(grouped_samples)

    def _fit(self, grouped_samples: Dict[str, List[Dict[str, Any]]]) -> None:
        for receiver_id, samples in grouped_samples.items():
            tokenized_docs = []
            doc_freq = Counter()
            for sample in samples:
                texts = build_matcher_texts(sample, self.input_config)
                doc_tokens = tokenize(texts["publisher_text"])
                tokenized_docs.append(doc_tokens)
                for term in set(doc_tokens):
                    doc_freq[term] += 1
            avgdl = sum(len(doc) for doc in tokenized_docs) / max(len(tokenized_docs), 1)
            self.group_stats[receiver_id] = {
                "docs": tokenized_docs,
                "doc_freq": doc_freq,
                "num_docs": len(tokenized_docs),
                "avgdl": avgdl or 1.0,
            }

    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        receiver_id = sample["receiver_id"]
        stats = self.group_stats[receiver_id]
        texts = build_matcher_texts(sample, self.input_config)
        query_terms = tokenize(texts["receiver_text"])
        doc_terms = tokenize(texts["publisher_text"])
        tf = Counter(doc_terms)
        score = 0.0

        for term in query_terms:
            df = stats["doc_freq"].get(term, 0)
            if df == 0:
                continue
            idf = math.log(1 + (stats["num_docs"] - df + 0.5) / (df + 0.5))
            freq = tf.get(term, 0)
            denom = freq + self.k1 * (1 - self.b + self.b * len(doc_terms) / stats["avgdl"])
            if denom == 0:
                continue
            score += idf * (freq * (self.k1 + 1)) / denom

        normalized_score = score / (score + 5.0) if score > 0 else 0.0

        return normalize_prediction(
            {
                "score": normalized_score,
                "metadata": {"input_config": self.input_config},
            },
            self.high_threshold,
            self.medium_threshold,
        )


class EmbeddingMatcher(BaseMatcher):
    def __init__(
        self,
        name: str,
        input_config: str,
        high_threshold: float,
        medium_threshold: float,
        model_name: Optional[str] = None,
    ):
        super().__init__(name, input_config, high_threshold, medium_threshold)
        self.model_name = model_name or "all-MiniLM-L6-v2"

    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        texts = build_matcher_texts(sample, self.input_config)
        score = compute_embedding_similarity(texts["receiver_text"], texts["publisher_text"], self.model_name)

        return normalize_prediction(
            {
                "score": score,
                "metadata": {
                    "input_config": self.input_config,
                    "model_name": self.model_name,
                },
            },
            self.high_threshold,
            self.medium_threshold,
        )


class HeuristicLLMMatcher(BaseMatcher):
    def __init__(self, name: str, input_config: str, high_threshold: float, medium_threshold: float, model_name: str):
        super().__init__(name, input_config, high_threshold, medium_threshold)
        self.model_name = model_name

    def predict(self, sample: Dict[str, Any]) -> Dict[str, Any]:
        texts = build_matcher_texts(sample, self.input_config)
        base_score = compute_embedding_similarity(texts["receiver_text"], texts["publisher_text"], "all-MiniLM-L6-v2")

        rationale_text = " ".join(
            [sample["receiver_instruction"], sample.get("receiver_context", ""), sample["publisher_summary"], sample.get("publisher_output", "")]
        ).lower()

        bonus = 0.0
        if any(keyword in rationale_text for keyword in ["root cause", "failure", "verify", "regression", "incident", "remediation"]):
            bonus += 0.1
        if any(keyword in rationale_text for keyword in ["unrelated", "weather", "marketing", "finance", "hr"]):
            bonus -= 0.1

        score = max(0.0, min(base_score + bonus, 1.0))
        label = score_to_label(score, self.high_threshold, self.medium_threshold)

        return normalize_prediction(
            {
                "score": score,
                "label": label,
                "route": LABEL_TO_ROUTE[label],
                "reason": "Heuristic stand-in for an instruction-following LLM route scorer.",
                "metadata": {
                    "input_config": self.input_config,
                    "model_name": self.model_name,
                    "mode": "heuristic_llm_stub",
                },
            },
            self.high_threshold,
            self.medium_threshold,
        )


def build_grouped_samples(samples: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped = defaultdict(list)
    for sample in samples:
        grouped[sample["receiver_id"]].append(sample)
    return dict(grouped)


def build_matcher(
    matcher_type: str,
    input_config: str,
    high_threshold: float,
    medium_threshold: float,
    samples: List[Dict[str, Any]],
    model_name: Optional[str] = None,
) -> BaseMatcher:
    grouped_samples = build_grouped_samples(samples)

    if matcher_type == "jaccard":
        return JaccardMatcher("jaccard", input_config, high_threshold, medium_threshold)
    if matcher_type == "tfidf":
        return TfidfMatcher("tfidf", input_config, high_threshold, medium_threshold, samples)
    if matcher_type == "bm25":
        return BM25Matcher("bm25", input_config, high_threshold, medium_threshold, grouped_samples)
    if matcher_type == "embedding":
        return EmbeddingMatcher("embedding", input_config, high_threshold, medium_threshold, model_name=model_name)
    if matcher_type == "llm_stub":
        return HeuristicLLMMatcher("llm_stub", input_config, high_threshold, medium_threshold, model_name or "stub-model")
    raise ValueError(f"Unsupported matcher_type: {matcher_type}")


def predict_with_timing(matcher: BaseMatcher, sample: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    prediction = matcher.predict(sample)
    latency_ms = (time.perf_counter() - start) * 1000
    prediction["latency_ms"] = latency_ms
    return prediction
