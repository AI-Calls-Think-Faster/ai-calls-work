import type { InputAnalysis } from '../api/types';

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

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return '—';
  }
  const rounded = Math.round(value);
  return String(rounded).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00A0');
}

export function getMediaSummary(analysis: InputAnalysis | null | undefined): string | null {
  if (!analysis || analysis.modality === 'text') {
    return null;
  }

  const directSummary = analysis.summary?.trim();
  if (directSummary) {
    return directSummary;
  }

  const contextParts: string[] = [];
  const mediaContext = analysis.media_context?.trim();
  const extractedText = analysis.extracted_text?.trim();

  if (mediaContext) {
    contextParts.push(mediaContext);
  }
  if (extractedText && extractedText !== mediaContext) {
    contextParts.push(extractedText);
  }
  if (contextParts.length > 0) {
    return contextParts.join(' ');
  }

  const steps = analysis.steps ?? [];
  if (steps.length === 0) {
    return null;
  }

  const nonLinkSteps = steps.filter((step) => step.kind !== 'link' && step.output.trim());
  const selectedSteps = nonLinkSteps.length > 0 ? nonLinkSteps : steps.filter((step) => step.output.trim());

  const priorityOrder: Record<string, number> = {
    vision: 0,
    whisper: 1,
    llm: 2,
    link: 3,
  };

  const ordered = [...selectedSteps].sort(
    (a, b) => (priorityOrder[a.kind] ?? 9) - (priorityOrder[b.kind] ?? 9),
  );

  const uniqueOutputs: string[] = [];
  for (const step of ordered) {
    const text = step.output.trim();
    if (text && !uniqueOutputs.includes(text)) {
      uniqueOutputs.push(text);
    }
  }

  return uniqueOutputs.length > 0 ? uniqueOutputs.join(' ') : null;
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
