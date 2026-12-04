import { env } from '../../config/env';
import { ApiError } from '../client';
import type {
  InputAnalysis,
  Modality,
  PipelineStep,
  ResultItem,
  SearchInput,
  SearchResponse,
  UnverifiedItem,
} from '../types';
import { CATALOG_POOL } from './fixtures';

function delayWithAbort(ms: number, signal?: AbortSignal): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }

    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);

    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };

    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function buildInputAnalysis(
  modality: Modality,
  query: string,
  file: File | null,
  structuredQuery: Record<string, unknown>,
): InputAnalysis {
  const fileLabel = file ? file.name : 'демо-фрагмент';

  if (modality === 'image') {
    const steps: PipelineStep[] = [
      {
        kind: 'vision',
        label: 'Vision-описание кадра',
        status: 'done',
        output: `Изображение (${fileLabel}): реактивные истребители в плотном вираже над облаками, кабина пилота в тёплом контровом свете.`,
        ms: 210,
      },
      {
        kind: 'llm',
        label: 'Модель сцены и контекста',
        status: 'done',
        output: query
          ? `Синтез с подписью пользователя «${query}»: требуется фильм о воздушных боях и военных лётчиках.`
          : 'Запрос пользователя не задан — сформирован смысловой профиль: воздушные бои на истребителях, фронтовая эскадрилья или авиационный экшен.',
        ms: 145,
      },
      {
        kind: 'json',
        label: 'Упаковка в JSON-запрос',
        status: 'done',
        output: 'Собран нормализованный SearchQuery для маршрутизатора.',
        ms: 18,
      },
    ];
    return { modality, steps, structured_query: structuredQuery };
  }

  if (modality === 'audio') {
    const steps: PipelineStep[] = [
      {
        kind: 'whisper',
        label: 'Whisper-транскрибация',
        status: 'done',
        output: `Расшифровка (${fileLabel}): «Хочется что-нибудь лёгкое и тёплое на вечер с друзьями, про айтишников или смешные недоразумения, но не слишком серьёзное».`,
        ms: 260,
      },
      {
        kind: 'llm',
        label: 'Модель описания фрагмента',
        status: 'done',
        output: query
          ? `Объединение транскрипта и уточнения «${query}»: комедийный настрой, лёгкая атмосфера компании.`
          : 'Извлечены жанровые предпочтения (комедии) и тональность (лёгкий вечерний просмотр).',
        ms: 130,
      },
      {
        kind: 'json',
        label: 'Упаковка в JSON-запрос',
        status: 'done',
        output: 'Собран нормализованный SearchQuery для маршрутизатора.',
        ms: 16,
      },
    ];
    return { modality, steps, structured_query: structuredQuery };
  }

  if (modality === 'video') {
    const steps: PipelineStep[] = [
      {
        kind: 'whisper',
        label: 'Whisper-транскрибация речи',
        status: 'done',
        output: `Аудиодорожка (${fileLabel}): «Ведущий заходит в атаку, прикрываю хвост! Машина уходит в облака!»`,
        ms: 290,
      },
      {
        kind: 'vision',
        label: 'Vision-анализ ключевых кадров',
        status: 'done',
        output: 'Кадры 00:02–00:09: винтовой и реактивный самолёты в небе, трассирующие очереди, крупный план шлемофона пилота.',
        ms: 340,
      },
      {
        kind: 'llm',
        label: 'Мультимодальная модель сцены',
        status: 'done',
        output: query
          ? `Учтена заметка «${query}»: воздушный бой и лётное братство.`
          : 'Сведён аудиоконтекст и видеоряд: фильмы про бои на истребителях и военных лётчиков.',
        ms: 175,
      },
      {
        kind: 'json',
        label: 'Упаковка в JSON-запрос',
        status: 'done',
        output: 'Собран нормализованный SearchQuery для маршрутизатора.',
        ms: 21,
      },
    ];
    return { modality, steps, structured_query: structuredQuery };
  }

  return {
    modality: 'text',
    steps: [
      {
        kind: 'json',
        label: 'Разбор текста в JSON-вектор',
        status: 'done',
        output: `Текстовый запрос «${query}» разложен на структурированные фильтры и смысловые признаки.`,
        ms: 24,
      },
    ],
    structured_query: structuredQuery,
  };
}

