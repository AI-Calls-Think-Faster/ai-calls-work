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
    expectedSteps: [{ kind: 'json', label: 'Разбор в JSON-вектор' }],
  },
  image: {
    id: 'image',
    label: 'Фото',
    shortLabel: 'Фото',
    endpoint: '/search/image',
    accept: 'image/jpeg,image/png,image/webp,image/gif',
    expectedSteps: [
      { kind: 'vision', label: 'Vision-описание кадра' },
      { kind: 'llm', label: 'Модель сцены и контекста' },
      { kind: 'json', label: 'Упаковка в JSON-запрос' },
    ],
  },
  audio: {
    id: 'audio',
    label: 'Аудио',
    shortLabel: 'Аудио',
    endpoint: '/search/audio',
    accept: 'audio/mpeg,audio/mp3,audio/wav,audio/ogg,audio/webm,audio/mp4,audio/m4a,.mp3,.wav,.ogg,.m4a',
    expectedSteps: [
      { kind: 'whisper', label: 'Whisper-транскрибация' },
      { kind: 'llm', label: 'Модель описания фрагмента' },
      { kind: 'json', label: 'Упаковка в JSON-запрос' },
    ],
  },
  video: {
    id: 'video',
    label: 'Видео',
    shortLabel: 'Видео',
    endpoint: '/search/video',
    accept: 'video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov',
    expectedSteps: [
      { kind: 'whisper', label: 'Whisper-транскрибация речи' },
      { kind: 'vision', label: 'Vision-анализ ключевых кадров' },
      { kind: 'llm', label: 'Мультимодальная модель сцены' },
      { kind: 'json', label: 'Упаковка в JSON-запрос' },
    ],
  },
};

export const MEDIA_MODALITIES: Modality[] = ['image', 'audio', 'video'];

export function detectModalityFromFile(file: File): Exclude<Modality, 'text'> | null {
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
