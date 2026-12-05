from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel, ConfigDict, EmailStr, Field, PositiveFloat, PositiveInt, SecretStr,
    field_validator, model_validator,
)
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
    pool_max_size: PositiveInt = 10

    @property
    def conninfo(self) -> str:
        """Строка подключения libpq без пароля в тексте: пароль передаётся отдельно."""
        return (f"host={self.host} port={self.port} user={self.user} dbname={self.db} "
                f"connect_timeout={self.connect_timeout_s}")


class AuthSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    jwt_secret: SecretStr = SecretStr("")
    jwt_issuer: str = "ivi-search"
    jwt_audience: str = "ivi-frontend"
    access_ttl_s: PositiveInt = 900
    refresh_ttl_s: PositiveInt = 604800
    reset_code_secret: SecretStr = SecretStr("")
    reset_code_ttl_s: PositiveInt = 600
    reset_grant_ttl_s: PositiveInt = 600
    reset_max_attempts: Annotated[int, Field(ge=1, le=32767)] = 5
    reset_resend_interval_s: PositiveInt = 60
    forgot_min_latency_s: PositiveFloat = 0.1
    password_hash_workers: PositiveInt = 4
    cookie_name: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")] = "ivi_refresh"
    cookie_secure: bool = True
    rate_window_s: PositiveInt = 60
    rate_max_keys: Annotated[int, Field(ge=2)] = 10000
    login_ip_limit: PositiveInt = 30
    login_account_limit: PositiveInt = 10
    forgot_ip_limit: PositiveInt = 10
    forgot_account_limit: PositiveInt = 5
    verify_ip_limit: PositiveInt = 30
    verify_account_limit: PositiveInt = 10

    @field_validator("jwt_secret", "reset_code_secret")
    @classmethod
    def validate_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if secret and len(secret.encode()) < 32:
            raise ValueError("use at least 32 bytes")
        return value


    @model_validator(mode="after")
    def separate_auth_secrets(self) -> "AuthSettings":
        if self.jwt_secret.get_secret_value() and self.jwt_secret == self.reset_code_secret:
            raise ValueError("use different secrets for access tokens and reset codes")
        return self


class SMTPSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SMTP_", env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8", env_ignore_empty=True, extra="ignore",
        hide_input_in_errors=True,
    )

    host: str = ""
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    username: str = ""
    password: SecretStr = SecretStr("")
    from_email: EmailStr | None = None
    security: Literal["tls", "starttls"] = "starttls"
    timeout: PositiveFloat = 10


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app: AppSettings = Field(default_factory=AppSettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    smtp: SMTPSettings = Field(default_factory=SMTPSettings)
    cors_origins: list[str] = Field(default_factory=lambda: [
        "http://localhost:5173", "http://127.0.0.1:5173",
    ])
    max_query_length: PositiveInt = 4000

    max_upload_bytes: PositiveInt = 200 * 1024 * 1024
    evidence_passages: PositiveInt = 2
    search_dense: bool = False
    demo_profiles_enabled: bool = False
    vocab_path: Path = BACKEND_DIR / "var" / "vocab.json"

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
    # Быстрый предварительный разбор для «живых кандидатов» на экране ожидания: пока основной
    # парсер думает (~20 с у DeepSeek МАИ), gpt-oss за ~1 с даёт черновой отбор. В выдачу он не
    # попадает. Пусто — превью выключено; без ключей нужного API звено просто пропускается.
    llm_preview_models: str = "openai/gpt-oss-120b,openai/gpt-oss-20b"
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

    # Разбор медиа (ссылка, видео, скриншот, голос). Модель зрения — цепочка, как у парсера:
    # qwen3.8-27b принимает картинки и у API МАИ, и у Groq (проверено 05.12.2026).
    media_vision_models: str = "itmai:qwen3.8-27b,qwen/qwen3.8-27b"
    # Whisper — через основной API (Groq): у API МАИ распознавания речи нет.
    media_whisper_model: str = "whisper-large-v3-turbo"
    media_max_duration_s: PositiveInt = 180
    # CLIP для отбора разных кадров; файл скачивается при первом старте, если его нет.
    media_clip_enabled: bool = True
    media_clip_path: Path = BACKEND_DIR / "var" / "models" / "clip-vit-b32-vision-quantized.onnx"
    # Cookies аккаунта YouTube (Netscape): с IP дата-центра YouTube отдаёт ролик только со входом.
    # Файла нет — ссылки YouTube получают понятную 502, остальные площадки работают без него.
    media_ytdlp_cookies: Path = BACKEND_DIR / "var" / "secrets" / "ytdlp-cookies.txt"

    # Смысловой отбор: модель плотных векторов и папка их кэша по каталогу.
    embedding_model: str = "BAAI/bge-m3"
    index_dir: Path = BACKEND_DIR / "var" / "index"

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            url = urlsplit(origin)
            if (
                url.scheme not in {"http", "https"} or not url.hostname
                or url.username is not None or url.path or url.query or url.fragment
                or "*" in origin or "?" in origin or "#" in origin
            ):
                raise ValueError("use explicit HTTP(S) origins without a path")
        return origins

    @field_validator("llm_cache_dir", "index_dir", "vocab_path", "media_clip_path",
                     "media_ytdlp_cookies")
    @classmethod
    def _relative_to_backend(cls, value: Path) -> Path:
        # относительный путь из .env считаем от backend/, а не от текущей папки запуска
        return value if value.is_absolute() else BACKEND_DIR / value

    @property
    def parser_models(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.llm_parser_models.split(",") if m.strip())

    @property
    def preview_models(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.llm_preview_models.split(",") if m.strip())

    @property
    def vision_models(self) -> tuple[str, ...]:
        return tuple(m.strip() for m in self.media_vision_models.split(",") if m.strip())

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
