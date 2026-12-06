# API поиска Иви для фронтенда

Локальный бэкенд доступен по адресу `http://127.0.0.1:8000`. У всех
маршрутов API префикс `/api/v1`.

[Регистрация, вход и восстановление пароля](09-auth-api.md)

[Запуск бэкенда](../../backend/README.md) · [Swagger](http://127.0.0.1:8000/docs) · [OpenAPI](http://127.0.0.1:8000/openapi.json)

Если фронтенд запущен на другом порту, в локальной разработке используйте
прокси dev-сервера с `/api/*` на `http://127.0.0.1:8000`, сохраняя путь
целиком. Для прямых запросов с другого origin бэкенд сверяет его с
`CORS_ORIGINS`. Примеры ниже используют относительные URL для прокси.

## Маршруты

| Метод и путь | Что отправить | Ответ при успехе |
| --- | --- | --- |
| `GET /api/v1/health` | Без параметров | `200`, `{"healthy": true}` |
| `GET /api/v1/ready` | Без параметров | `200` после загрузки поискового каталога, иначе `503` |
| `POST /api/v1/search/text` | JSON с обязательным `query` | `200 SearchResponse` |
| `POST /api/v1/search/image`, `/audio`, `/video` | Multipart с обязательным `file` и необязательным `query` | `501` до подключения моделей |
| `POST /api/v1/search/link` | JSON с HTTP(S) `url` и необязательным `query` | `501` до подключения обработки ссылок |

Все пути начинаются с `/api/v1/search/`. Для каждого поиска можно передать `limit` от 1 до 20, по умолчанию 5. Текстовый `query` содержит от 1 до `MAX_QUERY_LENGTH` символов после обрезки пробелов (по умолчанию 4000). Поисковый ответ содержит заголовок `X-Request-ID`. Он совпадает с `request_id` в успешном JSON.

Формат выдачи определён в [types.ts](../../frontend/src/api/types.ts). Всегда присутствуют `items`, `unverified_items`, `interpretation`, `clarification`, `empty_reason`, `trace`, `query` и `input_analysis`. У текста `input_analysis` равен `null`. Уточнение или пустая выдача возвращают `200`. Ключ карточки состоит из `table` и целого `id`. Для `movie` интерфейс получает тип `film`, для `compilation` — `series`. Страны всегда передаются массивом. У сериала ссылка может быть `null`.

Индикатор ожидания сохраняется до завершения запроса, включая проверку условий. Время в `trace.timings_ms` измеряется в миллисекундах. Сбой парсера или незагруженный каталог дают `503`. Для файла действуют `MAX_UPLOAD_BYTES` (по умолчанию 200 МиБ), `413` при превышении, `415` при несовпадении семейства MIME и `422` для пустого или отсутствующего файла.

Текстовый поиск принимает необязательный `narrowing` — ответы на вопросы сужения при поиске конкретного тайтла, ответ тогда содержит `narrowing: {pool, remaining, answers}`. Без поля вопросов сужения нет. Подробности — в [сужении кандидатов](16-identify-narrowing.md).

Состав трассы задан контрактом ML (`ml/ivi_ml/contracts.py`, `SearchTrace`); тест `test_contract_matches_frontend_types` сверяет его с `types.ts`.

Трасса текстового поиска называет фактически сработавшие этапы:

- `models.parser` — модель, чей разбор использован; `parser_cached: true` — разбор взят из кэша, провайдер не вызывался.
- `models.embedding` — только если запрос кодировался в вектор; `models.checker` — модели проверки условий (несколько — через запятую), только если проверка ответила. `models.whisper` и `models.vision` заполняет бэкенд при разборе медиа.
- `retrieval_method`: `rating` — смыслового текста нет, сортировка по рейтингу; `bm25`, `dense`, `bm25+dense` — какие списки слиты; `none` — ни одного списка.
- `timings_ms`: `parse_ms`, `retrieval_ms` (включает `filter_ms` и `rank_ms` — слияние и сортировка), `semantic_ms` (вектор запроса и проверка условий; кодирование запроса эмбеддером входит и в `retrieval_ms`, поэтому сумма этапов больше `total_ms`), `total_ms`; `link_ms`, `whisper_ms`, `vision_ms` — этапы медиа, заполняет бэкенд.
- Поле этапа, который не выполнялся, в ответе отсутствует, а не равно `0`. `semantic_calls` считает и вектор запроса, и вызовы проверки; какие модели отработали — смотрите в `models`.

## Профиль и история

Для поиска гостя заголовок авторизации можно опустить. Для истории и персональной выдачи передайте одинаковый `Authorization: Bearer <access_token>`. Сервер берёт профиль из токена. Поиск по названию и распознавание сохраняют возможность пересмотра. При сбое чтения истории поиск возвращает базовую выдачу с `trace.watch_history_status = "unavailable"`.

| Метод и путь после `/api/v1` | Контракт |
| --- | --- |
| `POST /demo/profiles/{slug}/token` | На демостенде выбирает один из двух общих серверных профилей `profile-a` и `profile-b`. Ответ содержит `access_token`, `expires_in`, `token_type`. |
| `GET /catalog/titles?q=…&limit=…&cursor=…` | `{items, next_cursor}`. Каждый элемент содержит `key`, `title`, `years`, `poster`, `content_type` и полную карточку `item`. |
| `GET /me/watch-history?limit=…&cursor=…` | Такая же пагинация. Элемент содержит поля карточки и `added_at`. Сначала свежие отметки. |
| `PUT /me/watch-history/{table}/{id}` | `204` с пустым телом, включая повтор. Для неизвестной позиции `404`. |
| `DELETE /me/watch-history/{table}/{id}` | `204` с пустым телом, включая повтор. |

У списков `limit` от 1 до 100. Передавайте `next_cursor` как непрозрачную строку в URLSearchParams. `null` означает последнюю страницу. Для личных сессий действуют [правила входа и обновления токенов](09-auth-api.md).

## Голосовые записи

Отправляйте запись в `POST /api/v1/search/audio` как `multipart/form-data`
с полем `file` и необязательным `query`. Укажите исходное имя файла и
MIME-тип записи.

| Браузер | Формат записи | MIME-тип файла |
| --- | --- | --- |
| Chrome и Firefox | WebM с Opus, `.webm` | `audio/webm` |
| Safari | MP4, `.m4a` | `audio/mp4` |

Оба формата проходят загрузку через одну ручку. Проверку тишины и минимальной
длительности в 0,7 с выполняет фронтенд до отправки.

## Примеры на JavaScript

Общий вызов и проверка доступности бэкенда.

```js
async function apiRequest(path, options) {
  const response = await fetch("/api/v1" + path, options);
  if (response.status === 204) return null;
  const body = await response.json();

  if (!response.ok) {
    const error = new Error(`HTTP ${response.status}`);
    error.status = response.status;
    error.detail = body.detail;
    throw error;
  }

  return body;
}

const health = await apiRequest("/health");
```

Текстовый поиск.

```js
const result = await apiRequest("/search/text", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ query: "Французская комедия 1990-х" }),
});
```

Для аудио и видео используйте `FormData`. Браузер сам выставит заголовок
`Content-Type` с границей multipart. В примерах `audioFile` и `videoFile` —
файлы, выбранные пользователем.

```js
function searchMedia(kind, file, query) {
  const form = new FormData();
  form.append("file", file);
  if (query) {
    form.append("query", query);
  }

  return apiRequest("/search/" + kind, { method: "POST", body: form });
}

const audioResult = await searchMedia("audio", audioFile);
const videoResult = await searchMedia("video", videoFile, "Что это за фильм?");
```

## Ошибки валидации

Для ошибок схемы при статусе `422` поле `detail` содержит список ошибок. Последний элемент
`loc` указывает на поле, если ошибка относится к конкретному полю.
Например, при отправке пустого объекта в текстовый поиск ответ выглядит так.

```json
{
  "detail": [
    {
      "type": "missing",
      "loc": ["body", "query"],
      "msg": "Field required",
      "input": {}
    }
  ]
}
```