function makeRequestId(seed: string): string {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0;
  }
  return `req_${hash.toString(16).padStart(8, '0')}`;
}

function scenarioEmptyBefore1900(input: SearchInput): SearchResponse {
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: ['Комедии'],
      categories: [],
      origin_country: ['Франция'],
      year_from: null,
      year_to: 1899,
      age_max: null,
      rating_min: null,
    },
    required_semantic: [],
    excluded_semantic: [],
    preferences: [],
  };

  return {
    request_id: makeRequestId(input.query + input.enrichment),
    query: input.query,
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [
        {
          id: 'f-country',
          kind: 'filter',
          field: 'origin_country',
          label: 'Страна',
          value: 'Франция',
          source_phrase: 'Французская',
        },
        {
          id: 'f-genre',
          kind: 'filter',
          field: 'genres',
          label: 'Жанр',
          value: 'Комедии',
          source_phrase: 'комедия',
        },
        {
          id: 'f-year',
          kind: 'filter',
          field: 'year_to',
          label: 'Годы',
          value: 'до 1899 включительно',
          source_phrase: 'до 1900 года',
        },
      ],
      semantic_conditions: [],
      excluded: [],
      preferences: [],
      assumptions: [],
    },
    clarification: null,
    items: [],
    unverified_items: [],
    empty_reason:
      'Ни одна французская комедия в каталоге не вышла до 1900 года: фильтры страна=Франция, жанр=Комедии, год≤1899 дали 0 кандидатов.',
    trace: {
      route: 'filters',
      route_reason:
        'Все условия запроса (страна производства, жанр, верхняя граница года) проверяются строго по полям SQLite-каталога.',
      filters_applied: [
        { field: 'origin_country', label: 'Страна', value: 'Франция' },
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
        { field: 'year_to', label: 'Год ≤', value: '1899' },
      ],
      candidates_total: 5000,
      candidates_after_filter: 0,
      semantic_calls: 0,
      total_ms: 19,
      semantic_ms: 0,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, structured),
  };
}

function scenarioUnverifiedActor(input: SearchInput): SearchResponse {
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: ['Драмы'],
      categories: [],
      origin_country: [],
      year_from: null,
      year_to: null,
      age_max: null,
      rating_min: null,
    },
    required_semantic: ['Участие актёра из запроса'],
    excluded_semantic: [],
    preferences: [],
  };

  const unverified: UnverifiedItem[] = [
    {
      ...CATALOG_POOL.soulless2012,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр: Драмы',
          text: 'Подтверждено по полю genres каталога Иви.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#6103',
              url: null,
              quote: 'genres: ["Драмы"], origin_country: ["Россия"], year: 2012',
            },
          ],
        },
      ],
      missing: ['Не подтверждено участие актёра: состава нет в каталоге и подключённых источниках'],
    },
    {
      ...CATALOG_POOL.legend17,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр: Драмы',
          text: 'Подтверждено по полю genres каталога Иви (постер в дампе отсутствует).',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#6118',
              url: null,
              quote: 'genres: ["Драмы", "Спорт"], poster: null',
            },
          ],
        },
      ],
      missing: ['Не подтверждено участие актёра: состава нет в каталоге и подключённых источниках'],
    },
  ];

  return {
    request_id: makeRequestId(input.query + input.enrichment),
    query: input.query,
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [
        {
          id: 'f-genre',
          kind: 'filter',
          field: 'genres',
          label: 'Жанр',
          value: 'Драмы',
          source_phrase: 'Драма',
        },
      ],
      semantic_conditions: [
        {
          id: 's-actor',
          kind: 'semantic',
          field: 'cast',
          label: 'Актёр',
          value: 'Участие указанного актёра (обязательное условие)',
          source_phrase: input.query,
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: [
        'В дампе Иви нет отдельной таблицы актёрского состава; без подтверждения в источниках кандидаты не попадают в основную выдачу.',
      ],
    },
    clarification: null,
    items: [],
    unverified_items: unverified,
    empty_reason: null,
    trace: {
      route: 'hybrid',
      route_reason:
        'Жанр проверяется по каталогу, но участие актёра требует внешнего подтверждения и не может быть доказано по синопсису.',
      filters_applied: [{ field: 'genres', label: 'Жанр', value: 'Драмы' }],
      candidates_total: 5000,
      candidates_after_filter: 418,
      semantic_calls: 2,
      total_ms: 480,
      semantic_ms: 412,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, structured),
  };
}

