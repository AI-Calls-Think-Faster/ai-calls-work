import type { CatalogItem, Condition, Evidence, Route } from '../api/types';

export const ROUTE_LABELS: Record<Route, { title: string; badge: string; description: string }> = {
  filters: {
    title: 'Фильтры',
    badge: 'filters',
    description: 'Точный поиск по полям каталога без дорогих смысловых вызовов',
  },
  semantic: {
    title: 'Смысловой',
    badge: 'semantic',
    description: 'Поиск по сюжету, настроению и визуальным/сценарным мотивам',
  },
  hybrid: {
    title: 'Гибридный',
    badge: 'hybrid',
    description: 'Сначала жёсткие фильтры по каталогу, затем смысловое ранжирование',
  },
};

export const CONTENT_TYPE_LABELS: Record<CatalogItem['content_type'], string> = {
  film: 'Фильм',
  series: 'Сериал',
};

export const CONTENT_TYPE_BADGE: Record<CatalogItem['content_type'], string> = {
  film: 'фильм',
  series: 'сериал Иви',
};

export const CONDITION_KIND_LABELS: Record<Condition['kind'], string> = {
  filter: 'Обязательное условие',
  semantic: 'Смысловое условие',
  exclude: 'Исключение',
  preference: 'Предпочтение',
};

export const EVIDENCE_SOURCE_LABELS: Record<Evidence['source'], string> = {
  catalog: 'Каталог Иви',
  enrichment: 'Источник обогащения',
};
