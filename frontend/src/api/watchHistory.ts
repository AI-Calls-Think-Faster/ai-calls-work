import { env } from '../config/env';
import { authorizedRequest } from './profileSession';
import { itemKey } from '../utils/keys';
import { apiRequest } from './client';
import { CATALOG_LIST, CATALOG_POOL } from './mock/fixtures';
import type {
  CatalogItem,
  CatalogTable,
  CatalogTitleSuggestion,
  WatchHistoryEntry,
} from './types';

const WATCH_HISTORY_STORAGE_KEY = 'ivi-ai-watch-history-v3';

type StoredHistoryMap = Record<string, WatchHistoryEntry[]>;

function readMockHistoryStore(): StoredHistoryMap {
  if (typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(WATCH_HISTORY_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as StoredHistoryMap;
      if (parsed && typeof parsed === 'object') {
        return parsed;
      }
    }
  } catch {
    // Ignore storage read errors
  }

  const seeded: StoredHistoryMap = {
    'profile-a': [
      {
        ...CATALOG_POOL.brother1997,
        added_at: '2026-12-05T09:10:00.000Z',
      },
      {
        ...CATALOG_POOL.intouchables2011,
        added_at: '2026-12-04T19:30:00.000Z',
      },
    ],
    'profile-b': [],
  };

  try {
    window.localStorage.setItem(WATCH_HISTORY_STORAGE_KEY, JSON.stringify(seeded));
  } catch {
    // Ignore storage write errors
  }

  return seeded;
}

function writeMockHistoryStore(store: StoredHistoryMap): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(WATCH_HISTORY_STORAGE_KEY, JSON.stringify(store));
  } catch {
    // Ignore storage write errors
  }
}

function toSuggestion(item: CatalogItem): CatalogTitleSuggestion {
  return {
    key: { table: item.table, id: item.id },
    title: item.title,
    content_type: item.content_type,
    years: item.years,
    poster: item.poster,
    banner_url: item.banner_url ?? null,
    origin_country: item.origin_country,
    item,
  };
}

/**
 * Поиск по названиям каталога для добавления в историю просмотров.
 * Соответствует `GET /api/v1/catalog/titles?q=...&limit=...` из `06-watch-history.md`.
 */
export async function searchCatalogTitles(
  q: string,
  limit = 12,
  signal?: AbortSignal,
): Promise<CatalogTitleSuggestion[]> {
  const trimmed = q.trim();

  if (!env.useMocks) {
    const params = new URLSearchParams({
      q: trimmed,
      limit: String(limit),
    });
    const res = await apiRequest<{ items: CatalogTitleSuggestion[] }>(
      `/catalog/titles?${params.toString()}`,
      { method: 'GET', signal },
    );
    return res.items ?? [];
  }

  const normalized = trimmed.toLowerCase();
  const matched = normalized
    ? CATALOG_LIST.filter(
        (item) =>
          item.title.toLowerCase().includes(normalized) ||
          String(item.id) === normalized ||
          itemKey(item).toLowerCase().includes(normalized),
      )
    : CATALOG_LIST;

  return matched.slice(0, limit).map(toSuggestion);
}

/**
 * Список просмотренных позиций активного профиля.
 * Соответствует `GET /api/v1/me/watch-history` из `06-watch-history.md`.
 */
export async function getWatchHistory(
  profileId: string,
  signal?: AbortSignal,
): Promise<WatchHistoryEntry[]> {
  if (!env.useMocks) {
    const items: WatchHistoryEntry[] = [];
    let cursor: string | null = null;
    do {
      const suffix: string = cursor ? '?' + new URLSearchParams({ cursor }) : '';
      const page: { items: WatchHistoryEntry[]; next_cursor: string | null } =
        await authorizedRequest(
          profileId,
          '/me/watch-history' + suffix,
          { signal },
          { optionalAuth: false },
        );
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return items;
  }

  const store = readMockHistoryStore();
  const list = store[profileId] ?? [];
  return [...list].sort((a, b) => b.added_at.localeCompare(a.added_at));
}

/**
 * Добавление позиции в историю просмотров профиля по составному ключу `(table, id)`.
 * Соответствует `PUT /api/v1/me/watch-history/{table}/{id}`.
 */
export async function addToWatchHistory(
  profileId: string,
  item: CatalogItem,
): Promise<WatchHistoryEntry[]> {
  if (!env.useMocks) {
    await authorizedRequest<null>(
      profileId,
      `/me/watch-history/${item.table}/${item.id}`,
      { method: 'PUT' },
      { optionalAuth: false },
    );
    return getWatchHistory(profileId);
  }

  const store = readMockHistoryStore();
  const current = store[profileId] ?? [];
  const key = itemKey(item);
  const filtered = current.filter((entry) => itemKey(entry) !== key);
  const nextEntry: WatchHistoryEntry = {
    ...item,
    added_at: new Date().toISOString(),
  };
  const nextList = [nextEntry, ...filtered];
  store[profileId] = nextList;
  writeMockHistoryStore(store);
  return nextList;
}

/**
 * Удаление позиции из истории просмотров профиля по составному ключу `(table, id)`.
 * Соответствует `DELETE /api/v1/me/watch-history/{table}/{id}`.
 */
export async function removeFromWatchHistory(
  profileId: string,
  table: CatalogTable,
  id: number,
): Promise<WatchHistoryEntry[]> {
  if (!env.useMocks) {
    await authorizedRequest<null>(
      profileId,
      `/me/watch-history/${table}/${id}`,
      { method: 'DELETE' },
      { optionalAuth: false },
    );
    return getWatchHistory(profileId);
  }

  const store = readMockHistoryStore();
  const current = store[profileId] ?? [];
  const targetKey = `${table}-${id}`;
  const nextList = current.filter((entry) => itemKey(entry) !== targetKey);
  store[profileId] = nextList;
  writeMockHistoryStore(store);
  return nextList;
}
