import type {
  CatalogItem,
  Condition,
  Evidence,
  Intent,
  Route,
  WatchHistoryStatus,
} from '../api/types';

export const INTENT_LABELS: Record<Intent, { title: string; badge: string; description: string }> = {
  recommend: {
    title: 'Подбор',
    badge: 'recommend',
    description: 'Рекомендация фильмов и сериалов по критериям, жанру или настроению',
  },
  identify: {
    title: 'Поиск по фрагменту',
    badge: 'identify',
    description: 'Определение конкретного фильма по кадру, ролику или описанию сцены',
  },
};

export const ROUTE_LABELS: Record<Route, { title: string; badge: string; description: string }> = {
  filters: {
    title: 'По базе каталога',
    badge: 'filters',
    description: 'Точный подбор по структурированным фильтрам каталога без смысловых вызовов',
  },
  semantic: {
    title: 'По сюжету и смыслу',
    badge: 'semantic',
    description: 'Смысловой поиск по сюжету, атмосфере, кадрам и описаниям сцен',
  },
  hybrid: {
    title: 'Фильтры + смысл',
    badge: 'hybrid',
    description: 'Отбор по обязательным фильтрам, затем смысловое ранжирование',
  },
};

export const WATCH_HISTORY_STATUS_LABELS: Record<
  WatchHistoryStatus,
  { title: string; hint: string }
> = {
  applied: {
    title: 'Учтена (исключено просмотренное)',
    hint: 'Просмотренные позиции убраны до отбора top-K',
  },
  empty: {
    title: 'Пустая или без профиля',
    hint: 'Список просмотренного пуст или профиль не выбран',
  },
  skipped: {
    title: 'Пропущена для прямого поиска',
    hint: 'При поиске по названию или фрагменту просмотренные фильмы остаются доступны',
  },
  unavailable: {
    title: 'Источник истории недоступен',
    hint: 'Показана базовая выдача без исключения просмотренного',
  },
};

export const CONTENT_TYPE_LABELS: Record<CatalogItem['content_type'], string> = {
  film: 'Фильм',
  series: 'Сериал',
};

export const CONTENT_TYPE_BADGE: Record<CatalogItem['content_type'], string> = {
  film: 'фильм',
  series: 'сериал',
};

export const CONDITION_KIND_LABELS: Record<Condition['kind'], string> = {
  filter: 'Обязательное условие',
  semantic: 'Сюжет и настроение',
  exclude: 'Исключение',
  preference: 'Предпочтение',
};

export const EVIDENCE_SOURCE_LABELS: Record<Evidence['source'], string> = {
  catalog: 'Описание Иви',
  enrichment: 'Внешний источник',
};
