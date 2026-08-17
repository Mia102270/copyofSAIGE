from typing import Optional
import numpy as np
from sentence_transformers import SentenceTransformer
import torch


# Global model instance (lazy loading)
_model: Optional[SentenceTransformer] = None


def _get_embedding_model() -> SentenceTransformer:
    """
    Get or initialize the sentence embedding model.
    
    Uses a lightweight all-MiniLM-L6-v2 model for semantic similarity.
    """
    global _model
    if _model is None:
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model


def compute_matching_score(
    text1: str,
    text2: str,
) -> float:
    """
    Compute semantic matching score between two text strings.
    
    Uses cosine similarity of sentence embeddings as mutual information proxy.
    
    S = cosine_similarity(embedding(text1), embedding(text2))
    
    Args:
        text1: First text string (e.g., publisher output summary)
        text2: Second text string (e.g., receiver instruction)
        
    Returns:
        Matching score between 0 and 1
    """
    if not text1 or not text2:
        return 0.0
    
    try:
        model = _get_embedding_model()
        
        # Encode both texts
        embeddings = model.encode(
            [text1, text2],
            convert_to_tensor=True
        )
        
        # Compute cosine similarity
        similarity = torch.nn.functional.cosine_similarity(
            embeddings[0].unsqueeze(0),
            embeddings[1].unsqueeze(0)
        )
        
        # Convert to float and clamp to [0, 1]
        score = float(similarity.cpu().numpy())
        return max(0.0, min(score, 1.0))
        
    except Exception as e:
        # Fallback to simple word overlap if embedding fails
        return _compute_fallback_score(text1, text2)


def _compute_fallback_score(text1: str, text2: str) -> float:
    """
    Fallback method using token overlap when embedding model is unavailable.
    """
    tokens1 = set(text1.lower().split())
    tokens2 = set(text2.lower().split())
    
    if not tokens1 or not tokens2:
        return 0.0
    
    intersection = len(tokens1 & tokens2)
    union = len(tokens1 | tokens2)
    
    return intersection / union if union > 0 else 0.0