function scenario90sActionFrance(input: SearchInput): SearchResponse {
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: ['Комедии'],
      categories: [],
      origin_country: [],
      year_from: 1990,
      year_to: 1999,
      age_max: null,
      rating_min: null,
    },
    required_semantic: ['Место действия: Франция'],
    excluded_semantic: [],
    preferences: [],
  };

  const baseReasonsVisitors: ResultItem['reasons'] = [
    {
      condition_id: 'f-genre',
      condition_label: 'Жанр: Комедии',
      text: 'Точное совпадение по полю genres в каталоге.',
      status: 'confirmed',
      evidence: [
        {
          source: 'catalog',
          title: 'Каталог Иви · movie#4102',
          url: null,
          quote: 'genres: ["Комедии", "Фэнтези"], year: 1993',
        },
      ],
    },
    {
      condition_id: 'f-years',
      condition_label: 'Годы: 1990–1999',
      text: 'Год выпуска 1993 входит в заданное десятилетие.',
      status: 'confirmed',
      evidence: [
        {
          source: 'catalog',
          title: 'Каталог Иви · movie#4102',
          url: null,
          quote: 'year: 1993',
        },
      ],
    },
    {
      condition_id: 's-place',
      condition_label: 'Место действия: Франция',
      text: input.enrichment
        ? 'События фильма разворачиваются во Франции (средневековая и современная Франция).'
        : 'Упоминаются французские имена и локации в описании.',
      status: 'confirmed',
      evidence: input.enrichment
        ? [
            {
              source: 'enrichment',
              title: 'Википедия: Пришельцы (фильм, 1993)',
              url: 'https://ru.wikipedia.org/wiki/%D0%9F%D1%80%D0%B8%D1%88%D0%B5%D0%BB%D1%8C%D1%86%D1%8B_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_1993)',
              quote:
                'Французская фантастическая комедия Жана-Мари Пуаре; действие происходит во Франции в XII и конце XX века.',
            },
          ]
        : [
            {
              source: 'catalog',
              title: 'Синопсис каталога Иви',
              url: null,
              quote: 'Средневековый рыцарь и его оруженосец попадают в конец XX века.',
            },
          ],
    },
  ];

  const dinnerItem: ResultItem = {
    ...CATALOG_POOL.dinnerGame1998,
    rank: 2,
    reasons: [
      {
        condition_id: 'f-genre',
        condition_label: 'Жанр: Комедии',
        text: 'Подтверждено в каталоге Иви.',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Каталог Иви · movie#4215',
            url: null,
            quote: 'genres: ["Комедии"], year: 1998',
          },
        ],
      },
      {
        condition_id: 's-place',
        condition_label: 'Место действия: Франция',
        text: 'Действие камерной комедии целиком проходит в Париже.',
        status: 'confirmed',
        evidence: [
          {
            source: 'enrichment',
            title: 'Википедия: Ужин с придурком',
            url: 'https://ru.wikipedia.org/wiki/%D0%A3%D0%B6%D0%B8%D0%BD_%D1%81_%D0%BF%D1%80%D0%B8%D0%B4%D1%83%D1%80%D0%BA%D0%BE%D0%BC',
            quote: 'Парижский издатель Пьер Брошан устраивает ужин в своей квартире в Париже.',
          },
        ],
      },
    ],
  };

  const taxiItem: ResultItem = {
    ...CATALOG_POOL.taxi1998,
    rank: 3,
    reasons: [
      {
        condition_id: 'f-years',
        condition_label: 'Годы: 1990–1999',
        text: 'Вышел в 1998 году, жанр Комедии.',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Каталог Иви · movie#4301',
            url: null,
            quote: 'genres: ["Комедии", "Боевики"], year: 1998',
          },
        ],
      },
      {
        condition_id: 's-place',
        condition_label: 'Место действия: Франция',
        text: 'Главный герой работает таксистом в Марселе на юге Франции.',
        status: 'confirmed',
        evidence: [
          {
            source: 'enrichment',
            title: 'Википедия: Такси (фильм, 1998)',
            url: 'https://ru.wikipedia.org/wiki/%D0%A2%D0%B0%D0%BA%D1%81%D0%B8_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_1998)',
            quote: 'Действие фильма разворачивается в Марселе, где таксист Даниэль помогает полиции.',
          },
        ],
      },
    ],
  };

  const unverifiedWithoutEnrichment: UnverifiedItem[] = input.enrichment
    ? []
    : [
        {
          ...CATALOG_POOL.dinnerGame1998,
          reasons: [
            {
              condition_id: 'f-genre',
              condition_label: 'Жанр: Комедии',
              text: 'Комедия 1998 года из каталога Иви.',
              status: 'confirmed',
              evidence: [
                {
                  source: 'catalog',
                  title: 'Каталог Иви · movie#4215',
                  url: null,
                  quote: 'genres: ["Комедии"], year: 1998',
                },
              ],
            },
          ],
          missing: [
            'Место действия не подтверждено: в синопсисе каталога Иви география событий не указана',
          ],
        },
        {
          ...CATALOG_POOL.taxi1998,
          reasons: [
            {
              condition_id: 'f-years',
              condition_label: 'Годы: 1990–1999',
              text: 'Комедия 1998 года из каталога Иви.',
              status: 'confirmed',
              evidence: [
                {
                  source: 'catalog',
                  title: 'Каталог Иви · movie#4301',
                  url: null,
                  quote: 'genres: ["Комедии", "Боевики"], year: 1998',
                },
              ],
            },
          ],
          missing: [
            'Место действия не подтверждено: в синопсисе каталога Иви город не упомянут',
          ],
        },
      ];

  const items: ResultItem[] = input.enrichment
    ? [
        { ...CATALOG_POOL.visitors1993, rank: 1, reasons: baseReasonsVisitors },
        dinnerItem,
        taxiItem,
      ]
    : [{ ...CATALOG_POOL.visitors1993, rank: 1, reasons: baseReasonsVisitors }];

  return {
    request_id: makeRequestId(input.query + input.enrichment),
    query: input.query,
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [
        {
          id: 'f-genre',
          kind: 'filter',
          field: 'genres',
          label: 'Жанр',
          value: 'Комедии',
          source_phrase: 'Комедия',
        },
        {
          id: 'f-years',
          kind: 'filter',
          field: 'years',
          label: 'Годы',
          value: '1990–1999',
          source_phrase: '1990-х',
        },
      ],
      semantic_conditions: [
        {
          id: 's-place',
          kind: 'semantic',
          field: 'setting',
          label: 'Место действия',
          value: 'Франция',
          source_phrase: 'действие во Франции',
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: [
        'Страна производства (origin_country) не ставится как жёсткий фильтр, так как она не доказывает место действия сюжета.',
      ],
    },
    clarification: null,
    items,
    unverified_items: unverifiedWithoutEnrichment,
    empty_reason: null,
    trace: {
      route: 'hybrid',
      route_reason:
        'Жанр и десятилетие отфильтрованы по полям каталога, а место действия проверяется смысловым поиском и внешними источниками.',
      filters_applied: [
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
        { field: 'years', label: 'Годы', value: '1990–1999' },
      ],
      candidates_total: 5000,
      candidates_after_filter: 127,
      semantic_calls: 1,
      total_ms: input.enrichment ? 640 : 510,
      semantic_ms: input.enrichment ? 590 : 470,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, structured),
  };
}

