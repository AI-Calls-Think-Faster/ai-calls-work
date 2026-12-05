import { env } from '../config/env';
import { MODALITIES } from '../config/modalities';
import type { HealthResponse } from '../types/ivi';
import { ApiError, apiRequest } from './client';
import { profileHeaders } from './profileSession';
import { mockSearch } from './mock/mockSearch';
import type { SearchInput, SearchResponse } from './types';

export const MAX_QUERY_LENGTH = env.maxQueryLength;

/**
 * Проверка доступности бэкенда (`GET /api/v1/health` -> `{"healthy": true}`).
 */
export async function checkHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/health', { method: 'GET', signal });
}

/**
 * Основной вызов поиска по каталогу Иви.
 * При `VITE_USE_MOCKS=true` использует локальные сценарии (`mockSearch`),
 * при `false` отправляет запросы на FastAPI (`/api/v1/search/{text,image,audio,video,link}`).
 */
export async function searchCatalog(
  input: SearchInput,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const trimmed = input.query.trim();
  if (trimmed.length > MAX_QUERY_LENGTH) {
    throw new ApiError(
      'validation',
      `Запрос слишком длинный (${trimmed.length} симв.). Максимум — ${MAX_QUERY_LENGTH} символов.`,
      { status: 422, field: 'query' },
    );
  }

  if (env.useMocks) {
    return mockSearch(input, signal);
  }

  const endpoint = MODALITIES[input.modality].endpoint;

  if (input.modality === 'text') {
    if (!trimmed) {
      throw new ApiError('validation', 'Введите непустой текстовый запрос.', {
        status: 422,
        field: 'query',
      });
    }

    return apiRequest<SearchResponse>(endpoint, {
      method: 'POST',
      headers: { ...await profileHeaders(input.profileId), 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: trimmed }),
      signal,
    });
  }

  if (input.modality === 'link') {
    const linkUrl = input.linkUrl?.trim();
    if (!linkUrl) {
      throw new ApiError('validation', 'Укажите ссылку на видеоролик.', {
        status: 422,
        field: 'url',
      });
    }

    return apiRequest<SearchResponse>(endpoint, {
      method: 'POST',
      headers: { ...await profileHeaders(input.profileId), 'Content-Type': 'application/json' },
      body: JSON.stringify({
        url: linkUrl,
        ...(trimmed ? { query: trimmed } : {}),
      }),
      signal,
    });
  }

  if (!input.file) {
    throw new ApiError(
      'validation',
      'Для мультимодального поиска необходимо прикрепить файл.',
      { status: 422, field: 'file' },
    );
  }

  const form = new FormData();
  form.append('file', input.file);
  if (trimmed) {
    form.append('query', trimmed);
  }

  return apiRequest<SearchResponse>(endpoint, {
    method: 'POST',
    headers: await profileHeaders(input.profileId),
    body: form,
    signal,
  });
}
