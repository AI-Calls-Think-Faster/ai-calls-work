export function formatRating(rating: number | null): string | null {
  if (rating === null || !Number.isFinite(rating)) {
    return null;
  }
  return rating.toFixed(1).replace('.', ',');
}

export function formatAge(age: number | null): string | null {
  if (age === null || !Number.isFinite(age)) {
    return null;
  }
  return `${age}+`;
}

export function formatMs(ms: number | null): string {
  if (ms === null || !Number.isFinite(ms)) {
    return '—';
  }
  if (ms < 1000) {
    return `${Math.round(ms)} мс`;
  }
  return `${(ms / 1000).toFixed(2).replace('.', ',')} с`;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1).replace('.', ',')} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} МБ`;
}

/** Длительность записи: 0:07, 1:05. */
export function formatDuration(ms: number): string {
  const s = Math.max(0, Math.round((ms || 0) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}
