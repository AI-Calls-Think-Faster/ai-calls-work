import type { Modality, PipelineStep } from '../api/types';

export interface ModalityConfig {
  id: Modality;
  label: string;
  shortLabel: string;
  endpoint: string;
  accept: string;
  expectedSteps: Array<Pick<PipelineStep, 'kind' | 'label'>>;
}

export const MODALITIES: Record<Modality, ModalityConfig> = {
  text: {
    id: 'text',
    label: 'Текст',
    shortLabel: 'Текст',
    endpoint: '/search/text',
    accept: '',
    expectedSteps: [],
  },
  image: {
    id: 'image',
    label: 'Фото',
    shortLabel: 'Фото',
    endpoint: '/search/image',
    accept: 'image/jpeg,image/png,image/webp,image/gif',
    expectedSteps: [
      { kind: 'vision', label: 'Анализ кадра' },
      { kind: 'llm', label: 'Понимание сцены и контекста' },
    ],
  },
  audio: {
    id: 'audio',
    label: 'Аудио',
    shortLabel: 'Аудио',
    endpoint: '/search/audio',
    accept: 'audio/mpeg,audio/mp3,audio/wav,audio/ogg,audio/webm,audio/mp4,audio/m4a,.mp3,.wav,.ogg,.m4a',
    expectedSteps: [
      { kind: 'whisper', label: 'Распознавание речи' },
      { kind: 'llm', label: 'Выделение условий запроса' },
    ],
  },
  video: {
    id: 'video',
    label: 'Видео',
    shortLabel: 'Видео',
    endpoint: '/search/video',
    accept: 'video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov',
    expectedSteps: [
      { kind: 'whisper', label: 'Распознавание речи и диалогов' },
      { kind: 'vision', label: 'Анализ ключевых кадров' },
      { kind: 'llm', label: 'Определение фильма по фрагменту' },
    ],
  },
  link: {
    id: 'link',
    label: 'Ссылка',
    shortLabel: 'Ссылка',
    endpoint: '/search/link',
    accept: '',
    expectedSteps: [
      { kind: 'link', label: 'Загрузка ролика по ссылке' },
      { kind: 'whisper', label: 'Распознавание речи из дорожки' },
      { kind: 'vision', label: 'Поиск совпадений по ключевым кадрам' },
    ],
  },
};

export const MEDIA_MODALITIES: Modality[] = ['image', 'audio', 'video'];

export type VideoPlatform = 'TikTok' | 'YouTube Shorts' | 'VK Видео' | 'Видеоссылка';

export interface DetectedVideoLink {
  url: string;
  rawUrl: string;
  platform: VideoPlatform;
}

const KNOWN_VIDEO_DOMAINS: Array<{ pattern: RegExp; platform: VideoPlatform }> = [
  { pattern: /(^|\.)tiktok\.com$/i, platform: 'TikTok' },
  { pattern: /(^|\.)vm\.tiktok\.com$/i, platform: 'TikTok' },
  { pattern: /(^|\.)vt\.tiktok\.com$/i, platform: 'TikTok' },
  { pattern: /(^|\.)youtube\.com$/i, platform: 'YouTube Shorts' },
  { pattern: /(^|\.)youtu\.be$/i, platform: 'YouTube Shorts' },
  { pattern: /(^|\.)vk\.com$/i, platform: 'VK Видео' },
  { pattern: /(^|\.)vkvideo\.ru$/i, platform: 'VK Видео' },
];

export function detectVideoLink(rawText: string, allowAnyHttp = false): DetectedVideoLink | null {
  const trimmed = rawText.trim();
  if (!trimmed) return null;

  const urlMatch = trimmed.match(/https?:\/\/[^\s]+/i);
  if (!urlMatch) return null;

  try {
    const parsed = new URL(urlMatch[0]);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null;
    }

    const host = parsed.hostname.toLowerCase();
    for (const rule of KNOWN_VIDEO_DOMAINS) {
      if (rule.pattern.test(host)) {
        if (host.includes('youtube.com') && !parsed.pathname.includes('/shorts') && !allowAnyHttp) {
          return { url: parsed.toString(), rawUrl: urlMatch[0], platform: 'YouTube Shorts' };
        }
        return { url: parsed.toString(), rawUrl: urlMatch[0], platform: rule.platform };
      }
    }

    if (allowAnyHttp) {
      return { url: parsed.toString(), rawUrl: urlMatch[0], platform: 'Видеоссылка' };
    }
  } catch {
    return null;
  }

  return null;
}

export function detectModalityFromFile(file: File): Exclude<Modality, 'text' | 'link'> | null {
  const type = file.type.toLowerCase();
  const name = file.name.toLowerCase();

  if (type.startsWith('image/') || /\.(jpg|jpeg|png|webp|gif|bmp)$/.test(name)) {
    return 'image';
  }
  if (type.startsWith('audio/') || /\.(mp3|wav|ogg|m4a|flac|aac)$/.test(name)) {
    return 'audio';
  }
  if (type.startsWith('video/') || /\.(mp4|webm|mov|mkv|avi)$/.test(name)) {
    return 'video';
  }
  return null;
}
