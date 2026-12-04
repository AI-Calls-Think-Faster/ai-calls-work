export interface NavItem {
  id: string;
  label: string;
  active?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'my-ivi', label: 'Мой Иви' },
  { id: 'movies', label: 'Фильмы' },
  { id: 'series', label: 'Сериалы' },
  { id: 'kids', label: 'Детям' },
  { id: 'tv', label: 'ТВ' },
  { id: 'show', label: 'Шоу' },
  { id: 'bloggers', label: 'Блогеры' },
  { id: 'sport', label: 'Спорт' },
  { id: 'ai-search', label: 'AI Поиск', active: true },
];
