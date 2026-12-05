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
    # На защите доступен только API МАИ: там цепочку начинают с `itmai:` (см. README).
    llm_parser_models: str = (
        "openai/gpt-oss-120b,openai/gpt-oss-20b,itmai:deepseek-v4.1-flash,itmai:qwen3.8-27b"
    )
    llm_timeout_s: PositiveFloat = 30
    llm_cache_dir: Path = BACKEND_DIR / "var" / "llm-cache"

    # API МАИ (vLLM): Qwen и DeepSeek, ключи выдают организаторы, на защите доступен он.
    # В цепочке моделей адресуется префиксом: `itmai:deepseek-v4.1-flash`.
    itmai_api_key: SecretStr = SecretStr("")
    # Ещё ключи через запятую: API МАИ пускает по одному запросу на ключ одновременно.
    itmai_api_keys: SecretStr = SecretStr("")
    itmai_base_url: str = "https://ai.itmai.ru/v1"
    # Размышления у моделей включены по умолчанию, мы их выключаем: на замере 05.12.2026
    # точность разбора у DeepSeek та же (9/10), а Qwen с ними отвечает 44 с вместо 13.
    itmai_thinking: bool = False
    # Запас токенов на размышления сверх лимита ответа: без него content приходит пустым.
    itmai_reasoning_budget: PositiveInt = 4000
    itmai_timeout_s: PositiveFloat = 60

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
        return _keys(self.groq_api_key, self.groq_api_keys)

    @property
    def itmai_keys(self) -> tuple[str, ...]:
        return _keys(self.itmai_api_key, self.itmai_api_keys)


def _keys(single: SecretStr, many: SecretStr) -> tuple[str, ...]:
    raw = [single.get_secret_value(), *many.get_secret_value().split(",")]
    return tuple(dict.fromkeys(k.strip() for k in raw if k.strip()))


@lru_cache
def get_settings() -> Settings:
    return Settings()