function scenarioAmbiguousFrance(input: SearchInput): SearchResponse {
  const base = scenarioFrenchComedies(input);
  return {
    ...base,
    interpretation: {
      ...base.interpretation,
      assumptions: [
        'Предварительно выбрано толкование «страна производства: Франция»; уточните ниже, если имели в виду место действия сюжета.',
      ],
    },
    clarification: {
      question: '«Во Франции» — это страна производства или место действия?',
      options: [
        {
          id: 'opt-origin',
          label: 'Снят во Франции',
          refined_query: 'Французские комедии',
        },
        {
          id: 'opt-setting',
          label: 'Действие во Франции',
          refined_query: 'Комедия 1990-х, действие во Франции',
        },
        {
          id: 'opt-both',
          label: 'Неважно — оба варианта',
          refined_query: null,
        },
      ],
      allow_free_text: true,
    },
  };
}

function scenarioFrenchComedies(input: SearchInput): SearchResponse {
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: ['Комедии'],
      categories: [],
      origin_country: ['Франция'],
      year_from: null,
      year_to: null,
      age_max: null,
      rating_min: null,
    },
    required_semantic: [],
    excluded_semantic: [],
    preferences: [],
  };

  const items: ResultItem[] = [
    {
      ...CATALOG_POOL.intouchables2011,
      rank: 1,
      reasons: [
        {
          condition_id: 'f-country',
          condition_label: 'Страна: Франция',
          text: 'Подтверждено в поле origin_country каталога Иви.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#5109',
              url: null,
              quote: 'origin_country: ["Франция"], genres: ["Комедии", "Драмы"]',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.amelie2001,
      rank: 2,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр: Комедии',
          text: 'Совпадение по стране производства и жанру (в дампе постер отсутствует).',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#5011',
              url: null,
              quote: 'origin_country: ["Франция", "Германия"], genres: ["Комедии", "Мелодрамы"]',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.taxi1998,
      rank: 3,
      reasons: [
        {
          condition_id: 'f-country',
          condition_label: 'Страна: Франция',
          text: 'Французская комедия 1998 года из каталога Иви.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#4301',
              url: null,
              quote: 'origin_country: ["Франция"], genres: ["Комедии", "Боевики"]',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.dinnerGame1998,
      rank: 4,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр: Комедии',
          text: 'Классическая французская комедия из дампа.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#4215',
              url: null,
              quote: 'origin_country: ["Франция"], genres: ["Комедии"]',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.visitors1993,
      rank: 5,
      reasons: [
        {
          condition_id: 'f-country',
          condition_label: 'Страна: Франция',
          text: 'Совпадение по полям origin_country и genres.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#4102',
              url: null,
              quote: 'origin_country: ["Франция"], genres: ["Комедии", "Фэнтези"]',
            },
          ],
        },
      ],
    },
  ];

  return {
    request_id: makeRequestId(input.query + input.enrichment),
    query: input.query,
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [
        {
          id: 'f-country',
          kind: 'filter',
          field: 'origin_country',
          label: 'Страна',
          value: 'Франция',
          source_phrase: 'Французские',
        },
        {
          id: 'f-genre',
          kind: 'filter',
          field: 'genres',
          label: 'Жанр',
          value: 'Комедии',
          source_phrase: 'комедии',
        },
      ],
      semantic_conditions: [],
      excluded: [],
      preferences: [],
      assumptions: [],
    },
    clarification: null,
    items,
    unverified_items: [],
    empty_reason: null,
    trace: {
      route: 'filters',
      route_reason:
        'Запрос полностью покрывается полями каталога (origin_country и genres) — дорогой смысловой поиск не требуется.',
      filters_applied: [
        { field: 'origin_country', label: 'Страна', value: 'Франция' },
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
      ],
      candidates_total: 5000,
      candidates_after_filter: 34,
      semantic_calls: 0,
      total_ms: 28,
      semantic_ms: 0,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, structured),
  };
}

