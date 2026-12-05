export interface ExampleQueryChip {
  id: string;
  icon: string;
  label: string;
  query: string;
  tag?: string;
}

export const EXAMPLE_QUERIES: ExampleQueryChip[] = [
  {
    id: 'french-comedy',
    icon: '🇫🇷',
    label: 'Французские комедии',
    query: 'Французские комедии',
    tag: 'filters',
  },
  {
    id: 'fighter-jets',
    icon: '✈️',
    label: 'Фильмы про бои на истребителях',
    query: 'Фильмы про бои на истребителях',
    tag: 'semantic',
  },
  {
    id: 'it-evening',
    icon: '💻',
    label: 'Лёгкая комедия про айтишников для вечера с друзьями',
    query: 'Лёгкая комедия про айтишников для вечера с друзьями',
    tag: 'hybrid',
  },
  {
    id: 'comedy-90s-france',
    icon: '🎬',
    label: 'Комедия 1990-х, действие во Франции',
    query: 'Комедия 1990-х, действие во Франции',
    tag: 'hybrid',
  },
  {
    id: 'ambiguous-france',
    icon: '❓',
    label: 'Комедия во Франции',
    query: 'Комедия во Франции',
    tag: 'уточнение',
  },
  {
    id: 'before-1900',
    icon: '🕰️',
    label: 'Французская комедия до 1900 года',
    query: 'Французская комедия до 1900 года',
    tag: 'пусто',
  },
  {
    id: 'actor-unverified',
    icon: '🎭',
    label: 'Драма с участием Данилы Козловского',
    query: 'Драма с участием Данилы Козловского',
    tag: 'пробел',
  },
];
