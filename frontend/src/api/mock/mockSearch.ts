import { env } from '../../config/env';
import { CONTENT_TYPE_LABELS } from '../../config/labels';
import { detectVideoLink } from '../../config/modalities';
import { itemKey } from '../../utils/keys';
import { formatYears } from '../../utils/years';
import { ApiError } from '../client';
import type {
  CandidateCard,
  CatalogItem,
  InputAnalysis,
  Modality,
  NarrowingAnswer,
  ResultItem,
  Route,
  SearchInput,
  SearchResponse,
  SearchStage,
  UnverifiedItem,
  WatchHistoryStatus,
} from '../types';
import { CATALOG_LIST, CATALOG_POOL } from './fixtures';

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

function makeRequestId(seed: string): string {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0;
  }
  return `req_${hash.toString(16).padStart(8, '0')}`;
}

function buildInputAnalysis(
  modality: Modality,
  query: string,
  _file: File | null,
  _linkUrl?: string | null,
): InputAnalysis | null {
  if (modality === 'text') {
    return null;
  }

  const trimmedQuery = query.trim();

  if (modality === 'link') {
    const mediaContext = trimmedQuery
      ? `Советское судно, тигры на палубе и комедийная сцена (учтено: «${trimmedQuery}»).`
      : 'Советское судно, тигры на палубе и комедийная сцена в духе классики 1960-х.';
    const extractedText = '«Тигры на палубе! Кто пустил хищников из клеток?!»';
    return {
      modality,
      media_context: mediaContext,
      extracted_text: extractedText,
      summary: `${mediaContext} Реплика: ${extractedText}`,
      timings_ms: { link_ms: 2150, whisper_ms: 240, vision_ms: 310 },
    };
  }

  if (modality === 'image') {
    const mediaContext = trimmedQuery
      ? `Реактивные истребители в плотном вираже над облаками и кабина пилота (подпись: «${trimmedQuery}»).`
      : 'Реактивные истребители в плотном вираже над облаками и кабина пилота.';
    return {
      modality,
      media_context: mediaContext,
      extracted_text: null,
      summary: mediaContext,
      timings_ms: { vision_ms: 220 },
    };
  }

  if (modality === 'audio') {
    const extractedText = trimmedQuery
      ? `«Хочется что-нибудь лёгкое и тёплое на вечер с друзьями, про айтишников или смешные недоразумения» (дополнено: «${trimmedQuery}»).`
      : '«Хочется что-нибудь лёгкое и тёплое на вечер с друзьями, про айтишников или смешные недоразумения».';
    return {
      modality,
      media_context: null,
      extracted_text: extractedText,
      summary: `Расшифровка речи: ${extractedText}`,
      timings_ms: { whisper_ms: 260 },
    };
  }

  const mediaContext = trimmedQuery
    ? `Самолёты в небе, воздушный бой и крупный план шлемофона пилота (уточнение: «${trimmedQuery}»).`
    : 'Самолёты в небе, воздушный бой и крупный план шлемофона пилота.';
  const extractedText = '«Ведущий заходит в атаку, прикрываю хвост! Машина уходит в облака!»';
  return {
    modality,
    media_context: mediaContext,
    extracted_text: extractedText,
    summary: `${mediaContext} Реплика: ${extractedText}`,
    timings_ms: { whisper_ms: 290, vision_ms: 340 },
  };
}

function applyWatchHistoryFilter(
  items: ResultItem[],
  input: SearchInput,
  route: Route,
  allowExclusion: boolean,
): {
  items: ResultItem[];
  watch_history_status: WatchHistoryStatus;
  excluded_watched: number;
  empty_reason: string | null;
} {
  if (!allowExclusion) {
    return {
      items: items.map((item, idx) => ({ ...item, rank: idx + 1 })),
      watch_history_status: 'skipped',
      excluded_watched: 0,
      empty_reason: null,
    };
  }

  const watchedList = input.watchedKeys ?? [];
  if (!input.hasProfile || watchedList.length === 0) {
    return {
      items: items.map((item, idx) => ({ ...item, rank: idx + 1 })),
      watch_history_status: 'empty',
      excluded_watched: 0,
      empty_reason: null,
    };
  }

  const watchedSet = new Set(watchedList);
  const filtered = items.filter((item) => !watchedSet.has(itemKey(item)));
  const excludedCount = items.length - filtered.length;

  const emptyReason =
    filtered.length === 0 && items.length > 0
      ? route === 'filters'
        ? 'Все подходящие варианты из каталога уже есть в вашей истории просмотров.'
        : 'Подходящих непросмотренных вариантов не найдено.'
      : null;

  return {
    items: filtered.map((item, idx) => ({ ...item, rank: idx + 1 })),
    watch_history_status: 'applied',
    excluded_watched: excludedCount,
    empty_reason: emptyReason,
  };
}

function humanMetaSummary(item: CatalogItem): string {
  const parts = [
    CONTENT_TYPE_LABELS[item.content_type],
    item.years.length > 0 ? `${formatYears(item.years)} г.` : null,
    item.origin_country.length > 0 ? item.origin_country.join(', ') : null,
    item.genres.length > 0 ? item.genres.join(', ').toLowerCase() : null,
  ].filter(Boolean);
  return parts.join(' · ');
}

function buildDirectTitleItem(item: CatalogItem, rank: number): ResultItem {
  const yearsLabel = item.years.length > 0 ? formatYears(item.years) : '';
  const countryLabel = item.origin_country.join(', ');
  const genresLabel = item.genres.join(', ');

  return {
    ...item,
    rank,
    reason: `Точное совпадение по названию «${item.title}» (${humanMetaSummary(item)}).`,
    reasons: [
      {
        condition_id: 'f-title',
        condition_label: 'Название в каталоге',
        text: `Карточка «${item.title}» доступна для просмотра и пересмотра даже если уже есть в истории.`,
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Описание Иви',
            url: item.ivi_url,
            quote: item.synopsis ?? `${CONTENT_TYPE_LABELS[item.content_type]}${yearsLabel ? `, ${yearsLabel}` : ''}${countryLabel ? `, ${countryLabel}` : ''}${genresLabel ? ` — ${genresLabel.toLowerCase()}` : ''}.`,
          },
        ],
      },
    ],
  };
}

