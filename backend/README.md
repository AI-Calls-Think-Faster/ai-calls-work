# Бэкенд поиска Иви

Каркас FastAPI для поиска фильмов и сериалов по тексту, аудио и видео.

## Локальный запуск

Из корня репозитория выполните команды. Понадобятся Python 3.11+ и `uv`.

```bash
cd backend
uv sync --locked
uv run uvicorn src.main:app --reload
```

[Swagger UI](http://127.0.0.1:8000/docs) · [OpenAPI](http://127.0.0.1:8000/openapi.json)

## Авторизация

В каталоге `backend` заполните `.env` по `.env.example`. Укажите пароль
PostgreSQL и два разных случайных секрета длиной от 32 байт для
`AUTH__JWT_SECRET` и `AUTH__RESET_CODE_SECRET`. При первом запуске
можно скопировать пример командой `cp -n .env.example .env`.

```bash
docker compose up -d --wait db
uv run --locked alembic upgrade head
uv run --locked uvicorn src.main:app --reload
```

| Настройки | Назначение |
| --- | --- |
| `POSTGRES__*` | Подключение авторизации и каталога, таймаут подключения и размер asyncpg-пула |
| `AUTH__JWT_SECRET`, `AUTH__JWT_ISSUER`, `AUTH__JWT_AUDIENCE` | Подпись и проверка access JWT |
| `AUTH__ACCESS_TTL_S`, `AUTH__REFRESH_TTL_S` | Срок жизни access JWT и семейства refresh-сессий |
| `AUTH__RESET_*` | Секрет HMAC, сроки кода и разрешения, попытки и повторная отправка |
| `AUTH__COOKIE_NAME`, `AUTH__COOKIE_SECURE`, `CORS_ORIGINS` | Cookie и точные origins фронтенда. Для HTTPS выставьте `AUTH__COOKIE_SECURE=true`. Если пробуете cookie-ручки в Swagger, добавьте его origin. |
| `AUTH__RATE_*`, `AUTH__LOGIN_*_LIMIT`, `AUTH__FORGOT_*_LIMIT`, `AUTH__VERIFY_*_LIMIT` | Ограничения по IP и аккаунту. Счётчики хранятся в памяти одного процесса. |
| `AUTH__PASSWORD_HASH_WORKERS`, `AUTH__FORGOT_MIN_LATENCY_S` | Лимит одновременных операций Argon2id и минимальное время ответа запроса кода |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_SECURITY`, `SMTP_TIMEOUT` | Отправка кодов. Для `SMTP_SECURITY` допустимы `starttls` и `tls`. |

SMTP-провайдер может требовать логин и пароль приложения. Без настроек
отправки регистрация и вход доступны, а `/auth/forgot` возвращает `503`.
Миграция `20261205_01` добавляет таблицы авторизации. Интеграционные тесты
поднимают временный PostgreSQL через `initdb` и `pg_ctl` и подставляют
тестовую отправку писем. Для запуска тестов с PostgreSQL нужен обычный
пользователь с доступом к серверным утилитам в `PATH`.

```bash
uv run --locked pytest
```

[Контракт авторизации и примеры JSON](../docs/ivi/09-auth-api.md)

## Каталог в PostgreSQL

Каталог Иви хранится в PostgreSQL. Дамп организаторов `ivi_aviahackathon.db` (SQLite) —
только источник для импорта, поиск его не читает.

```bash
cp .env.example .env          # задайте свой POSTGRES__PASSWORD
docker compose up -d db       # PostgreSQL 17 + pgvector на 127.0.0.1:5432
uv run python scripts/import_catalog.py путь/к/ivi_aviahackathon.db
```

- Подключение — `POSTGRES__HOST`, `POSTGRES__PORT`, `POSTGRES__USER`, `POSTGRES__PASSWORD`,
  `POSTGRES__DB` в `.env`. Те же переменные читает `compose.yaml` для контейнера.
  Хост — `127.0.0.1`, а не `localhost`: на Windows `localhost` сначала пробует IPv6,
  и подключение висело около двух минут.
- Схема — [`src/db/schema.sql`](src/db/schema.sql). Две таблицы дампа сведены в одну
  `catalog_item` с ключом `(content_type, id)`: числовой `id` повторяется между фильмами
  и сериалами. Списки — массивы PostgreSQL, «Unknown» в стране — `NULL`.
- Импорт заменяет каталог целиком одной транзакцией и пишет SHA-256 дампа в
  `catalog_import`, затем пересобирает словарь парсера `ml/ivi_ml/data/vocab.json`.
- Схему дампа знает только [`src/db/ivi_dump.py`](src/db/ivi_dump.py), колонки каталога
  перечислены только в [`src/web/repositories/catalog.py`](src/web/repositories/catalog.py).
- Тест хранилища (`tests/test_catalog_store.py`) работает во временной схеме и
  пропускается, если база недоступна.

Для переопределения настроек скопируйте `.env.example` в `.env` в каталоге
`backend`. Переменная `MAX_QUERY_LENGTH` задаёт максимальную длину `query`
для всех трёх форматов поиска. По умолчанию лимит составляет 4000 символов.
После изменения лимита перезапустите приложение.

## Маршруты

[Контракт API и примеры для фронтенда](../docs/ivi/04-frontend-api.md)

| Метод | Путь | Входные данные |
| --- | --- | --- |
| GET | `/api/v1/health` | Без параметров |
| POST | `/api/v1/search/text` | JSON с обязательной строкой `query` от 1 до `MAX_QUERY_LENGTH` символов после обрезки пробелов |
| POST | `/api/v1/search/audio` | Multipart с обязательным `file` и необязательной строкой `query` до `MAX_QUERY_LENGTH` символов |
| POST | `/api/v1/search/video` | Multipart с обязательным `file` и необязательной строкой `query` до `MAX_QUERY_LENGTH` символов |

Health возвращает `200` с JSON `{"healthy": true}`. Поисковые заглушки
возвращают `200` с JSON `null`. Ошибки валидации возвращают `422`.

В дальнейшем текст будет поступать напрямую в основную LLM. Для аудио
Whisper подготовит расшифровку, для видео Vision Model подготовит описание,
а Qwen сформирует контекст из текста, полученного от этих моделей. JSON от
основной LLM будет проверяться через `SearchQuery.model_validate_json()`.
Полученный `SearchQuery` будет передаваться сервису поиска.

## ML

Разбор запроса, словари каталога и отбор кандидатов — отдельный пакет `ivi_ml` в
[`ml/`](../ml/README.md) в корне репозитория. Бэкенд ставит его редактируемой
зависимостью (`uv sync` подтягивает сам), ML от бэкенда не зависит. Настройки,
ключи и строки каталога передаются в ML явно из
[`src/services/ml.py`](src/services/ml.py). Контракты `InputContext` и `SearchQuery`
живут в `ml/ivi_ml/contracts.py`, `src/web/schemas` их реэкспортирует.

```bash
uv sync --extra ml                               # + плотные векторы bge-m3 (torch CPU)
uv run pytest                                    # тесты бэкенда
uv run pytest ../ml                              # тесты ML без сети
uv run python scripts/build_vocab.py             # пересобрать словарь из PostgreSQL
uv run python scripts/parser_probe.py --no-cache --pause 16  # замер разбора на живой модели
uv run python scripts/retrieval_probe.py         # замер BM25 / dense / RRF по каталогу из PostgreSQL
```

Скрипты замеров лежат здесь, потому что читают `.env` и каталог из PostgreSQL;
контрольные запросы и разметка — в `ml/eval/`.

