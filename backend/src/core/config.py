from functools import lru_cache
from pathlib import Path

from pydantic import Field, PositiveFloat, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class AppSettings(BaseSettings):
    title: str = "Иви — поиск по каталогу"
    description: str = "Поиск фильмов и сериалов по тексту, аудио и видео."
    summary: str = "API поиска по каталогу Иви"
    version: str = "0.1.0"
    debug: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app: AppSettings = Field(default_factory=AppSettings)
    max_query_length: PositiveInt = 4000

    # LLM: любой OpenAI-совместимый /chat/completions, по умолчанию Groq.
    groq_api_key: SecretStr = SecretStr("")
    # Дополнительные ключи через запятую для ротации. Запас даёт только ключ другой
    # организации Groq: лимиты считаются на организацию, а не на ключ.
    groq_api_keys: SecretStr = SecretStr("")
    llm_base_url: str = "https://api.groq.com/openai/v1"
    # Цепочка моделей парсера через запятую, от лучшей к запасной. Следующая берётся,
    # когда у текущей кончился лимит (429/413), она снята с API или ответила мусором.
    llm_parser_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b"
    llm_timeout_s: PositiveFloat = 30
    llm_cache_dir: Path = BACKEND_DIR / "var" / "llm-cache"

    @property
    def parser_models(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.llm_parser_models.split(",") if m.strip())

    @property
    def llm_api_keys(self) -> tuple[str, ...]:
        raw = [self.groq_api_key.get_secret_value(), *self.groq_api_keys.get_secret_value().split(",")]
        return tuple(dict.fromkeys(k.strip() for k in raw if k.strip()))


@lru_cache
def get_settings() -> Settings:
    return Settings()
