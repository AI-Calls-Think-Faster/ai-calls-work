from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class CardEmbedding:
    table: str
    item_id: int
    text: str
    text_hash: str
    vector: list[float]


class EmbeddingRepository(Protocol):
    def cached(self, model_key: str) -> Iterable[tuple[str, int, str, list[float]]]: ...
    def save_batch(self, model_key: str, batch: list[CardEmbedding]) -> None: ...


class TextEncoder(Protocol):
    model_name: str

    def encode(self, texts: list[str]) -> np.ndarray: ...