function scenarioFighterJets(input: SearchInput): SearchResponse {
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: [],
      categories: [],
      origin_country: [],
      year_from: null,
      year_to: null,
      age_max: null,
      rating_min: null,
    },
    required_semantic: ['Бои на истребителях и воздушные схватки'],
    excluded_semantic: [],
    preferences: [],
  };

  const skyKnightsBase: ResultItem = {
    ...CATALOG_POOL.skyKnights2005,
    rank: input.enrichment ? 2 : 1,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Сюжет: воздушные бои',
        text: input.enrichment
          ? 'Перехват угнанного истребителя Mirage 2000 с боевыми манёврами в воздухе.'
          : 'Синопсис указывает на угон новейшего реактивного самолёта пилотами ВВС.',
        status: 'confirmed',
        evidence: input.enrichment
          ? [
              {
                source: 'catalog',
                title: 'Каталог Иви · movie#7104',
                url: null,
                quote: 'Двое пилотов французских ВВС расследуют угон новейшего реактивного самолёта.',
              },
              {
                source: 'enrichment',
                title: 'Википедия: Рыцари неба (2005)',
                url: 'https://ru.wikipedia.org/wiki/%D0%A0%D1%8B%D1%86%D0%B0%D1%80%D0%B8_%D0%BD%D0%B5%D0%B1%D0%B0_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_2005)',
                quote: 'Сцены воздушного перехвата снимались с настоящими истребителями Dassault Mirage 2000.',
              },
            ]
          : [
              {
                source: 'catalog',
                title: 'Каталог Иви · movie#7104',
                url: null,
                quote: 'Двое пилотов французских ВВС расследуют угон новейшего реактивного самолёта.',
              },
            ],
      },
    ],
  };

  const mirrorWars: ResultItem = {
    ...CATALOG_POOL.mirrorWars2005,
    rank: input.enrichment ? 3 : 2,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Сюжет: воздушные бои',
        text: 'Учебный и реальный воздушный перехват боевого самолёта над полигоном.',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Каталог Иви · movie#7112',
            url: null,
            quote: 'Охота на новейший штурмовик и воздушный перехват над горным полигоном.',
          },
        ],
      },
    ],
  };

  const crewItem: ResultItem = {
    ...CATALOG_POOL.crew2016,
    rank: input.enrichment ? 4 : 3,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Авиация и пилоты',
        text: 'Главный герой — военный лётчик, показаны сложные полётные эпизоды.',
        status: 'interpreted',
        evidence: [
          {
            source: 'catalog',
            title: 'Каталог Иви · movie#7209',
            url: null,
            quote: 'Молодой военный лётчик переходит в гражданскую авиацию.',
          },
        ],
      },
    ],
  };

  const oldMenOff: ResultItem = {
    ...CATALOG_POOL.onlyOldMen1973,
    rank: 4,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Эскадрилья истребителей',
        text: 'Упоминаются вылеты истребительной эскадрильи в синопсисе.',
        status: 'interpreted',
        evidence: [
          {
            source: 'catalog',
            title: 'Каталог Иви · movie#7001',
            url: null,
            quote: 'Будни «поющей» эскадрильи капитана Титаренко в 1943 году между вылетами.',
          },
        ],
      },
    ],
  };

  const oldMenOn: ResultItem = {
    ...CATALOG_POOL.onlyOldMen1973,
    rank: 1,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Сюжет: бои на истребителях',
        text: 'Ключевые эпизоды посвящены воздушным боям второй поющей эскадрильи на истребителях Ла-5.',
        status: 'confirmed',
        evidence: [
          {
            source: 'enrichment',
            title: 'Википедия: В бой идут одни «старики»',
            url: 'https://ru.wikipedia.org/wiki/%D0%92_%D0%B1%D0%BE%D0%B9_%D0%B8%D0%B4%D1%83%D1%82_%D0%BE%D0%B4%D0%BD%D0%B8_%C2%AB%D1%81%D1%82%D0%B0%D1%80%D0%B8%D0%BA%D0%B8%C2%BB',
            quote:
              'Фильм рассказывает о буднях лётчиков-истребителей в годы Великой Отечественной войны и их воздушных боях.',
          },
        ],
      },
    ],
  };

  const neboNew: ResultItem = {
    ...CATALOG_POOL.nebo2021,
    rank: 5,
    reasons: [
      {
        condition_id: 's-dogfight',
        condition_label: 'Сюжет: боевая авиация',
        text: 'Благодаря обогащению подтверждено, что сюжет строится вокруг боевого вылета фронтового бомбардировщика и прикрытия.',
        status: 'confirmed',
        evidence: [
          {
            source: 'enrichment',
            title: 'Википедия: Небо (фильм, 2021)',
            url: 'https://ru.wikipedia.org/wiki/%D0%9D%D0%B5%D0%B1%D0%BE_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_2021)',
            quote:
              'Сюжет основан на истории военного лётчика, участвовавшего в боевых вылетах в Сирии.',
          },
        ],
      },
    ],
  };

  const items: ResultItem[] = input.enrichment
    ? [oldMenOn, skyKnightsBase, mirrorWars, crewItem, neboNew]
    : [skyKnightsBase, mirrorWars, crewItem, oldMenOff];

  return {
    request_id: makeRequestId(input.query + input.enrichment + input.modality),
    query: input.query || 'Запрос по прикреплённому медиафайлу',
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [],
      semantic_conditions: [
        {
          id: 's-dogfight',
          kind: 'semantic',
          field: 'plot',
          label: 'Сюжет',
          value: 'Бои на истребителях, воздушные схватки',
          source_phrase: input.query || 'кадр/видео с истребителями',
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: input.enrichment
        ? ['Обогащение включено: сюжетные детали и марка самолётов сверены по внешним описаниям.']
        : ['Обогащение выключено: поиск опирается только на краткие синопсисы каталога Иви.'],
    },
    clarification: null,
    items,
    unverified_items: [],
    empty_reason: null,
    trace: {
      route: 'semantic',
      route_reason:
        'Нет жёстких фильтров по стране, году или жанру — поиск ведётся по смыслу сюжета и обогащённым описаниям.',
      filters_applied: [],
      candidates_total: 5000,
      candidates_after_filter: 5000,
      semantic_calls: input.enrichment ? 3 : 2,
      total_ms: input.enrichment ? 780 : 540,
      semantic_ms: input.enrichment ? 720 : 500,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, structured),
  };
}

