from functools import lru_cache
from pathlib import Path

from pydantic import Field, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    title: str = "Иви — поиск по каталогу"
    description: str = "Поиск фильмов и сериалов по тексту, аудио и видео."
    summary: str = "API поиска по каталогу Иви"
    version: str = "0.1.0"
    debug: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app: AppSettings = Field(default_factory=AppSettings)
    max_query_length: PositiveInt = 4000


@lru_cache
def get_settings() -> Settings:
    return Settings()
