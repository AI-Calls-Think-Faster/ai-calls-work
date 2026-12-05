"""Данные поиска с сохранением составного ключа и источника цитаты."""
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, PositiveInt


class TitleFeatures(BaseModel):
    model_config = ConfigDict(frozen=True)
    duration_minutes: PositiveInt | None = None
    season_count: PositiveInt | None = None
    episode_count: PositiveInt | None = None
    based_on_true_events: bool | None = None
    bingeable_tag: bool | None = None
    short_episodes_tag: bool | None = None
    complexity: str | None = None
    original_title: str | None = None
    actors: tuple[str, ...] = ()


@dataclass(frozen=True)
class Passage:
    kind: str
    part_key: str
    body: str
    url: str | None
