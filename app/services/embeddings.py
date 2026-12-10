from functools import lru_cache

import numpy as np

from app.core.config import EMBEDDING_MODEL_NAME


@lru_cache(maxsize=1)
def get_model():
    # Imported here so the rest of the app (and fast tests) do not pay
    # the cost of loading torch unless embeddings are actually needed.
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL_NAME)


def embed(texts: list[str]) -> np.ndarray:
    # Normalized vectors: the dot product of two vectors equals
    # their cosine similarity.
    return get_model().encode(
        texts,
        normalize_embeddings=True,
        convert_to_numpy=True
    )