function scenarioGeneralMood(input: SearchInput): SearchResponse {
  const effectiveLabel = input.query.trim() || 'Лёгкое настроение и юмор из аудиофрагмента';
  const structured = {
    filters: {
      title: null,
      content_type: null,
      genres: ['Комедии'],
      categories: [],
      origin_country: [],
      year_from: null,
      year_to: null,
      age_max: null,
      rating_min: null,
    },
    required_semantic: [effectiveLabel],
    excluded_semantic: [],
    preferences: ['Лёгкая атмосфера для компании'],
  };

  const items: ResultItem[] = [
    {
      ...CATALOG_POOL.siliconSeries,
      rank: 1,
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: `Тема: ${effectiveLabel}`,
          text: 'Комедия про разработчиков и стартап с лёгким ритмом для просмотра вечером.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · compilation#8401',
              url: null,
              quote: 'Четверо разработчиков снимают квартиру и пытаются продать свой алгоритм.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.internsIT,
      rank: 2,
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Настроение и тема',
          text: 'Дружелюбная комедия о стажировке в технокомпании, хорошо подходит для компании.',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · movie#8409',
              url: null,
              quote: 'Двое друзей устраиваются стажёрами в крупную технологическую компанию.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.stripedTrip1961,
      rank: 3,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Комедия без перегруза',
          text: 'Проверенная классика с простым и тёплым юмором (movie#19761).',
          status: 'interpreted',
          evidence: [
            {
              source: 'enrichment',
              title: 'Википедия: Полосатый рейс',
              url: 'https://ru.wikipedia.org/wiki/%D0%9F%D0%BE%D0%BB%D0%BE%D1%81%D0%B0%D1%82%D1%8B%D0%B9_%D1%80%D0%B5%D0%B9%D1%81',
              quote: 'Советская комедия 1961 года, один из лидеров проката СССР.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.classmatesSeries,
      rank: 4,
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Атмосфера компании друзей',
          text: 'Сериал с пропусками в годах выпуска (compilation#19761, делит id 19761 с фильмом выше).',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · compilation#19761',
              url: null,
              quote: 'years: [2007, 2011, 2012, 2013]',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.noYearNoPoster,
      rank: 5,
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Айти-тематика',
          text: 'Короткие скетчи про команду разработки (пример карточки без постера, года и рейтинга).',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Каталог Иви · compilation#9012',
              url: null,
              quote: 'Скетчи про будни айти-команды перед релизом.',
            },
          ],
        },
      ],
    },
  ];

  return {
    request_id: makeRequestId(effectiveLabel + input.enrichment),
    query: effectiveLabel,
    enrichment: input.enrichment,
    interpretation: {
      hard_filters: [
        {
          id: 'f-genre',
          kind: 'filter',
          field: 'genres',
          label: 'Жанр',
          value: 'Комедии',
          source_phrase: 'комедия',
        },
      ],
      semantic_conditions: [
        {
          id: 's-mood',
          kind: 'semantic',
          field: 'mood',
          label: 'Сюжет и настроение',
          value: effectiveLabel,
          source_phrase: effectiveLabel,
        },
      ],
      excluded: [],
      preferences: [
        {
          id: 'p-company',
          kind: 'preference',
          field: 'vibe',
          label: 'Подача',
          value: 'Лёгкая атмосфера для просмотра',
          source_phrase: null,
        },
      ],
      assumptions: [],
    },
    clarification: null,
    items,
    unverified_items: [],
    empty_reason: null,
    trace: {
      route: 'hybrid',
      route_reason:
        'Сочетание жанрового фильтра и смыслового поиска по атмосфере и деталям сюжета.',
      filters_applied: [{ field: 'genres', label: 'Жанр', value: 'Комедии' }],
      candidates_total: 5000,
      candidates_after_filter: 1120,
      semantic_calls: input.enrichment ? 2 : 1,
      total_ms: input.enrichment ? 610 : 455,
      semantic_ms: input.enrichment ? 560 : 415,
      enrichment_used: input.enrichment,
    },
    input_analysis: buildInputAnalysis(input.modality, effectiveLabel, input.file, structured),
  };
}

