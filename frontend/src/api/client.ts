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

function extractValidationInfo(detail: unknown): { message: string; field?: string } {
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as ValidationDetailItem;
    const loc = Array.isArray(first.loc) ? first.loc : [];
    const lastLoc = loc.length > 0 ? String(loc[loc.length - 1]) : undefined;
    const msg = typeof first.msg === 'string' ? first.msg : 'Ошибка валидации запроса';
    return { message: msg, field: lastLoc };
  }
  if (typeof detail === 'string') {
    return { message: detail };
  }
  return { message: 'Ошибка валидации входных данных (422)' };
}

export async function apiRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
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

    throw new ApiError(
      response.status === 501 ? 'not_ready' : 'server',
      typeof detail === 'string' ? detail : `Сервер вернул ошибку HTTP ${response.status}`,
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
