export interface ExampleQueryChip {
  id: string;
  label: string;
  query: string;
}

export const EXAMPLE_QUERIES: ExampleQueryChip[] = [
  {
    id: 'french-comedy',
    label: 'Французские комедии',
    query: 'Французские комедии',
  },
  {
    id: 'fighter-jets',
    label: 'Фильмы про бои на истребителях',
    query: 'Фильмы про бои на истребителях',
  },
  {
    id: 'it-evening',
    label: 'Лёгкая комедия про айтишников на вечер',
    query: 'Лёгкая комедия про айтишников на вечер',
  },
  {
    id: 'comedy-90s-france',
    label: 'Комедия 1990-х, действие во Франции',
    query: 'Комедия 1990-х, действие во Франции',
  },
  {
    id: 'ambiguous-france',
    label: 'Комедия во Франции',
    query: 'Комедия во Франции',
  },
  {
    id: 'title-striped-trip',
    label: 'Полосатый рейс',
    query: 'Полосатый рейс',
  },
  {
    id: 'title-crew',
    label: 'Экипаж',
    query: 'Экипаж',
  },
];
