import { env } from '../config/env';
import type { CatalogItem, CatalogTable, SearchResponse } from './types';

export interface IviMediaEnrichment {
  banner_url: string | null;
  poster: string | null;
  shots: string[];
  ivi_url: string | null;
  ivi_rating: number | null;
  synopsis: string | null;
}

export type IviEnrichmentMode = 'banner' | 'poster';

export type IviMediaTarget = Pick<
  CatalogItem,
  'table' | 'id' | 'poster' | 'banner_url' | 'shots' | 'ivi_url' | 'ivi_rating' | 'synopsis'
>;

interface IviPromoImage {
  content_format?: unknown;
  width?: unknown;
  height?: unknown;
  url?: unknown;
}

interface IviThumbEntry {
  type?: unknown;
  width?: unknown;
  height?: unknown;
  path?: unknown;
}

interface IviApiResult {
  title?: unknown;
  share_link?: unknown;
  ivi_rating_10?: unknown;
  description?: unknown;
  promo_images?: unknown;
  poster_originals?: unknown;
  thumbnails?: unknown;
}

interface StoredMediaEntry {
  ts: number;
  data: IviMediaEnrichment | null;
}

const CACHE_STORAGE_KEY = 'ivi-ai-media-cache-v1';
const CACHE_TTL_MS = 6 * 60 * 60 * 1000;
const CACHE_MAX_ENTRIES = 300;
const FETCH_TIMEOUT_MS = 6000;
const MAX_CONCURRENT_REQUESTS = 5;

const memoryCache = new Map<string, IviMediaEnrichment | null>();
const inflightCache = new Map<string, Promise<IviMediaEnrichment | null>>();
let storageHydrated = false;

let activeRequests = 0;
const pendingQueue: Array<() => void> = [];

function mediaKey(table: CatalogTable, id: number): string {
  return `${table}-${id}`;
}

function isHttpUrl(value: unknown): value is string {
  return typeof value === 'string' && /^https?:\/\//i.test(value);
}

function toPositiveNumber(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) {
    return value;
  }
  if (typeof value === 'string') {
    const parsed = Number(value);
    if (Number.isFinite(parsed) && parsed > 0) {
      return parsed;
    }
  }
  return null;
}

function compareBannerResolution(aWidth: number, bWidth: number): number {
  const rankBucket = (w: number): number => {
    if (w >= 1200 && w <= 2000) return 0;
    if (w > 2000) return 1;
    if (w >= 640) return 2;
    return 3;
  };

  const bucketA = rankBucket(aWidth);
  const bucketB = rankBucket(bWidth);
  if (bucketA !== bucketB) {
    return bucketA - bucketB;
  }

  if (bucketA === 0) {
    return Math.abs(aWidth - 1920) - Math.abs(bWidth - 1920);
  }
  if (bucketA === 1) {
    return aWidth - bWidth;
  }
  return bWidth - aWidth;
}

interface NormalizedPromoImage {
  format: string;
  width: number;
  height: number;
  url: string;
}

function normalizePromoImages(raw: unknown): NormalizedPromoImage[] {
  if (!Array.isArray(raw)) return [];
  const normalized: NormalizedPromoImage[] = [];
  for (const entry of raw) {
    if (!entry || typeof entry !== 'object') continue;
    const item = entry as IviPromoImage;
    if (!isHttpUrl(item.url)) continue;
    const width = toPositiveNumber(item.width);
    const height = toPositiveNumber(item.height);
    if (!width || !height) continue;
    const format = typeof item.content_format === 'string' ? item.content_format.trim() : '';
    normalized.push({ format, width, height, url: item.url });
  }
  return normalized;
}

function pickBannerUrl(promoImages: NormalizedPromoImage[]): string | null {
  const candidates = promoImages.filter((img) => {
    if (img.width <= img.height) return false;
    const aspect = img.width / img.height;
    return aspect >= 1.45 && aspect <= 2.2;
  });

  if (candidates.length === 0) return null;

  const tierOf = (img: NormalizedPromoImage): number => {
    const lower = img.format.toLowerCase();
    if (lower.startsWith('backgroundimage-')) return 0;
    if (/^poster-.*-clean$/i.test(lower)) return 1;
    if (/^poster-.*-title$/i.test(lower)) return 2;
    if (lower.startsWith('shots-')) return 3;
    if (!lower.startsWith('mobilepromo-') && img.width >= 640) return 4;
    return 5;
  };

  const valid = candidates.filter((img) => tierOf(img) < 5);
  if (valid.length === 0) return null;

  valid.sort((a, b) => {
    const tierDiff = tierOf(a) - tierOf(b);
    if (tierDiff !== 0) return tierDiff;
    return compareBannerResolution(a.width, b.width);
  });

  return valid[0]?.url ?? null;
}