function scenarioDirectTitle(
  input: SearchInput,
  matched: CatalogItem[],
  clarificationQuery: string | null,
): SearchResponse {
  const isCrewAmbiguous =
    matched.length > 1 && matched.every((m) => m.title.toLowerCase() === 'экипаж');

  const items = matched.map((item, idx) => buildDirectTitleItem(item, idx + 1));

  return {
    request_id: makeRequestId(`title:${input.query}:${matched.map(itemKey).join(',')}`),
    query: input.query,
    interpretation: {
      hard_filters: [
        {
          id: 'f-title',
          kind: 'filter',
          field: 'title',
          label: 'Название',
          value: matched[0].title,
          source_phrase: input.query,
        },
      ],
      semantic_conditions: [],
      excluded: [],
      preferences: [],
      assumptions: [
        'При поиске конкретного фильма история просмотров не скрывает карточку — её можно пересмотреть.',
      ],
    },
    clarification: isCrewAmbiguous
      ? {
          question: 'В каталоге есть два фильма «Экипаж». Какой именно вы ищете?',
          options: [
            {
              id: 'crew-1979',
              label: 'Экипаж (1979, СССР)',
              refined_query: 'Экипаж 1979',
            },
            {
              id: 'crew-2016',
              label: 'Экипаж (2016, Россия)',
              refined_query: 'Экипаж 2016',
            },
          ],
          allow_free_text: true,
        }
      : clarificationQuery
        ? {
            question: clarificationQuery,
            options: matched.map((m) => ({
              id: itemKey(m),
              label: `${m.title} (${CONTENT_TYPE_LABELS[m.content_type]}, ${formatYears(m.years)})`,
              refined_query: `${m.title} ${formatYears(m.years)}`,
            })),
            allow_free_text: true,
          }
        : null,
    items,
    unverified_items: [],
    empty_reason: null,
    trace: {
      intent: 'recommend',
      route: 'filters',
      route_reason:
        'Запрос распознан как прямой поиск по названию в каталоге Иви; смысловые модели не вызывались.',
      filters_applied: [{ field: 'title', label: 'Название', value: matched[0].title }],
      candidates_total: 5000,
      candidates_after_filter: items.length,
      semantic_calls: 0,
      watch_history_status: 'skipped',
      excluded_watched: 0,
      parser_cached: true,
      retrieval_method: 'rating',
      timings_ms: {
        parse_ms: 8,
        retrieval_ms: 11,
        filter_ms: 11,
        total_ms: 19,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenarioIdentifyByClip(input: SearchInput): SearchResponse {
  const linkInfo = input.linkUrl ? detectVideoLink(input.linkUrl, true) : null;
  const isTigerClip =
    input.modality === 'link' ||
    /тигр|корабл|палуб|клетк|сухогруз|буфетчик|полосат/i.test(input.query);

  if (isTigerClip) {
    const striped = CATALOG_POOL.stripedTrip1961;
    const item: ResultItem = {
      ...striped,
      rank: 1,
      reason:
        'Советская комедия, где из клеток на борту сухогруза вырываются тигры — совпадает со сценой и репликами из фрагмента.',
      reasons: [
        {
          condition_id: 'id-scene',
          condition_label: 'Сцена на судне с тиграми',
          text: linkInfo
            ? `По кадрам и звуку из ролика (${linkInfo.platform}) определена сцена побега хищников на палубе.`
            : 'Описание сцены совпадает с ключевым эпизодом на палубе советского теплохода.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: striped.ivi_url,
              quote: 'Незадачливый буфетчик выдаёт себя за дрессировщика, а тигры вырываются из клеток на палубу.',
            },
            {
              source: 'enrichment',
              title: 'Википедия: Полосатый рейс',
              url: 'https://ru.wikipedia.org/wiki/%D0%9F%D0%BE%D0%BB%D0%BE%D1%81%D0%B0%D1%82%D1%8B%D0%B9_%D1%80%D0%B5%D0%B9%D1%81',
              quote: 'Сухогруз «Евгений Онегин» перевозит партию тигров и львов для зоопарка; хищники оказываются на свободе.',
            },
          ],
        },
      ],
    };

    return {
      request_id: makeRequestId(`identify-tiger:${input.query}:${input.linkUrl ?? ''}`),
      query: input.query || (input.linkUrl ? `Фрагмент по ссылке (${linkInfo?.platform ?? 'видео'})` : 'Поиск фильма по фрагменту'),
      interpretation: {
        hard_filters: [],
        semantic_conditions: [
          {
            id: 'id-scene',
            kind: 'semantic',
            field: 'scene',
            label: 'Сцена из фрагмента',
            value: 'Тигры на палубе корабля, комедийная суматоха на судне',
            source_phrase: input.query || linkInfo?.platform || 'ролик',
          },
        ],
        excluded: [],
        preferences: [],
        assumptions: [
          'При поиске конкретного фильма по фрагменту просмотренные фильмы не скрываются из результата.',
        ],
      },
      clarification: null,
      items: [item],
      unverified_items: [],
      empty_reason: null,
      trace: {
        intent: 'identify',
        route: 'semantic',
        route_reason:
          'Определение фильма по видеофрагменту: совмещены ключевые кадры, распознанная речь и сюжетный индекс.',
        filters_applied: [],
        semantic_conditions: ['Тигры на палубе судна', 'Комедийная сцена на корабле'],
        candidates_total: 5000,
        candidates_after_filter: 5000,
        semantic_calls: 2,
        watch_history_status: 'skipped',
        excluded_watched: 0,
        parser_cached: false,
        retrieval_method: 'bm25+dense',
        timings_ms: {
          parse_ms: 42,
          retrieval_ms: 195,
          filter_ms: 35,
          semantic_ms: 680,
          rank_ms: 3,
          total_ms: 917,
        },
      },
      input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
    };
  }

  return scenarioFighterJets(input, 'identify');
}

function scenarioEmptyBefore1900(input: SearchInput): SearchResponse {
  return {
    request_id: makeRequestId(`empty1900:${input.query}`),
    query: input.query,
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
      'В каталоге Иви не найдено французских комедий, вышедших до 1900 года.',
    trace: {
      intent: 'recommend',
      route: 'filters',
      route_reason:
        'Все условия (страна, жанр и год выпуска) проверяются напрямую по фильтрам каталога.',
      filters_applied: [
        { field: 'origin_country', label: 'Страна', value: 'Франция' },
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
        { field: 'year_to', label: 'Год выпуска', value: 'до 1899' },
      ],
      candidates_total: 5000,
      candidates_after_filter: 0,
      semantic_calls: 0,
      watch_history_status: input.hasProfile && (input.watchedKeys?.length ?? 0) > 0 ? 'applied' : 'empty',
      excluded_watched: 0,
      parser_cached: false,
      retrieval_method: 'rating',
      timings_ms: {
        parse_ms: 9,
        retrieval_ms: 10,
        filter_ms: 10,
        total_ms: 19,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenarioUnverifiedActor(input: SearchInput): SearchResponse {
  const unverified: UnverifiedItem[] = [
    {
      ...CATALOG_POOL.soulless2012,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр и страна',
          text: 'Российская драма 2012 года подходит по жанровому условию.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.soulless2012.ivi_url,
              quote: 'Топ-менеджер крупного банка пересматривает свою жизнь в ночной Москве.',
            },
          ],
        },
      ],
      missing: ['Участие указанного актёра не подтверждено подключёнными источниками'],
    },
    {
      ...CATALOG_POOL.legend17,
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Жанр и страна',
          text: 'Российская спортивная драма 2013 года совпадает по жанру.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.legend17.ivi_url,
              quote: 'Восхождение хоккеиста Валерия Харламова к Суперсерии 1972 года.',
            },
          ],
        },
      ],
      missing: ['Участие указанного актёра не подтверждено подключёнными источниками'],
    },
  ];

  return {
    request_id: makeRequestId(`actor:${input.query}`),
    query: input.query,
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
          value: 'Участие указанного актёра',
          source_phrase: input.query,
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: [
        'Без подтверждения актёрского состава в карточке фильма кандидаты показаны как требующие проверки.',
      ],
    },
    clarification: null,
    items: [],
    unverified_items: unverified,
    empty_reason: null,
    trace: {
      intent: 'recommend',
      route: 'hybrid',
      route_reason:
        'Жанр отфильтрован по каталогу, а участие актёра дополнительно проверяется по описаниям и внешним данным.',
      filters_applied: [{ field: 'genres', label: 'Жанр', value: 'Драмы' }],
      semantic_conditions: ['Участие указанного актёра'],
      candidates_total: 5000,
      candidates_after_filter: 418,
      semantic_calls: 2,
      watch_history_status: input.hasProfile && (input.watchedKeys?.length ?? 0) > 0 ? 'applied' : 'empty',
      excluded_watched: 0,
      parser_cached: false,
      retrieval_method: 'bm25+dense',
      timings_ms: {
        parse_ms: 28,
        retrieval_ms: 42,
        filter_ms: 12,
        semantic_ms: 410,
        rank_ms: 2,
        total_ms: 480,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenario90sActionFrance(input: SearchInput): SearchResponse {
  const candidates: ResultItem[] = [
    {
      ...CATALOG_POOL.visitors1993,
      rank: 1,
      reason: 'Французская комедия 1993 года, действие которой происходит во Франции разных эпох.',
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Комедия 1990-х',
          text: 'Вышел в 1993 году в жанре комедии и фэнтези.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.visitors1993.ivi_url,
              quote: 'Средневековый рыцарь и его оруженосец попадают в конец XX века после ошибки волшебника.',
            },
          ],
        },
        {
          condition_id: 's-place',
          condition_label: 'Действие во Франции',
          text: 'События разворачиваются во Франции XII и конца XX века.',
          status: 'confirmed',
          evidence: [
            {
              source: 'enrichment',
              title: 'Википедия: Пришельцы (1993)',
              url: 'https://ru.wikipedia.org/wiki/%D0%9F%D1%80%D0%B8%D1%88%D0%B5%D0%BB%D1%8C%D1%86%D1%8B_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_1993)',
              quote: 'Французская фантастическая комедия Жана-Мари Пуаре; действие происходит во Франции.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.dinnerGame1998,
      rank: 2,
      reason: 'Камерная французская комедия 1998 года, все события которой проходят в Париже.',
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Комедия 1990-х',
          text: 'Комедийный фильм 1998 года о серии нелепых недоразумений.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.dinnerGame1998.ivi_url,
              quote: 'Издатель Пьер Брошан приглашает чудаковатого бухгалтера на еженедельный ужин, но всё идёт наперекосяк.',
            },
          ],
        },
        {
          condition_id: 's-place',
          condition_label: 'Действие в Париже',
          text: 'Основная часть сюжета развивается в парижской квартире главного героя.',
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
    },
    {
      ...CATALOG_POOL.taxi1998,
      rank: 3,
      reason: 'Динамичная комедия 1998 года про уличного гонщика и полицейского в Марселе.',
      reasons: [
        {
          condition_id: 'f-years',
          condition_label: 'Комедия 1990-х',
          text: 'Комедийный боевик 1998 года с лёгким юмором и погонями.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.taxi1998.ivi_url,
              quote: 'Бывший разносчик пиццы превращает своё белое авто в болид и помогает невезучему инспектору.',
            },
          ],
        },
        {
          condition_id: 's-place',
          condition_label: 'Действие во Франции',
          text: 'Сюжет разворачивается на улицах Марселя на юге Франции.',
          status: 'confirmed',
          evidence: [
            {
              source: 'enrichment',
              title: 'Википедия: Такси (1998)',
              url: 'https://ru.wikipedia.org/wiki/%D0%A2%D0%B0%D0%BA%D1%81%D0%B8_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_1998)',
              quote: 'Действие фильма разворачивается в Марселе, где таксист Даниэль помогает полиции.',
            },
          ],
        },
      ],
    },
  ];

  const historyResult = applyWatchHistoryFilter(candidates, input, 'hybrid', true);
  const afterFilter = Math.max(0, 127 - historyResult.excluded_watched);

  return {
    request_id: makeRequestId(`90sfr:${input.query}:${(input.watchedKeys ?? []).join(',')}`),
    query: input.query,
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
        'Страна производства не ставилась обязательным фильтром, чтобы не потерять фильмы, снятые во Франции в копродукции.',
      ],
    },
    clarification: null,
    items: historyResult.items,
    unverified_items: [],
    empty_reason: historyResult.empty_reason,
    trace: {
      intent: 'recommend',
      route: 'hybrid',
      route_reason:
        'Жанр и десятилетие отобраны по каталогу, а место действия подтверждено по описаниям сюжета.',
      filters_applied: [
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
        { field: 'years', label: 'Годы', value: '1990–1999' },
      ],
      semantic_conditions: ['Место действия: Франция'],
      candidates_total: 5000,
      candidates_after_filter: afterFilter,
      semantic_calls: 1,
      watch_history_status: historyResult.watch_history_status,
      excluded_watched: historyResult.excluded_watched,
      parser_cached: false,
      retrieval_method: 'bm25+dense',
      timings_ms: {
        parse_ms: 26,
        retrieval_ms: 38,
        filter_ms: 14,
        semantic_ms: 510,
        rank_ms: 2,
        total_ms: 574,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenarioFrenchComedies(input: SearchInput): SearchResponse {
  const candidates: ResultItem[] = [
    {
      ...CATALOG_POOL.intouchables2011,
      rank: 1,
      reason: 'Комедийная драма из Франции о неожиданной дружбе аристократа и парня из пригорода.',
      reasons: [
        {
          condition_id: 'f-country-genre',
          condition_label: 'Комедия · Франция',
          text: 'Французская трагикомедия 2011 года с высоким зрительским рейтингом.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.intouchables2011.ivi_url,
              quote: 'Аристократ в инвалидном кресле нанимает в помощники парня из пригорода, и между ними возникает дружба.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.amelie2001,
      rank: 2,
      reason: 'Тёплая романтическая комедия о мечтательной парижской официантке, меняющей судьбы людей.',
      reasons: [
        {
          condition_id: 'f-country-genre',
          condition_label: 'Комедия · Франция',
          text: 'Французская комедия-мелодрама 2001 года, снятая в Париже.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.amelie2001.ivi_url,
              quote: 'Застенчивая парижская официантка тайно меняет жизни людей вокруг себя.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.taxi1998,
      rank: 3,
      reason: 'Лёгкая криминальная комедия про таксиста-виртуоза и невезучего марсельского инспектора.',
      reasons: [
        {
          condition_id: 'f-country-genre',
          condition_label: 'Комедия · Франция',
          text: 'Французский комедийный боевик 1998 года.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.taxi1998.ivi_url,
              quote: 'Бывший разносчик пиццы превращает своё белое авто в болид и помогает невезучему инспектору.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.dinnerGame1998,
      rank: 4,
      reason: 'Остроумная французская комедия положений о том, как розыгрыш оборачивается против затейника.',
      reasons: [
        {
          condition_id: 'f-country-genre',
          condition_label: 'Комедия · Франция',
          text: 'Классическая французская комедия 1998 года.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.dinnerGame1998.ivi_url,
              quote: 'Издатель Пьер Брошан приглашает чудаковатого бухгалтера на еженедельный ужин, но всё идёт наперекосяк.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.visitors1993,
      rank: 5,
      reason: 'Абсурдная комедия о рыцаре XII века, случайно перенёсшемся в современную Францию.',
      reasons: [
        {
          condition_id: 'f-country-genre',
          condition_label: 'Комедия · Франция',
          text: 'Французская фантастическая комедия 1993 года.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.visitors1993.ivi_url,
              quote: 'Средневековый рыцарь и его оруженосец попадают в конец XX века после ошибки волшебника.',
            },
          ],
        },
      ],
    },
  ];

  const historyResult = applyWatchHistoryFilter(candidates, input, 'filters', true);
  const afterFilter = Math.max(0, 34 - historyResult.excluded_watched);

  return {
    request_id: makeRequestId(`frcom:${input.query}:${(input.watchedKeys ?? []).join(',')}`),
    query: input.query,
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
    items: historyResult.items,
    unverified_items: [],
    empty_reason: historyResult.empty_reason,
    trace: {
      intent: 'recommend',
      route: 'filters',
      route_reason:
        'Запрос полностью закрывается точными фильтрами по стране и жанру — смысловой поиск не вызывался.',
      filters_applied: [
        { field: 'origin_country', label: 'Страна', value: 'Франция' },
        { field: 'genres', label: 'Жанр', value: 'Комедии' },
      ],
      candidates_total: 5000,
      candidates_after_filter: afterFilter,
      semantic_calls: 0,
      watch_history_status: historyResult.watch_history_status,
      excluded_watched: historyResult.excluded_watched,
      parser_cached: false,
      retrieval_method: 'rating',
      timings_ms: {
        parse_ms: 11,
        retrieval_ms: 16,
        filter_ms: 16,
        total_ms: 27,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenarioAmbiguousFrance(input: SearchInput): SearchResponse {
  const base = scenarioFrenchComedies(input);
  return {
    ...base,
    interpretation: {
      ...base.interpretation,
      assumptions: [
        'Пока выбрана страна производства «Франция». Уточните ниже, если важно именно место действия сюжета.',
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
          label: 'Подходят оба варианта',
          refined_query: 'Французские комедии (оба варианта)',
        },
      ],
      allow_free_text: true,
    },
  };
}

// Сужение вопросами (ml/ivi_ml/narrowing.py): ответы режут пул из 40 ближайших по описанию,
// проверка — когда осталось не больше 8. Числа остатка — как у «Декстера» на замере 06.12.
const MOCK_NARROWING_QUESTIONS: {
  feature: NarrowingAnswer['feature'];
  text: string;
  options: [string, string][];
}[] = [
  { feature: 'type', text: 'Это фильм или сериал?', options: [['movie', 'Фильм'], ['compilation', 'Сериал']] },
  {
    feature: 'country',
    text: 'Он российский (или советский) или зарубежный?',
    options: [['ru', 'Российский или советский'], ['foreign', 'Зарубежный']],
  },
  {
    feature: 'era',
    text: 'Он вышел до 2015 года или позже?',
    options: [['before:2015', 'До 2015 года'], ['since:2015', '2015 год или позже']],
  },
];
const MOCK_NARROWING_REMAINING = [40, 18, 10, 6];
const MOCK_NARROWING_TRUTH = [CATALOG_POOL.dexter2006, CATALOG_POOL.dexterNewBlood2021, CATALOG_POOL.mantis2017];

/**
 * Пул сужения для ленты: тот же порядок на каждом шаге, каждый ответ вырезает часть
 * остальных — как у живого кэша пула, где шаг режет кандидатов прошлого, а не ищет заново.
 */
function mockNarrowingPool(input: SearchInput): CatalogItem[] {
  const truth = new Set(MOCK_NARROWING_TRUTH.map(itemKey));
  const others = CATALOG_LIST.filter((item) => !truth.has(itemKey(item)));
  const pool = [...others];
  [1, 4, 7].forEach((at, i) => pool.splice(at, 0, MOCK_NARROWING_TRUTH[i]));
  const cuts = (input.narrowing ?? []).filter((a) => a.feature !== 'stop' && a.value !== 'skip').length;
  return pool.filter((item) => truth.has(itemKey(item)) || others.indexOf(item) % 4 >= cuts);
}

function scenarioNarrowing(input: SearchInput): SearchResponse {
  const base = scenarioDexterBloodExpert(input);
  const labels = new Map(
    MOCK_NARROWING_QUESTIONS.flatMap((q) =>
      q.options.map(([value, label]) => [`${q.feature}:${value}`, label] as const),
    ),
  );
  const answers = (input.narrowing ?? []).map((a) => ({
    ...a,
    label: labels.get(`${a.feature}:${a.value}`) ?? null,
  }));
  const cuts = answers.filter((a) => a.label).length;
  const remaining = MOCK_NARROWING_REMAINING[Math.min(cuts, MOCK_NARROWING_REMAINING.length - 1)];
  const narrowing = { pool: 40, remaining, answers };
  const asked = new Set(answers.map((a) => a.feature));
  const next = MOCK_NARROWING_QUESTIONS.find((q) => !asked.has(q.feature));
  const trace = { ...base.trace, intent: 'identify' as const };

  if (next && !asked.has('stop') && remaining > 8) {
    return {
      ...base,
      items: [],
      unverified_items: [],
      empty_reason: null,
      narrowing,
      trace: { ...trace, semantic_calls: 1 },
      clarification: {
        question: `${next.text} Кандидатов: ${remaining}.`,
        allow_free_text: true,
        options: [
          ...next.options.map(([value, label]) => ({
            id: `narrow:${next.feature}:${value}`,
            label,
            refined_query: null,
            narrowing: { feature: next.feature, value },
          })),
          {
            id: `narrow:${next.feature}:skip`,
            label: 'Не помню',
            refined_query: null,
            narrowing: { feature: next.feature, value: 'skip' },
          },
          {
            id: 'narrow:stop:',
            label: 'Хватит, покажите, что есть',
            refined_query: null,
            narrowing: { feature: 'stop', value: '' },
          },
        ],
      },
    };
  }

  const chosen = answers.filter((a) => a.label).map((a) => a.label!.toLowerCase());
  const note = chosen.length
    ? [`Кандидаты сужены по вашим ответам (${chosen.join(', ')}): из 40 ближайших по описанию осталось ${remaining}.`]
    : [];
  return {
    ...base,
    narrowing,
    trace,
    interpretation: {
      ...base.interpretation,
      assumptions: [...base.interpretation.assumptions, ...note],
    },
  };
}

function scenarioFighterJets(
  input: SearchInput,
  intent: 'recommend' | 'identify' = 'recommend',
): SearchResponse {
  const candidates: ResultItem[] = [
    {
      ...CATALOG_POOL.onlyOldMen1973,
      rank: 1,
      reason: 'Классика о буднях лётчиков-истребителей «поющей» эскадрильи и их воздушных боях.',
      reasons: [
        {
          condition_id: 's-dogfight',
          condition_label: 'Воздушные бои и истребители',
          text: 'Ключевые эпизоды фильма посвящены боевым вылетам на истребителях Ла-5.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.onlyOldMen1973.ivi_url,
              quote: 'Будни «поющей» эскадрильи капитана Титаренко в 1943 году между вылетами и песнями.',
            },
            {
              source: 'enrichment',
              title: 'Википедия: В бой идут одни «старики»',
              url: 'https://ru.wikipedia.org/wiki/%D0%92_%D0%B1%D0%BE%D0%B9_%D0%B8%D0%B4%D1%83%D1%82_%D0%BE%D0%B4%D0%BD%D0%B8_%C2%AB%D1%81%D1%82%D0%B0%D1%80%D0%B8%D0%BA%D0%B8%C2%BB',
              quote: 'Фильм рассказывает о буднях лётчиков-истребителей в годы Великой Отечественной войны и их воздушных боях.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.skyKnights2005,
      rank: 2,
      reason: 'Динамичный боевик о французских военных пилотах и перехвате угнанного истребителя.',
      reasons: [
        {
          condition_id: 's-dogfight',
          condition_label: 'Боевые истребители',
          text: 'Воздушные перехваты снимались с участием настоящих истребителей Mirage 2000.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.skyKnights2005.ivi_url,
              quote: 'Двое пилотов французских ВВС расследуют угон новейшего реактивного самолёта на авиасалоне.',
            },
            {
              source: 'enrichment',
              title: 'Википедия: Рыцари неба (2005)',
              url: 'https://ru.wikipedia.org/wiki/%D0%A0%D1%8B%D1%86%D0%B0%D1%80%D0%B8_%D0%BD%D0%B5%D0%B1%D0%B0_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_2005)',
              quote: 'Сцены воздушного перехвата снимались с настоящими истребителями Dassault Mirage 2000.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.mirrorWars2005,
      rank: 3,
      reason: 'Остросюжетный боевик об охоте за новейшим штурмовиком и воздушном перехвате.',
      reasons: [
        {
          condition_id: 's-dogfight',
          condition_label: 'Воздушный перехват',
          text: 'Сюжет строится вокруг испытаний и боевого перехвата военного самолёта.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.mirrorWars2005.ivi_url,
              quote: 'Охота на новейший штурмовик и воздушный перехват над горным полигоном.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.crew2016,
      rank: 4,
      reason: 'Драма о военном лётчике, оказавшемся на экстремальном рейсе гражданской авиации.',
      reasons: [
        {
          condition_id: 's-dogfight',
          condition_label: 'Авиация и пилоты',
          text: 'В центре истории — бывший военный лётчик и сложные полётные эпизоды.',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.crew2016.ivi_url,
              quote: 'Молодой военный лётчик переходит в гражданскую авиацию и оказывается в экстремальном рейсе.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.nebo2021,
      rank: 5,
      reason: 'Военная драма о боевых вылетах российского лётчика и прикрытии с воздуха.',
      reasons: [
        {
          condition_id: 's-dogfight',
          condition_label: 'Боевая авиация',
          text: 'История лётчика, выполняющего боевые задачи и вылеты под прикрытием.',
          status: 'confirmed',
          evidence: [
            {
              source: 'enrichment',
              title: 'Википедия: Небо (2021)',
              url: 'https://ru.wikipedia.org/wiki/%D0%9D%D0%B5%D0%B1%D0%BE_(%D1%84%D0%B8%D0%BB%D1%8C%D0%BC,_2021)',
              quote: 'Сюжет основан на истории военного лётчика, участвовавшего в боевых вылетах в Сирии.',
            },
          ],
        },
      ],
    },
  ];

  const historyResult = applyWatchHistoryFilter(
    candidates,
    input,
    'semantic',
    intent === 'recommend',
  );

  return {
    request_id: makeRequestId(`jets:${input.query}:${input.modality}:${(input.watchedKeys ?? []).join(',')}`),
    query: input.query || 'Запрос по прикреплённому медиафайлу',
    interpretation: {
      hard_filters: [],
      semantic_conditions: [
        {
          id: 's-dogfight',
          kind: 'semantic',
          field: 'plot',
          label: 'Сюжет',
          value: 'Бои на истребителях и воздушные схватки',
          source_phrase: input.query || 'кадр или видео с истребителями',
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: [],
    },
    clarification: null,
    items: historyResult.items,
    unverified_items: [],
    empty_reason: historyResult.empty_reason,
    trace: {
      intent,
      route: 'semantic',
      route_reason:
        'Жёстких ограничений по стране или году нет — подбор идёт по смыслу сюжета, кадрам и описаниям.',
      filters_applied: [],
      semantic_conditions: ['Бои на истребителях и воздушные схватки'],
      candidates_total: 5000,
      candidates_after_filter: Math.max(0, 5000 - historyResult.excluded_watched),
      semantic_calls: 2,
      watch_history_status: historyResult.watch_history_status,
      excluded_watched: historyResult.excluded_watched,
      parser_cached: false,
      retrieval_method: 'bm25+dense',
      timings_ms: {
        parse_ms: 35,
        retrieval_ms: 140,
        filter_ms: 28,
        semantic_ms: 560,
        rank_ms: 2,
        total_ms: 735,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, input.query, input.file, input.linkUrl),
  };
}

function scenarioGeneralMood(input: SearchInput): SearchResponse {
  const effectiveLabel = input.query.trim() || 'Лёгкая комедия для вечернего просмотра';

  const candidates: ResultItem[] = [
    {
      ...CATALOG_POOL.siliconSeries,
      rank: 1,
      reason: 'Лёгкий комедийный сериал о команде разработчиков, пытающихся продать свой стартап.',
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Сюжет и атмосфера',
          text: 'Лёгкий юмор про программистов и бытовые курьёзы — хорошо подходит для просмотра в компании.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.siliconSeries.ivi_url,
              quote: 'Четверо разработчиков снимают квартиру на окраине и пытаются продать свой алгоритм инвесторам.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.internsIT,
      rank: 2,
      reason: 'Дружелюбная комедия о стажировке двух приятелей в крупной технологической компании.',
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Настроение для компании',
          text: 'Динамичная комедия про айти-среду с тёплой дружеской атмосферой.',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.internsIT.ivi_url,
              quote: 'Двое друзей без технического бэкграунда устраиваются стажёрами в крупную технологическую компанию.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.stripedTrip1961,
      rank: 3,
      reason: 'Проверенная классическая комедия с яркими героями и лёгким юмором на любой вечер.',
      reasons: [
        {
          condition_id: 'f-genre',
          condition_label: 'Комедия на вечер',
          text: 'Классика с простым, понятным и тёплым юмором для совместного просмотра.',
          status: 'interpreted',
          evidence: [
            {
              source: 'enrichment',
              title: 'Википедия: Полосатый рейс',
              url: 'https://ru.wikipedia.org/wiki/%D0%9F%D0%BE%D0%BB%D0%BE%D1%81%D0%B0%D1%82%D1%8B%D0%B9_%D1%80%D0%B5%D0%B9%D1%81',
              quote: 'Советская комедия 1961 года, один из лидеров проката.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.classmatesSeries,
      rank: 4,
      reason: 'Лёгкий сериал о друзьях студенческих лет, попадающих в забавные бытовые ситуации.',
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Атмосфера компании друзей',
          text: 'Комедийно-мелодраматический сериал о встрече старых друзей.',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.classmatesSeries.ivi_url,
              quote: 'Друзья студенческих лет встречаются спустя годы и впутываются в комичные бытовые авантюры.',
            },
          ],
        },
      ],
    },
    {
      ...CATALOG_POOL.noYearNoPoster,
      rank: 5,
      reason: 'Короткие комедийные скетчи о буднях команды разработки перед пятничным релизом.',
      reasons: [
        {
          condition_id: 's-mood',
          condition_label: 'Тема разработки',
          text: 'Лёгкий юмор об айти-буднях в формате коротких эпизодов.',
          status: 'interpreted',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.noYearNoPoster.ivi_url,
              quote: 'Короткие скетчи про будни айти-команды перед релизом в пятницу вечером.',
            },
          ],
        },
      ],
    },
  ];

  const historyResult = applyWatchHistoryFilter(candidates, input, 'hybrid', true);
  const afterFilter = Math.max(0, 1120 - historyResult.excluded_watched);

  return {
    request_id: makeRequestId(`mood:${effectiveLabel}:${(input.watchedKeys ?? []).join(',')}`),
    query: effectiveLabel,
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
          value: 'Лёгкая атмосфера для компании',
          source_phrase: null,
        },
      ],
      assumptions: [],
    },
    clarification: null,
    items: historyResult.items,
    unverified_items: [],
    empty_reason: historyResult.empty_reason,
    trace: {
      intent: 'recommend',
      route: 'hybrid',
      route_reason:
        'Отобраны комедии по каталогу и отранжированы по настроению, теме и атмосфере.',
      filters_applied: [{ field: 'genres', label: 'Жанр', value: 'Комедии' }],
      semantic_conditions: [effectiveLabel],
      candidates_total: 5000,
      candidates_after_filter: afterFilter,
      semantic_calls: 1,
      watch_history_status: historyResult.watch_history_status,
      excluded_watched: historyResult.excluded_watched,
      parser_cached: false,
      retrieval_method: 'bm25+dense',
      timings_ms: {
        parse_ms: 25,
        retrieval_ms: 40,
        filter_ms: 10,
        semantic_ms: 420,
        rank_ms: 2,
        total_ms: 485,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, effectiveLabel, input.file, input.linkUrl),
  };
}

function scenarioDexterBloodExpert(input: SearchInput): SearchResponse {
  const effectiveQuery =
    input.query.trim() ||
    'Сериал, где главный герой – убийца и работает экспертом по крови в полиции';

  const dexterItem: ResultItem = {
    ...CATALOG_POOL.dexter2006,
    rank: 1,
    reason:
      'Культовый детективный триллер о судмедэксперте полиции Майами, который тайно охотится на серийных убийц.',
    reasons: [
      {
        condition_id: 'f-type',
        condition_label: 'Тип',
        text: 'Тип в каталоге: Сериал.',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Карточка Иви',
            url: CATALOG_POOL.dexter2006.ivi_url,
            quote: 'Сериал',
          },
        ],
      },
      {
        condition_id: 's-killer',
        condition_label: 'главный герой – убийца',
        text: 'Совпадение в описании Иви:',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Описание Иви',
            url: CATALOG_POOL.dexter2006.ivi_url,
            quote:
              'Психопат по имени Декстер Морган – серийный убийца, взявший правосудие в собственные руки.',
          },
        ],
      },
      {
        condition_id: 's-blood-expert',
        condition_label: 'работает экспертом по крови в полиции',
        text: 'Совпадение в описании Иви:',
        status: 'confirmed',
        evidence: [
          {
            source: 'catalog',
            title: 'Описание Иви',
            url: CATALOG_POOL.dexter2006.ivi_url,
            quote:
              'Маньяк, работающий судмедэкспертом, втайне охотится на других убийц.',
          },
        ],
      },
    ],
  };

  const unverified: UnverifiedItem[] = [
    {
      ...CATALOG_POOL.dexterNewBlood2021,
      reasons: [
        {
          condition_id: 'f-type',
          condition_label: 'Тип',
          text: 'Тип в каталоге: Сериал.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Карточка Иви',
              url: CATALOG_POOL.dexterNewBlood2021.ivi_url,
              quote: 'Сериал',
            },
          ],
        },
        {
          condition_id: 's-killer',
          condition_label: 'главный герой – убийца',
          text: 'Совпадение в описании Иви:',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.dexterNewBlood2021.ivi_url,
              quote:
                'Долгожданное продолжение мирового хита о разборчивом убийце-психопате с личным кодексом',
            },
          ],
        },
      ],
      missing: ['«работает экспертом по крови в полиции» — в описании Иви об этом ничего нет'],
    },
    {
      ...CATALOG_POOL.mantis2017,
      reasons: [
        {
          condition_id: 'f-type',
          condition_label: 'Тип',
          text: 'Тип в каталоге: Сериал.',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Карточка Иви',
              url: CATALOG_POOL.mantis2017.ivi_url,
              quote: 'Сериал',
            },
          ],
        },
        {
          condition_id: 's-killer',
          condition_label: 'главный герой – убийца',
          text: 'Совпадение в описании Иви:',
          status: 'confirmed',
          evidence: [
            {
              source: 'catalog',
              title: 'Описание Иви',
              url: CATALOG_POOL.mantis2017.ivi_url,
              quote:
                'Осуждённая серийная убийца по прозвищу Богомол помогает полиции расследовать преступления',
            },
          ],
        },
      ],
      missing: ['«работает экспертом по крови в полиции» — в описании Иви об этом ничего нет'],
    },
  ];

  const historyResult = applyWatchHistoryFilter([dexterItem], input, 'hybrid', true);
  const afterFilter = Math.max(0, 864 - historyResult.excluded_watched);

  return {
    request_id: makeRequestId(`dexter:${effectiveQuery}:${(input.watchedKeys ?? []).join(',')}`),
    query: effectiveQuery,
    interpretation: {
      hard_filters: [
        {
          id: 'f-type',
          kind: 'filter',
          field: 'content_type',
          label: 'Тип',
          value: 'Сериал',
          source_phrase: 'Сериал',
        },
      ],
      semantic_conditions: [
        {
          id: 's-killer',
          kind: 'semantic',
          field: 'plot',
          label: 'Сюжет',
          value: 'главный герой – убийца',
          source_phrase: 'главный герой – убийца',
        },
        {
          id: 's-blood-expert',
          kind: 'semantic',
          field: 'profession',
          label: 'Профессия',
          value: 'работает экспертом по крови в полиции',
          source_phrase: 'работает экспертом по крови в полиции',
        },
      ],
      excluded: [],
      preferences: [],
      assumptions: [],
    },
    clarification: null,
    items: historyResult.items,
    unverified_items: unverified,
    empty_reason: historyResult.empty_reason,
    trace: {
      intent: 'recommend',
      route: 'hybrid',
      route_reason:
        'Тип контента отфильтрован по каталогу, сюжетные условия проверены по описаниям Иви.',
      filters_applied: [{ field: 'content_type', label: 'Тип', value: 'Сериал' }],
      semantic_conditions: [
        'главный герой – убийца',
        'работает экспертом по крови в полиции',
      ],
      candidates_total: 5000,
      candidates_after_filter: afterFilter,
      semantic_calls: 2,
      watch_history_status: historyResult.watch_history_status,
      excluded_watched: historyResult.excluded_watched,
      parser_cached: false,
      retrieval_method: 'bm25+dense',
      timings_ms: {
        parse_ms: 24,
        retrieval_ms: 46,
        filter_ms: 12,
        semantic_ms: 490,
        rank_ms: 3,
        total_ms: 562,
      },
    },
    input_analysis: buildInputAnalysis(input.modality, effectiveQuery, input.file, input.linkUrl),
  };
}

export type DemoPresetKey = 'dexter' | 'enrichment' | 'jets' | 'clarification';

export function isValidDemoPresetKey(value: string | null): value is DemoPresetKey {
  return (
    value === 'dexter' ||
    value === 'enrichment' ||
    value === 'jets' ||
    value === 'clarification'
  );
}

export function getDemoPreset(demoKey: string | null): { query: string; response: SearchResponse } | null {
  if (!isValidDemoPresetKey(demoKey)) return null;

  const makeInput = (query: string): SearchInput => ({
    modality: 'text',
    query,
    file: null,
    linkUrl: null,
    watchedKeys: [],
    hasProfile: false,
  });

  if (demoKey === 'dexter') {
    const query = 'Сериал, где главный герой – убийца и работает экспертом по крови в полиции';
    return {
      query,
      response: withMockModels(scenarioDexterBloodExpert(makeInput(query))),
    };
  }

  if (demoKey === 'enrichment') {
    const query = 'Комедия 1990-х, действие во Франции';
    return {
      query,
      response: withMockModels(scenario90sActionFrance(makeInput(query))),
    };
  }

  if (demoKey === 'clarification') {
    const query = 'Комедия во Франции';
    return {
      query,
      response: withMockModels(scenarioAmbiguousFrance(makeInput(query))),
    };
  }

  const query = 'Фильмы про бои на истребителях';
  return {
    query,
    response: withMockModels(scenarioFighterJets(makeInput(query), 'recommend')),
  };
}

function findDirectTitleMatches(rawQuery: string): CatalogItem[] {
  const q = rawQuery.trim().toLowerCase();
  if (!q) return [];

  // Similarity requests ("похожее на 1+1", "как Амели") are thematic recommendations, not direct rewatches
  if (/похож|вроде|в духе|напоминает|как фильм/.test(q)) {
    return [];
  }

  // Direct year disambiguation for "Экипаж 1979" / "Экипаж 2016"
  if (/экипаж/.test(q)) {
    if (/1979/.test(q)) return [CATALOG_POOL.crew1979];
    if (/2016/.test(q)) return [CATALOG_POOL.crew2016];
    return [CATALOG_POOL.crew1979, CATALOG_POOL.crew2016];
  }

  const cleaned = q
    .replace(/^(найди|найти|покажи|включи|хочу пересмотреть|пересмотреть|фильм|сериал)\s+/gi, '')
    .replace(/[«»"']/g, '')
    .trim();

  if (cleaned.length < 3) return [];

  return CATALOG_LIST.filter((item) => {
    const title = item.title.toLowerCase();
    return title === cleaned || (cleaned.length >= 4 && title.includes(cleaned));
  });
}

function withMockModels(response: SearchResponse): SearchResponse {
  const analysis = response.input_analysis;
  const retrievalMethod =
    response.trace.retrieval_method ??
    (response.trace.route === 'filters' ? 'rating' : 'bm25+dense');
  const usesDense = retrievalMethod === 'dense' || retrievalMethod === 'bm25+dense';
  const usesChecker = response.trace.route !== 'filters' && response.trace.semantic_calls > 0;
  const mediaTimings = analysis?.timings_ms;
  const mediaMsTotal =
    (mediaTimings?.link_ms ?? 0) +
    (mediaTimings?.whisper_ms ?? 0) +
    (mediaTimings?.vision_ms ?? 0);

  return {
    ...response,
    trace: {
      ...response.trace,
      parser_cached: response.trace.parser_cached ?? false,
      retrieval_method: retrievalMethod,
      timings_ms: {
        ...response.trace.timings_ms,
        ...(mediaTimings?.link_ms != null ? { link_ms: mediaTimings.link_ms } : {}),
        ...(mediaTimings?.whisper_ms != null ? { whisper_ms: mediaTimings.whisper_ms } : {}),
        ...(mediaTimings?.vision_ms != null ? { vision_ms: mediaTimings.vision_ms } : {}),
        total_ms: response.trace.timings_ms.total_ms + mediaMsTotal,
      },
      models: {
        parser: 'itmai:deepseek-v4.1-flash',
        ...(usesDense ? { embedding: 'BAAI/bge-m3' } : {}),
        ...(usesChecker ? { checker: 'itmai:deepseek-v4.1-flash' } : {}),
        ...(analysis?.extracted_text ? { whisper: 'Whisper large-v3-turbo' } : {}),
        ...(analysis?.media_context ? { vision: 'Qwen-VL' } : {}),
        ...response.trace.models,
      },
    },
  };
}

function resolveMockScenario(input: SearchInput, q: string): SearchResponse {
  if (input.modality === 'link') {
    return scenarioIdentifyByClip(input);
  }

  if (!q && (input.modality === 'image' || input.modality === 'video')) {
    return scenarioFighterJets(input, 'identify');
  }
  if (!q && input.modality === 'audio') {
    return scenarioGeneralMood(input);
  }

  if (/что за фильм|какой это фильм|по фрагмент|по сцен|где тигр|тигры на корабл/.test(q)) {
    return scenarioIdentifyByClip(input);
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
  if (/во франции/.test(q) && !/(действие|производ|оба варианта)/.test(q)) {
    return scenarioAmbiguousFrance(input);
  }
  if (input.modality === 'text' && /брызг|криминалист/.test(q)) {
    return scenarioNarrowing(input);
  }
  if (/декстер|эксперт.*кров|судмедэксперт|герой.*убийц/.test(q)) {
    return scenarioDexterBloodExpert(input);
  }
  if (/франц/.test(q) && /комед/.test(q)) {
    return scenarioFrenchComedies(input);
  }
  if (/истребител|лётчик|летчик|пилот|воздушн/.test(q)) {
    return scenarioFighterJets(input, 'recommend');
  }

  const directMatches = findDirectTitleMatches(q);
  if (directMatches.length > 0) {
    return scenarioDirectTitle(input, directMatches, null);
  }

  return scenarioGeneralMood(input);
}

export async function mockSearch(
  input: SearchInput,
  signal?: AbortSignal,
  onStage?: (stage: SearchStage) => void,
): Promise<SearchResponse> {
  const latency =
    input.modality === 'text' ? env.mockLatencyMs : env.mockLatencyMs + 350;
  const q = input.query.trim().toLowerCase();
  const response = /ошибка сервера|\b500\b/.test(q)
    ? null
    : withMockModels(resolveMockScenario(input, q));

  // «из кэша» — ответ приходит раньше любого этапа, как у разбора из кэша на стенде:
  // лента ещё на ракорде, а выдача уже есть.
  if (/из кэша/.test(q)) {
    await delayWithAbort(150, signal);
  } else if (onStage && response) {
    const pool = input.modality === 'text' && /брызг|криминалист/.test(q) ? mockNarrowingPool(input) : null;
    const step = Boolean(pool && input.narrowing?.length);
    // Шаг сужения с вопросом — без LLM: разбор из кэша, пул из памяти, доли секунды.
    const stepLatency = step && response.clarification ? 400 : latency;
    await emitMockStages(response, stepLatency, signal, onStage, pool, step);
  } else {
    await delayWithAbort(latency, signal);
  }

  if (!response) {
    throw new ApiError('server', 'Сервер вернул ошибку HTTP 500', {
      status: 500,
      detail: 'Simulated upstream inference error',
    });
  }
  return response;
}

function toCandidate(item: CatalogItem, matched?: string[]): CandidateCard {
  const { table, id, title, years, poster, content_type, ivi_rating, age_restriction } = item;
  const { genres, origin_country, synopsis, ivi_url } = item;
  return {
    table,
    id,
    title,
    years,
    poster,
    content_type,
    ivi_rating,
    age_restriction,
    genres,
    origin_country,
    synopsis,
    ivi_url,
    ...(matched ? { matched } : {}),
  };
}

/**
 * Этапы, как у потоковой ручки: черновые кандидаты (с парой лишних — их потом «вырежет»
 * отбор), затем кандидаты основного отбора. Доли задержки повторяют живой стенд:
 * превью через ~1 с, основной разбор ~20 с, проверка ~20 с.
 */
async function emitMockStages(
  response: SearchResponse,
  latency: number,
  signal: AbortSignal | undefined,
  onStage: (stage: SearchStage) => void,
  pool: CatalogItem[] | null = null,
  narrowingStep = false,
): Promise<void> {
  const started = performance.now();
  const at = () => Math.round(performance.now() - started);
  const found = [...response.items, ...response.unverified_items];
  const foundKeys = new Set(found.map(itemKey));
  const extras = CATALOG_LIST.filter((item) => !foundKeys.has(itemKey(item)));
  const offset = (response.request_id.length * 7) % Math.max(1, extras.length - 4);
  const decoys = extras.slice(offset, offset + 4);
  const trace = response.trace;

  await delayWithAbort(latency * 0.08, signal);
  // Шаг сужения: разбор из кэша, пул — прошлого шага; чернового превью нет, как на сервере.
  if (!narrowingStep) onStage({
    stage: 'preview',
    at_ms: at(),
    parser: 'openai/gpt-oss-120b',
    parse_ms: at(),
    candidates: [...found.slice(0, 3), decoys[0], ...found.slice(3), decoys[1], decoys[2]]
      .filter(Boolean)
      .slice(0, 8)
      .map((item) => toCandidate(item)),
  });

  await delayWithAbort(latency * 0.45, signal);
  onStage({
    stage: 'parse',
    at_ms: at(),
    parse_ms: at(),
    parser: trace.models?.parser ?? 'itmai:deepseek-v4.1-flash',
    parser_cached: false,
    intent: trace.intent,
    route: trace.route,
    route_reason: trace.route_reason,
    search_mode: trace.intent === 'identify' ? 'identify' : 'recommend',
    interpretation: response.interpretation,
  });
  onStage({
    stage: 'retrieval',
    at_ms: at(),
    retrieval_ms: 4,
    retrieval_method: trace.retrieval_method ?? 'bm25',
    embedding: trace.models?.embedding ?? null,
    candidates_total: trace.candidates_total ?? CATALOG_LIST.length,
    candidates_after_filter: trace.candidates_after_filter,
    watch_history_status: trace.watch_history_status,
    excluded_watched: trace.excluded_watched,
    top: found.map((item) => item.title).slice(0, 5),
    // Найденное выполняет условия каталога (как у живого отбора), лишний кандидат — нет.
    candidates: (pool ?? [...found, decoys[3]])
      .filter(Boolean)
      .slice(0, 8)
      .map((item) =>
        toCandidate(
          item,
          foundKeys.has(itemKey(item)) ? response.interpretation.hard_filters.map((c) => c.id) : [],
        ),
      ),
  });

  if (trace.route !== 'filters') {
    onStage({
      stage: 'check',
      at_ms: at(),
      candidates: Math.min(8, found.length + 1),
      conditions: trace.semantic_conditions?.length ?? 1,
    });
  }
  await delayWithAbort(latency * 0.47, signal);
}
