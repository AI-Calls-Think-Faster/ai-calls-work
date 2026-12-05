# Бэкенд поиска Иви

FastAPI для поиска по каталогу Иви, авторизации и истории просмотров.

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
пользователь с доступом к серверным утилитам в `PATH` и расширение pgvector для установленной версии PostgreSQL.

```bash
uv run --locked pytest
```

[Контракт авторизации и примеры JSON](../docs/ivi/09-auth-api.md)

## Где тестировать работу с данными

В `src/ports/` описаны типы и интерфейсы хранилищ каталога, истории, обогащения и векторов. Сервисы из `src/services/` принимают эти интерфейсы. При запуске приложения и CLI им передаются PostgreSQL-адаптеры из `src/web/repositories/`. Транзакция импорта охватывает все переданные JSONL-файлы.

Для тестов обогащения и пересчёта векторов есть адаптеры в памяти в `tests/repository_fakes.py`. Примеры подмены истории и хранилища каталога находятся в `tests/test_search_service.py` и `tests/test_catalog_store.py`. SQL, откат транзакций и ограничения таблиц проверяются на временной PostgreSQL.

## Стенд и импорт каталога

Из корня репозитория подготовьте `backend/.env` по примеру. Задайте пароль базы, секреты JWT и сброса пароля, `ITMAI_API_KEY` и точный origin фронтенда в `CORS_ORIGINS`. Для локального HTTP установите `AUTH__COOKIE_SECURE=false`, для HTTPS — `true`. `DEMO_PROFILES_ENABLED=true` включает два публичных профиля с отдельными историями. Для личных пользователей доступен обычный вход.

```bash
export RELEASE_SHA=local
export SEARCH_DENSE=true DEMO_PROFILES_ENABLED=true
export IVI_DUMP=/absolute/path/to/ivi_aviahackathon.db
stand() { docker compose --env-file backend/.env -f deploy/compose.dev.yaml "$@"; }
stand build
stand up -d --wait db
stand run -T --rm --no-deps backend sh -ec 'cat > /tmp/catalog.db && python -m scripts.seed_search /tmp/catalog.db' < "$IVI_DUMP"
stand up -d --wait backend frontend
```

Откройте `http://localhost:8080`. Nginx передаёт `/api/` бэкенду. Docker-сборка фронтенда моки не включает. Сид применяет Alembic, импортирует каталог, собирает словарь и прогревает BGE-M3. Для первого прогрева нужны доступ к весам модели и время на CPU. Для режима BM25 выставьте `SEARCH_DENSE=false` перед сборкой и запуском. Без ключа провайдера на новом запросе API возвращает `503`.

Повторный сид с тем же SHA-256 сохраняет историю импорта и правки демопрофилей. Обновление дампа сохраняет связанные записи для оставшихся ключей. После нового сида выполните `stand restart backend`, чтобы API загрузил новую версию. Том `pgdata` хранит каталог, историю, факты и векторы. Том `search_data` хранит словарь, веса и кэш LLM.

Для запуска напрямую из корня используйте `backend/.venv/bin/python -m backend.main`. Локальный импорт выполняется из `backend/` командой `uv run python -m scripts.seed_search /path/to/ivi_aviahackathon.db`. При `SEARCH_DENSE=true` запускайте через `uv run --extra ml`. Путь к словарю задаёт `VOCAB_PATH`, по умолчанию `var/vocab.json` относительно `backend/`.

[Контракт поиска, медиа и истории](../docs/ivi/04-frontend-api.md) · [Схема PostgreSQL и импорт обогащения](../docs/ivi/11-postgres.md)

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

### Пилот ранжирования по настроению

Mooduel v1.0 содержит оценки `valence` от −1 до +1, выставленные моделью. В пилоте используем положительное значение как небольшой бонус для явно позитивного запроса. Для запроса с темой бонус применяется к уже найденным кандидатам. Запрос только про настроение также может найти размеченный фильм без совпадения слов в описании. Остальные предпочтения остаются в текущем смысловом поиске. [Описание Mooduel v1.0](https://huggingface.co/datasets/fractalintelligence/mooduel-v1.0)

Вход `prepare_mooduel.py` — сопоставленный JSONL с полями `table=movie`, `id` Иви, `tmdb_id`, `valence` и `source_url`. Готовый сопоставленный пилот передаётся отдельно. Его ключи проверены через Wikidata по TMDB ID и году. Из `backend/` выполните команды после миграций и загрузки каталога.

```bash
uv run --locked python -m scripts.prepare_mooduel ./mooduel-ivi-sample.jsonl ./mooduel-facts.jsonl --checked-at 2026-12-05
uv run --locked python -m scripts.import_enrichment --facts ./mooduel-facts.jsonl
```

Перезапустите бэкенд после импорта, чтобы сервис перечитал оценки. Для проверки используйте запрос «что-нибудь позитивное». В выборке с сопоставлением по ID и году нашлось 16 из 20 фильмов США и Великобритании, 6 из 20 российских и 0 из 20 советских. Покрытие сериалов не проверялось.