function pickFromThumbList(raw: unknown, preferPromoType: boolean): string | null {
  if (!Array.isArray(raw)) return null;
  const candidates: Array<{ url: string; width: number; height: number; type: string }> = [];

  for (const entry of raw) {
    if (!entry || typeof entry !== 'object') continue;
    const item = entry as IviThumbEntry;
    if (!isHttpUrl(item.path)) continue;
    const width = toPositiveNumber(item.width) ?? 0;
    const height = toPositiveNumber(item.height) ?? 0;
    const type = typeof item.type === 'string' ? item.type : '';
    candidates.push({ url: item.path, width, height, type });
  }

  if (candidates.length === 0) return null;

  if (preferPromoType) {
    const promo = candidates.find(
      (c) => c.type === 'PromoImgImageFile' && (c.height === 0 || c.height > c.width),
    );
    if (promo) return promo.url;
  }

  const vertical = candidates.find((c) => c.height > c.width);
  return vertical?.url ?? candidates[0]?.url ?? null;
}

function pickPosterUrl(result: IviApiResult, promoImages: NormalizedPromoImage[]): string | null {
  const fromOriginals = pickFromThumbList(result.poster_originals, false);
  if (fromOriginals) return fromOriginals;

  const fromThumbs = pickFromThumbList(result.thumbnails, true);
  if (fromThumbs) return fromThumbs;

  const verticalPromos = promoImages.filter((img) => {
    if (img.height <= img.width) return false;
    const aspect = img.width / img.height;
    return aspect >= 0.55 && aspect <= 0.85;
  });

  if (verticalPromos.length === 0) return null;

  const posterTierOf = (img: NormalizedPromoImage): number => {
    const lower = img.format.toLowerCase();
    if (/^poster-.*-title$/i.test(lower)) return 0;
    if (lower.startsWith('promoposter-')) return 1;
    if (lower.startsWith('poster-')) return 2;
    return 3;
  };

  const valid = verticalPromos.filter((img) => posterTierOf(img) < 3);
  if (valid.length === 0) return null;

  valid.sort((a, b) => {
    const tierDiff = posterTierOf(a) - posterTierOf(b);
    if (tierDiff !== 0) return tierDiff;
    const inIdealA = a.width >= 600 && a.width <= 1300 ? 0 : 1;
    const inIdealB = b.width >= 600 && b.width <= 1300 ? 0 : 1;
    if (inIdealA !== inIdealB) return inIdealA - inIdealB;
    return Math.abs(a.width - 960) - Math.abs(b.width - 960);
  });

  return valid[0]?.url ?? null;
}

function pickShots(promoImages: NormalizedPromoImage[]): string[] {
  const seen = new Set<string>();
  const shots: string[] = [];

  for (const img of promoImages) {
    if (!img.format.toLowerCase().startsWith('shots-')) continue;
    if (img.width <= img.height) continue;
    if (seen.has(img.url)) continue;
    seen.add(img.url);
    shots.push(img.url);
  }

  return shots;
}

function parseRating10(value: unknown): number | null {
  if (typeof value === 'number') {
    return Number.isFinite(value) && value > 0 && value <= 10 ? value : null;
  }
  if (typeof value === 'string') {
    const normalized = value.trim().replace(',', '.');
    if (!normalized) return null;
    const parsed = Number(normalized);
    return Number.isFinite(parsed) && parsed > 0 && parsed <= 10 ? parsed : null;
  }
  return null;
}

function cleanDescription(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;

  const withoutTags = trimmed
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/<\/p>/gi, ' ')
    .replace(/<[^>]+>/g, ' ');

  const decoded = withoutTags
    .replace(/&nbsp;/gi, ' ')
    .replace(/&laquo;/gi, '«')
    .replace(/&raquo;/gi, '»')
    .replace(/&mdash;/gi, '—')
    .replace(/&ndash;/gi, '–')
    .replace(/&hellip;/gi, '…')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&amp;/gi, '&');

  const withoutPromoTail = decoded.replace(
    /\s*(?:Чтобы узнать продолжение|Приглашаем посмотреть|Смотреть онлайн)[\s\S]*$/i,
    '',
  );

  const collapsed = withoutPromoTail.replace(/\s+/g, ' ').trim();
  return collapsed || null;
}