export async function mockSearch(
  input: SearchInput,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const latency = input.modality === 'text' ? env.mockLatencyMs : env.mockLatencyMs + 350;
  await delayWithAbort(latency, signal);

  const q = input.query.trim().toLowerCase();

  if (/ошибка сервера|\b500\b/.test(q)) {
    throw new ApiError('server', 'Сервер вернул ошибку HTTP 500', {
      status: 500,
      detail: 'Simulated upstream inference error (mock trigger)',
    });
  }

  if (!q && (input.modality === 'image' || input.modality === 'video')) {
    return scenarioFighterJets(input);
  }
  if (!q && input.modality === 'audio') {
    return scenarioGeneralMood(input);
  }

  if (/до 1900/.test(q)) {
    return scenarioEmptyBefore1900(input);
  }
  if (/с участием|актёр|актер/.test(q)) {
    return scenarioUnverifiedActor(input);
  }
  if (/(1990|90-х)/.test(q) && /франц/.test(q)) {
    return scenario90sActionFrance(input);
  }
  if (/во франции/.test(q) && !/(действие|производ)/.test(q)) {
    return scenarioAmbiguousFrance(input);
  }
  if (/франц/.test(q) && /комед/.test(q)) {
    return scenarioFrenchComedies(input);
  }
  if (/истребител|лётчик|летчик|пилот|воздушн/.test(q)) {
    return scenarioFighterJets(input);
  }

  return scenarioGeneralMood(input);
}
