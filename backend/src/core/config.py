from functools import lru_cache
from pathlib import Path

from pydantic import Field, PositiveFloat, PositiveInt, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class AppSettings(BaseSettings):
    title: str = "Иви — поиск по каталогу"
    description: str = "Поиск фильмов и сериалов по тексту, аудио и видео."
    summary: str = "API поиска по каталогу Иви"
    version: str = "0.1.0"
    debug: bool = False


class PostgresSettings(BaseSettings):
    """Каталог и данные поиска. Те же переменные читает `compose.yaml` для контейнера."""

    # 127.0.0.1, а не localhost: на Windows localhost сначала пробует ::1, а compose
    # публикует порт только на IPv4 — подключение висело до двух минут.
    host: str = "127.0.0.1"
    port: PositiveInt = 5432
    user: str = "ivi"
    password: SecretStr = SecretStr("")
    db: str = "ivi"
    connect_timeout_s: PositiveInt = 10

    @property
    def conninfo(self) -> str:
        """Строка подключения libpq без пароля в тексте: пароль передаётся отдельно."""
        return (f"host={self.host} port={self.port} user={self.user} dbname={self.db} "
                f"connect_timeout={self.connect_timeout_s}")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app: AppSettings = Field(default_factory=AppSettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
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

    # Смысловой отбор: модель плотных векторов и папка их кэша по каталогу.
    embedding_model: str = "BAAI/bge-m3"
    index_dir: Path = BACKEND_DIR / "var" / "index"

    @field_validator("llm_cache_dir", "index_dir")
    @classmethod
    def _relative_to_backend(cls, value: Path) -> Path:
        # относительный путь из .env считаем от backend/, а не от текущей папки запуска
        return value if value.is_absolute() else BACKEND_DIR / value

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
