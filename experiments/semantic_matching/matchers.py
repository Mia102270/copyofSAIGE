import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Dict, Iterable, List, Optional, Tuple


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "with",
}


@dataclass(frozen=True)
class MatcherResult:
    name: str
    score: float
    note: str = ""


def tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[a-zA-Z0-9_+-]+", text.lower())
    return [token for token in tokens if token not in STOPWORDS]


def naive_score(receiver_instruction: str, candidate_summary: str) -> MatcherResult:
    receiver_tokens = set(tokenize(receiver_instruction))
    candidate_tokens = set(tokenize(candidate_summary))

    if not receiver_tokens or not candidate_tokens:
        return MatcherResult(name="naive", score=0.0)

    overlap = receiver_tokens & candidate_tokens
    union = receiver_tokens | candidate_tokens
    return MatcherResult(name="naive", score=len(overlap) / len(union))


@lru_cache(maxsize=1)
def _load_sentence_transformer():
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None

    return SentenceTransformer("all-MiniLM-L6-v2")


def _dot(left: Iterable[float], right: Iterable[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def _norm(values: Iterable[float]) -> float:
    return math.sqrt(sum(value * value for value in values))


def small_model_score(receiver_instruction: str, candidate_summary: str) -> MatcherResult:
    model = _load_sentence_transformer()
    if model is None:
        fallback = naive_score(receiver_instruction, candidate_summary)
        return MatcherResult(
            name="small_model",
            score=fallback.score,
            note="sentence-transformers not installed; fell back to naive",
        )

    embeddings = model.encode([receiver_instruction, candidate_summary])
    left = embeddings[0]
    right = embeddings[1]
    denominator = _norm(left) * _norm(right)
    if denominator == 0:
        return MatcherResult(name="small_model", score=0.0)

    cosine = _dot(left, right) / denominator
    score = max(0.0, min(float(cosine), 1.0))
    return MatcherResult(name="small_model", score=score)


def opd_model_score(receiver_instruction: str, candidate_summary: str) -> MatcherResult:
    raise NotImplementedError("opd_model is a placeholder until an OPD-trained checkpoint is available.")


MATCHERS: Dict[str, Callable[[str, str], MatcherResult]] = {
    "naive": naive_score,
    "small_model": small_model_score,
    "opd_model": opd_model_score,
}


def get_matcher(name: str) -> Callable[[str, str], MatcherResult]:
    if name not in MATCHERS:
        available = ", ".join(sorted([*MATCHERS, "naive_bm25", "naive_jaccard", "naive_tfidf"]))
        raise ValueError(f"Unknown matcher '{name}'. Available matchers: {available}")
    return MATCHERS[name]
