# Авторизация Иви

Все пути ниже начинаются с `/api/v1`. Запросы с телом используют
`Content-Type: application/json`.

| Метод и путь | Тело запроса | Ответ |
| --- | --- | --- |
| `POST /auth/register` | `email`, `password` | `201`, пользователь |
| `POST /auth/login` | `email`, `password` | `200`, access JWT и refresh cookie |
| `POST /auth/refresh` | Без тела, браузер отправляет refresh cookie | `200`, новый access JWT и обновлённая cookie |
| `POST /auth/logout` | Без тела, браузер отправляет refresh cookie | `204`, пустое тело и очистка cookie |
| `GET /users/me` | Без тела, с заголовком `Authorization` | `200`, пользователь |
| `POST /auth/forgot` | `email` | `202`, общее сообщение |
| `POST /auth/reset-code/verify` | `email`, `code` | `200`, одноразовый `reset_token` |
| `POST /auth/reset-password` | `reset_token`, `new_password` | `204`, пустое тело |

## Регистрация, вход и сессия

Для регистрации и входа используется такой JSON. При регистрации и смене
пароля допустимо от 15 до 128 символов. Пробелы в пароле сохраняются.
Email приводится к нижнему регистру.

```json
{"email":"viewer@example.com","password":"example-long-password"}
```

Регистрация и `GET /users/me` возвращают один формат. После регистрации
отдельно вызовите вход.

```json
{
  "id":"dbf660d8-ac5c-4790-ac08-78b0fe2425d6",
  "email":"viewer@example.com",
  "is_active":true,
  "created_at":"2026-12-05T12:00:00Z"
}
```

Успешные `login` и `refresh` возвращают access JWT.

```json
{"access_token":"<access-jwt>","token_type":"bearer","expires_in":900}
```

Для `GET /users/me` передайте `Authorization: Bearer <access-jwt>`.
Refresh token хранится в HttpOnly cookie с `SameSite=Lax` и путём
`/api/v1/auth`. Браузер обрабатывает её сам. При `login`, `refresh` и
`logout` передавайте `credentials: "include"` и `X-CSRF-Guard: 1`.
Origin страницы должен быть в `CORS_ORIGINS`. Для браузерных запросов Origin
выставляет сам браузер.

```js
await fetch("/api/v1/auth/login", {
  method: "POST",
  credentials: "include",
  headers: {
    "Content-Type": "application/json",
    "X-CSRF-Guard": "1",
  },
  body: JSON.stringify({ email, password }),
});
```

Объединяйте параллельные обновления в один запрос `refresh`. Сервер ротирует
refresh token на каждом обновлении. Повторная отправка старого токена отзывает
всё семейство, включая только что выданную cookie. При `401` от `refresh`
переведите пользователя на экран входа. У семейства общий срок действия,
по умолчанию семь дней с момента входа. Выход отзывает семейство текущей
refresh-сессии, в том числе если её успели обновить параллельно.
Выданный access JWT действует до истечения срока.

## Восстановление пароля

Отправьте `POST /auth/forgot` с адресом.

```json
{"email":"viewer@example.com"}
```

Ответ одинаковый для существующего и неизвестного адреса.

```json
{"message":"Если аккаунт существует, инструкция по восстановлению будет отправлена"}
```

В `POST /auth/reset-code/verify` поле `code` передаётся строкой,
в том числе если код начинается с нуля.

```json
{"email":"viewer@example.com","code":"012345"}
```

```json
{"reset_token":"<one-time-reset-token>"}
```

Затем отправьте токен и новый пароль в `POST /auth/reset-password`.
Успешный ответ `204` приходит с пустым телом. После смены пароля старые access
и refresh токены перестают действовать, пользователь входит повторно.

```json
{"reset_token":"<one-time-reset-token>","new_password":"example-new-password"}
```

По умолчанию код и токен смены пароля действуют по 10 минут. На код
отводится пять попыток. Интервал между отправками составляет 60 секунд.
Письмо отправляется после ответа `202`. Без настройки SMTP запрос
`/auth/forgot` возвращает `503`.

## Ошибки

| HTTP | Когда возвращается |
| --- | --- |
| `400` | Код или токен восстановления недействителен, истёк либо уже использован |
| `401` | Неверные учётные данные, access или refresh token |
| `403` | Для cookie-запроса отсутствует разрешённый Origin или CSRF-заголовок |
| `409` | Аккаунт с таким email уже существует |
| `422` | Ошибка валидации запроса |
| `429` | Превышен лимит запросов. В `Retry-After` указано время ожидания в секундах |
| `503` | Недоступна или пока не настроена необходимая зависимость |

При `422` поле `detail` содержит список с `loc`, `msg` и `type`. В
остальных перечисленных ошибках `detail` содержит строку.

[Запуск PostgreSQL и настройки](../../backend/README.md#авторизация)
