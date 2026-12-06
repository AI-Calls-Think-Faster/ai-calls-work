from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np


EmbeddingKind = Literal["catalog", "chunk"]


@dataclass(frozen=True)
class CardEmbedding:
    table: str
    item_id: int
    text: str
    text_hash: str
    vector: list[float]


class EmbeddingRepository(Protocol):
    def cached(self, model_key: str, *, kind: EmbeddingKind = "catalog") -> Iterable[tuple[str, int, str, list[float]]]: ...
    def save_batch(self, model_key: str, batch: list[CardEmbedding], *, kind: EmbeddingKind = "catalog") -> None: ...


class TextEncoder(Protocol):
    model_name: str

    def encode(self, texts: list[str]) -> np.ndarray: ...
