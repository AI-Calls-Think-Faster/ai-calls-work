# API поиска Иви для фронтенда

Локальный бэкенд доступен по адресу `http://127.0.0.1:8000`. У всех
маршрутов API префикс `/api/v1`.

[Запуск бэкенда](../../backend/README.md) · [Swagger](http://127.0.0.1:8000/docs) · [OpenAPI](http://127.0.0.1:8000/openapi.json)

Если фронтенд запущен на другом порту, в локальной разработке используйте
прокси dev-сервера с `/api/*` на `http://127.0.0.1:8000`, сохраняя путь
целиком. CORS в бэкенде пока не настроен. Примеры ниже используют
относительные URL для такого прокси.

## Маршруты

| Метод и путь | Что отправить | Ответ при успехе |
| --- | --- | --- |
| `GET /api/v1/health` | Без параметров | `200`, `{"healthy": true}` |
| `POST /api/v1/search/text` | `application/json` с обязательным `query` | `200`, [`SearchResponse`](../../backend/src/web/schemas/search_response.py) |
| `POST /api/v1/search/audio` | `multipart/form-data` с обязательным `file` и необязательным `query` | `200`, `null` |
| `POST /api/v1/search/video` | `multipart/form-data` с обязательным `file` и необязательным `query` | `200`, `null` |

- Для текстового поиска `query` должен содержать минимум один символ после обрезки пробельных символов. В JSON передавайте только поле `query`.
- Для аудио и видео передавайте выбранный `File` в поле `file`. Поле `query` можно пропустить.
- Общий максимум для `query` по умолчанию составляет 4000 символов. При переопределении `MAX_QUERY_LENGTH` актуальный лимит виден в OpenAPI в поле `maxLength`.

Текстовый поиск возвращает до трёх карточек в `items`, отдельно передаёт
неподтверждённые позиции в `unverified_items` и заполняет `clarification`,
когда запрос нужно уточнить. При пустой основной выдаче `empty_reason`
объясняет причину. В `trace` указаны маршрут, фильтры и время обработки.
Если парсер или каталог недоступен, ручка возвращает `503` с текстом в `detail`.
Аудио и видео пока валидируют загрузку и отвечают `null`.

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

При статусе `422` поле `detail` содержит список ошибок. Последний элемент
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