function parseIviApiResult(payload: unknown): IviMediaEnrichment | null {
  if (!payload || typeof payload !== 'object' || !('result' in payload)) {
    return null;
  }

  const result = (payload as { result?: unknown }).result;
  if (!result || typeof result !== 'object') {
    return null;
  }

  const apiResult = result as IviApiResult;
  if (typeof apiResult.title !== 'string' || !apiResult.title.trim()) {
    return null;
  }

  const promoImages = normalizePromoImages(apiResult.promo_images);
  const banner_url = pickBannerUrl(promoImages);
  const poster = pickPosterUrl(apiResult, promoImages);
  const shots = pickShots(promoImages);
  const ivi_url = isHttpUrl(apiResult.share_link) ? apiResult.share_link : null;
  const ivi_rating = parseRating10(apiResult.ivi_rating_10);
  const synopsis = cleanDescription(apiResult.description);

  return {
    banner_url,
    poster,
    shots,
    ivi_url,
    ivi_rating,
    synopsis,
  };
}

function hydrateFromSessionStorage(): void {
  if (storageHydrated) return;
  storageHydrated = true;
  if (typeof window === 'undefined') return;

  try {
    const raw = window.sessionStorage.getItem(CACHE_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as Record<string, StoredMediaEntry>;
    if (!parsed || typeof parsed !== 'object') return;

    const now = Date.now();
    for (const [key, entry] of Object.entries(parsed)) {
      if (!entry || typeof entry !== 'object') continue;
      if (typeof entry.ts !== 'number' || now - entry.ts > CACHE_TTL_MS) continue;
      memoryCache.set(key, entry.data ?? null);
    }
  } catch {
    // Ignore sessionStorage read errors
  }
}

function persistToSessionStorage(key: string, data: IviMediaEnrichment | null): void {
  if (typeof window === 'undefined') return;

  try {
    const raw = window.sessionStorage.getItem(CACHE_STORAGE_KEY);
    const parsed: Record<string, StoredMediaEntry> =
      raw && typeof raw === 'string' ? (JSON.parse(raw) as Record<string, StoredMediaEntry>) : {};

    const now = Date.now();
    const nextStore: Record<string, StoredMediaEntry> = {};

    for (const [k, entry] of Object.entries(parsed)) {
      if (!entry || typeof entry !== 'object') continue;
      if (typeof entry.ts !== 'number' || now - entry.ts > CACHE_TTL_MS) continue;
      nextStore[k] = entry;
    }

    nextStore[key] = { ts: now, data };

    const entries = Object.entries(nextStore);
    if (entries.length > CACHE_MAX_ENTRIES) {
      entries.sort((a, b) => a[1].ts - b[1].ts);
      const trimmed = entries.slice(entries.length - CACHE_MAX_ENTRIES);
      window.sessionStorage.setItem(CACHE_STORAGE_KEY, JSON.stringify(Object.fromEntries(trimmed)));
      return;
    }

    window.sessionStorage.setItem(CACHE_STORAGE_KEY, JSON.stringify(nextStore));
  } catch {
    // Ignore sessionStorage write errors
  }
}

async function runWithConcurrency<T>(task: () => Promise<T>): Promise<T> {
  if (activeRequests >= MAX_CONCURRENT_REQUESTS) {
    await new Promise<void>((resolve) => {
      pendingQueue.push(resolve);
    });
  }

  activeRequests += 1;
  try {
    return await task();
  } finally {
    activeRequests -= 1;
    const next = pendingQueue.shift();
    if (next) next();
  }
}

export function getCachedIviMedia(
  table: CatalogTable,
  id: number,
): IviMediaEnrichment | null | undefined {
  if (!env.enableIviMedia) {
    return null;
  }
  hydrateFromSessionStorage();
  const key = mediaKey(table, id);
  if (!memoryCache.has(key)) {
    return undefined;
  }
  return memoryCache.get(key) ?? null;
}

export async function fetchIviMedia(
  table: CatalogTable,
  id: number,
): Promise<IviMediaEnrichment | null> {
  if (!env.enableIviMedia) {
    return null;
  }

  hydrateFromSessionStorage();
  const key = mediaKey(table, id);
  if (memoryCache.has(key)) {
    return memoryCache.get(key) ?? null;
  }

  const inflight = inflightCache.get(key);
  if (inflight) {
    return inflight;
  }

  const endpoint = table === 'movie' ? 'videoinfo/v6' : 'compilationinfo/v5';
  const url = `${env.iviApiBaseUrl}/${endpoint}/?id=${encodeURIComponent(String(id))}&app_version=870`;

  const promise = runWithConcurrency(async () => {
    const controller = new AbortController();
    const timer = globalThis.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);

    try {
      const response = await fetch(url, {
        method: 'GET',
        signal: controller.signal,
      });

      if (!response.ok) {
        return null;
      }

      const payload: unknown = await response.json();
      const parsed = parseIviApiResult(payload);
      memoryCache.set(key, parsed);
      persistToSessionStorage(key, parsed);
      return parsed;
    } catch {
      return null;
    } finally {
      globalThis.clearTimeout(timer);
      inflightCache.delete(key);
    }
  });

  inflightCache.set(key, promise);
  return promise;
}

