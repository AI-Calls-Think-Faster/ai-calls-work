function parseBool(value: string | undefined, fallback: boolean): boolean {
  if (value === undefined || value === '') return fallback;
  return value.toLowerCase() === 'true';
}

function parsePositiveNumber(value: string | undefined, fallback: number): number {
  if (!value) return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
}

export const env = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, ''),
  enableIviMedia: parseBool(import.meta.env.VITE_ENABLE_IVI_MEDIA, true),
  iviApiBaseUrl: (import.meta.env.VITE_IVI_API_BASE_URL || 'https://api.ivi.ru/mobileapi').replace(/\/+$/, ''),
  // Моки только в `npm run dev`: сборка для стенда всегда ходит в API, что бы ни лежало в окружении.
  useMocks: import.meta.env.DEV && parseBool(import.meta.env.VITE_USE_MOCKS, true),
  mockLatencyMs: parsePositiveNumber(import.meta.env.VITE_MOCK_LATENCY_MS, 900),
  maxQueryLength: parsePositiveNumber(import.meta.env.VITE_MAX_QUERY_LENGTH, 4000),
  maxUploadMb: import.meta.env.VITE_MAX_UPLOAD_BYTES
    ? parsePositiveNumber(import.meta.env.VITE_MAX_UPLOAD_BYTES, 209715200) / (1024 * 1024)
    : parsePositiveNumber(import.meta.env.VITE_MAX_UPLOAD_MB, 200),
  voiceMaxSeconds: Math.max(5, parsePositiveNumber(import.meta.env.VITE_VOICE_MAX_SECONDS, 60)),
} as const;
