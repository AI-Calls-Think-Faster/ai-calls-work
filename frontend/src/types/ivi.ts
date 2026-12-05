export * from '../api/types';
import type { CatalogTable } from '../api/types';

/**
 * Ответ `GET /api/v1/health` (`backend/src/web/schemas/health.py`).
 */
export interface HealthResponse {
  healthy: boolean;
}

/**
 * Тело запроса `POST /api/v1/search/text` (`backend/src/web/schemas/search.py`).
 */
export interface TextSearchRequest {
  query: string;
}

/**
 * Элемент списка ошибок валидации FastAPI (`422 Unprocessable Entity`).
 */
export interface ValidationErrorItem {
  type: string;
  loc: Array<string | number>;
  msg: string;
  input?: unknown;
}

/**
 * Структурированные фильтры каталога (`SearchFilters` в `backend/src/web/schemas/search.py`).
 */
export interface BackendSearchFilters {
  title: string | null;
  content_type: CatalogTable | null;
  genres: string[];
  categories: string[];
  origin_country: string[];
  year_from: number | null;
  year_to: number | null;
  age_max: number | null;
  rating_min: number | null;
}

/**
 * Разобранный запрос (`SearchQuery` в `backend/src/web/schemas/search.py`).
 */
export interface BackendSearchQuery {
  filters: BackendSearchFilters;
  required_semantic: string[];
  excluded_semantic: string[];
  preferences: string[];
}