export function needsCanonicalIviUrl(item: Pick<IviMediaTarget, 'table' | 'ivi_url'>): boolean {
  if (!item.ivi_url) return true;
  if (item.table === 'compilation' && /\/watch\/\d+(?:-series)?\/?$/i.test(item.ivi_url)) {
    return true;
  }
  return false;
}

export function needsIviEnrichment(
  item: IviMediaTarget,
  mode: IviEnrichmentMode,
  forceImageFallback = false,
): boolean {
  if (!env.enableIviMedia) return false;
  if (forceImageFallback) return true;
  if (needsCanonicalIviUrl(item)) return true;
  if (mode === 'banner') return !item.banner_url;
  return !item.poster;
}

export function mergeIviMedia<T extends IviMediaTarget>(
  item: T,
  media: IviMediaEnrichment | null | undefined,
  options?: { replaceBrokenPoster?: boolean; replaceBrokenBanner?: boolean },
): T {
  if (!media) return item;

  const nextPoster =
    !item.poster || (options?.replaceBrokenPoster && media.poster && media.poster !== item.poster)
      ? media.poster ?? item.poster
      : item.poster;

  const nextBanner = options?.replaceBrokenBanner
    ? media.banner_url ?? item.banner_url
    : item.banner_url ?? media.banner_url;

  const hasShots = Array.isArray(item.shots) && item.shots.length > 0;
  const nextShots = hasShots ? item.shots : media.shots.length > 0 ? media.shots : item.shots;

  const nextUrl =
    needsCanonicalIviUrl(item) && media.ivi_url ? media.ivi_url : item.ivi_url;

  const nextRating =
    item.ivi_rating !== null && item.ivi_rating !== undefined
      ? item.ivi_rating
      : media.ivi_rating;

  const nextSynopsis = item.synopsis ? item.synopsis : media.synopsis;

  if (
    nextPoster === item.poster &&
    (nextBanner ?? null) === (item.banner_url ?? null) &&
    nextShots === item.shots &&
    nextUrl === item.ivi_url &&
    nextRating === item.ivi_rating &&
    nextSynopsis === item.synopsis
  ) {
    return item;
  }

  return {
    ...item,
    poster: nextPoster,
    banner_url: nextBanner,
    shots: nextShots,
    ivi_url: nextUrl,
    ivi_rating: nextRating,
    synopsis: nextSynopsis,
  };
}

// Warm artwork for subsequent result pages while the current cards are visible.
export function preloadResultArtwork({ items, unverified_items }: SearchResponse): () => void {
  let cancelled = false;
  async function preload(item: CatalogItem, mode: IviEnrichmentMode) {
    const media = needsIviEnrichment(item, mode) ? await fetchIviMedia(item.table, item.id) : null;
    if (cancelled) return;
    const card = mergeIviMedia(item, media);
    const url = mode === 'banner'
      ? card.banner_url || card.shots?.[0] || card.poster
      : card.poster || card.banner_url || card.shots?.[0];
    if (url) {
      const image = new Image();
      image.fetchPriority = 'low';
      image.src = url;
    }
  }
  items.forEach((item, index) => void preload(item, index === 0 ? 'banner' : 'poster'));
  unverified_items.forEach((item) => void preload(item, 'poster'));
  return () => { cancelled = true; };
}
