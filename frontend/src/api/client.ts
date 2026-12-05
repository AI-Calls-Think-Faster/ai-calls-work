import { env } from '../config/env';

export type ApiErrorKind = 'network' | 'server' | 'validation' | 'not_ready';

export interface ValidationDetailItem {
  type?: string;
  loc?: Array<string | number>;
  msg?: string;
  input?: unknown;
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;
  readonly detail?: unknown;
  readonly field?: string;

  constructor(
    kind: ApiErrorKind,
    message: string,
    options?: { status?: number; detail?: unknown; field?: string },
  ) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = options?.status;
    this.detail = options?.detail;
    this.field = options?.field;
  }
}

function translateValidationMessage(
  field: string | undefined,
  type: string | undefined,
  rawMsg: string,
): string {
  if (field === 'email') {
    return 'Укажите корректный email (например, viewer@example.com).';
  }
  if (field === 'password' || field === 'new_password') {
    if (type === 'string_too_short') {
      return 'Пароль должен содержать не менее 15 символов.';
    }
    if (type === 'string_too_long') {
      return 'Пароль должен содержать не более 128 символов.';
    }
  }
  if (field === 'code') {
    return 'Код подтверждения должен состоять из 6 цифр.';
  }
  if (field === 'url') {
    return 'Укажите корректную ссылку http:// или https://.';
  }
  return rawMsg;
}

function extractValidationInfo(detail: unknown): { message: string; field?: string } {
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as ValidationDetailItem;
    const loc = Array.isArray(first.loc) ? first.loc : [];
    const lastLoc = loc.length > 0 ? String(loc[loc.length - 1]) : undefined;
    const rawMsg = typeof first.msg === 'string' ? first.msg : 'Ошибка валидации запроса';
    const message = translateValidationMessage(lastLoc, first.type, rawMsg);
    return { message, field: lastLoc };
  }
  if (typeof detail === 'string') {
    return { message: detail };
  }
  return { message: 'Ошибка валидации входных данных (422)' };
}

/** Событие потокового ответа (SSE): `result` несёт итог, `error` — сбой после начала потока. */
export type StreamEvent = { type: string } & Record<string, unknown>;

/**
 * Читает ответ `text/event-stream`: каждое событие отдаёт в `onEvent`, возвращает `data`
 * события `result`. Ошибку, пришедшую уже внутри потока (HTTP 200), превращает в ApiError.
 */
async function readEventStream<T>(
  response: Response,
  onEvent: (event: StreamEvent) => void,
): Promise<T> {
  const reader = response.body?.getReader();
  if (!reader) {
    throw new ApiError('server', 'Браузер не поддерживает потоковый ответ.');
  }
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.split('\n\n');
    buffer = done ? '' : (blocks.pop() ?? '');
    for (const block of blocks) {
      const data = block
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart())
        .join('\n');
      if (!data) continue;
      const event = JSON.parse(data) as StreamEvent;
      if (event.type === 'result') {
        return event.data as T;
      }
      if (event.type === 'error') {
        const status = typeof event.status === 'number' ? event.status : 500;
        const detail = typeof event.detail === 'string' ? event.detail : 'Ошибка поискового сервиса';
        // Медиа-разбор шлёт свои 413/415/422 (ролик закрыт, нет звука) уже внутри потока.
        const kind = status === 413 || status === 415 || status === 422 ? 'validation' : 'server';
        throw new ApiError(kind, detail, {
          status,
          detail,
          ...(status === 413 || status === 415 ? { field: 'file' } : {}),
        });
      }
      onEvent(event);
    }
    if (done) break;
  }
  throw new ApiError('server', 'Поток поиска оборвался до результата.');
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  onEvent?: (event: StreamEvent) => void,
): Promise<T> {
  const url = `${env.apiBaseUrl}${path}`;

  let response: Response;
  try {
    response = await fetch(url, options);
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'network',
      'Не удалось подключиться к серверу поиска. Проверьте, что бэкенд запущен.',
      { detail: err instanceof Error ? err.message : String(err) },
    );
  }

  if (response.status === 204) return null as T;

  if (
    onEvent &&
    response.ok &&
    (response.headers.get('content-type') || '').includes('text/event-stream')
  ) {
    return readEventStream<T>(response, onEvent);
  }

  let body: unknown = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      body = await response.json();
    } catch {
      body = null;
    }
  } else {
    const text = await response.text();
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = text || null;
    }
  }

  if (!response.ok) {
    const detail =
      body && typeof body === 'object' && 'detail' in body
        ? (body as { detail: unknown }).detail
        : body;

    if (response.status === 422) {
      const info = extractValidationInfo(detail);
      throw new ApiError('validation', info.message, {
        status: 422,
        detail,
        field: info.field,
      });
    }

    if (response.status === 413 || response.status === 415) {
      const fallbackMsg =
        response.status === 413
          ? 'Превышен допустимый размер файла.'
          : 'Неподдерживаемый тип файла.';
      throw new ApiError(
        'validation',
        typeof detail === 'string' ? detail : fallbackMsg,
        {
          status: response.status,
          detail,
          field: 'file',
        },
      );
    }

    const baseMessage =
      typeof detail === 'string' ? detail : `Сервер вернул ошибку HTTP ${response.status}`;
    const retryAfterRaw =
      response.status === 429 ? response.headers.get('Retry-After')?.trim() : undefined;
    const retryAfterSeconds =
      retryAfterRaw && /^\d+$/.test(retryAfterRaw) ? Number(retryAfterRaw) : null;
    const message =
      retryAfterSeconds !== null
        ? `${baseMessage} (повторите через ${retryAfterSeconds} с)`
        : baseMessage;

    throw new ApiError(
      response.status === 501 ? 'not_ready' : 'server',
      message,
      { status: response.status, detail },
    );
  }

  if (body === null) {
    throw new ApiError(
      'not_ready',
      'Бэкенд принял и провалидировал запрос, но поисковая выдача ещё не подключена (ответ null).',
      { status: response.status },
    );
  }

  return body as T;
}
