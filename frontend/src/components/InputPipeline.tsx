import type {
  Condition,
  Interpretation,
  Modality,
  PipelineStep,
  RetrievalMethod,
  SearchProgress,
  SearchResponse,
  WatchHistoryStatus,
} from '../api/types';
import { INTENT_LABELS, ROUTE_LABELS } from '../config/labels';
import { useNow } from '../hooks/useNow';
import { formatCount, formatMs, getMediaSummary } from '../utils/format';
import { CloseIcon } from './Icons';
import './InputPipeline.css';

interface InputPipelineProps {
  isOpen: boolean;
  response: SearchResponse | null;
  loadingModality: Modality | null;
  /** Текст запроса в работе — для шага «Вход» до прихода ответа. */
  loadingQuery?: string;
  /** Этапы, уже пришедшие из потокового поиска. */
  progress?: SearchProgress;
  startedAt?: number | null;
  onClose: () => void;
}

interface PipelineDisplayStep {
  title: string;
  /** Модель или компонент, выполняющий шаг. */
  model?: string;
  /** 1–2 предложения: что буквально происходит на шаге. */
  detail: string;
  /** Факты из ответа: цитаты, «фраза → условие», числа. */
  facts?: string[];
  durationLabel?: string;
  tone?: 'default' | 'green' | 'warn';
  /** Для хода поиска в процессе: шаг идёт сейчас или ещё не начат. */
  state?: 'running' | 'pending';
}

const DEFAULT_PARSER_MODEL = 'deepseek-v4.1-flash';
const DEFAULT_EMBEDDING_MODEL = 'BAAI/bge-m3';
const DEFAULT_WHISPER_MODEL = 'Whisper large-v3-turbo';
const DEFAULT_VISION_MODEL = 'Qwen-VL';

const LOADING_STEPS_BY_MODALITY: Record<Modality, PipelineDisplayStep[]> = {
  link: [
    { title: 'Загрузка ролика', model: 'yt-dlp', detail: 'Скачиваем ролик и делим на кадры и звук…' },
    { title: 'Разбор транскрибации', model: DEFAULT_WHISPER_MODEL, detail: 'Распознаём речь из звуковой дорожки…' },
    { title: 'Разбор вижн-модели', model: `CLIP + ${DEFAULT_VISION_MODEL}`, detail: 'Описываем самые разные кадры…' },
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Переводим контекст в условия поиска…' },
    { title: 'Отбор и смысловой поиск', model: `BM25 + ${DEFAULT_EMBEDDING_MODEL}`, detail: 'Ищем совпадения в каталоге…' },
  ],
  video: [
    { title: 'Разбор транскрибации', model: DEFAULT_WHISPER_MODEL, detail: 'Распознаём речь из аудиодорожки…' },
    { title: 'Разбор вижн-модели', model: `CLIP + ${DEFAULT_VISION_MODEL}`, detail: 'Описываем ключевые кадры…' },
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Переводим контекст в условия поиска…' },
    { title: 'Отбор и смысловой поиск', model: `BM25 + ${DEFAULT_EMBEDDING_MODEL}`, detail: 'Ищем совпадения в каталоге…' },
  ],
  audio: [
    { title: 'Разбор транскрибации', model: DEFAULT_WHISPER_MODEL, detail: 'Переводим запись в текст…' },
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Выделяем условия из расшифровки…' },
    { title: 'Отбор и смысловой поиск', model: `BM25 + ${DEFAULT_EMBEDDING_MODEL}`, detail: 'Ищем подходящие фильмы и сериалы…' },
  ],
  image: [
    { title: 'Разбор вижн-модели', model: DEFAULT_VISION_MODEL, detail: 'Описываем место, эпоху, действия и предметы…' },
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Формируем описание сцены для поиска…' },
    { title: 'Отбор и смысловой поиск', model: `BM25 + ${DEFAULT_EMBEDDING_MODEL}`, detail: 'Ищем совпадения в каталоге…' },
  ],
  text: [
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Выделяем фильтры и смысловые условия…' },
    { title: 'Выбор маршрута', model: 'правила в коде (без LLM)', detail: 'Решаем, нужен ли смысловой поиск…' },
    { title: 'Отбор по каталогу', model: 'фильтры каталога', detail: 'Ищем подходящие фильмы и сериалы…' },
  ],
};

const MODALITY_INPUT_LABELS: Record<Modality, string> = {
  text: 'Текстовый запрос.',
  audio: 'Голосовая запись или аудиофайл.',
  video: 'Видеофайл.',
  image: 'Кадр или скриншот.',
  link: 'Ссылка на ролик.',
};

function cleanModelList(raw?: string): string {
  if (!raw) return '';
  return raw
    .split(',')
    .map((part) => part.trim().replace(/^(itmai:|openai\/)/i, ''))
    .filter(Boolean)
    .join(', ');
}

function formatOptionalMs(ms?: number | null): string {
  if (ms === undefined || ms === null || !Number.isFinite(ms)) {
    return '—';
  }
  return formatMs(ms);
}

function pluralCalls(n: number): string {
  const abs = Math.abs(n) % 100;
  const mod10 = abs % 10;
  if (abs >= 11 && abs <= 14) return 'вызовов';
  if (mod10 === 1) return 'вызов';
  if (mod10 >= 2 && mod10 <= 4) return 'вызова';
  return 'вызовов';
}

function quote(text: string): string {
  const t = text.trim();
  return t.startsWith('«') ? t : `«${t}»`;
}

function conditionFact(cond: Condition, suffix: string): string {
  const body = `${cond.label}: ${cond.value}${suffix}`;
  const phrase = cond.source_phrase?.trim();
  return phrase ? `«${phrase}» → ${body}` : body;
}

function isOnlyUrl(text: string): boolean {
  return /^https?:\/\/\S+$/i.test(text.trim());
}

function resolveRetrievalMethod(response: SearchResponse, embeddingModel: string): RetrievalMethod {
  const { trace } = response;
  if (trace.retrieval_method) {
    return trace.retrieval_method;
  }
  if (trace.route === 'filters') {
    return 'rating';
  }
  return embeddingModel ? 'bm25+dense' : 'bm25';
}

function describeRetrievalMethod(method: RetrievalMethod, embeddingModel: string): string {
  switch (method) {
    case 'rating':
      return 'по рейтингу (в запросе нет смысловой части)';
    case 'bm25':
      return 'по словам (BM25)';
    case 'dense':
      return embeddingModel
        ? `по векторам (${embeddingModel})`
        : 'по векторам';
    case 'bm25+dense':
      return embeddingModel
        ? `слова (BM25) + векторы ${embeddingModel} (RRF)`
        : 'слова (BM25) + векторы (RRF)';
    case 'none':
      return 'списки кандидатов не строились';
  }
}

function headerRetrievalLabel(method: RetrievalMethod, embeddingModel: string): string {
  switch (method) {
    case 'rating':
      return 'фильтры каталога · рейтинг';
    case 'bm25':
      return 'BM25';
    case 'dense':
      return embeddingModel || 'векторы';
    case 'bm25+dense':
      return embeddingModel ? `BM25 + ${embeddingModel}` : 'BM25 + векторы';
    case 'none':
      return 'фильтры каталога';
  }
}

function buildHeaderModelsSummary(
  response: SearchResponse | null,
  loadingModality: Modality | null,
): string {
  if (loadingModality) {
    if (loadingModality === 'link' || loadingModality === 'video') {
      return `${DEFAULT_WHISPER_MODEL} + ${DEFAULT_VISION_MODEL} → ${DEFAULT_PARSER_MODEL}`;
    }
    if (loadingModality === 'audio') {
      return `${DEFAULT_WHISPER_MODEL} → ${DEFAULT_PARSER_MODEL}`;
    }
    if (loadingModality === 'image') {
      return `${DEFAULT_VISION_MODEL} → ${DEFAULT_PARSER_MODEL}`;
    }
    return DEFAULT_PARSER_MODEL;
  }

  if (!response) return '';

  const { trace } = response;
  const analysis = response.input_analysis;
  const parserModel = cleanModelList(trace.models?.parser) || DEFAULT_PARSER_MODEL;
  const embeddingModel = cleanModelList(trace.models?.embedding);
  const checkerModel = cleanModelList(trace.models?.checker);
  const whisperModel = cleanModelList(trace.models?.whisper);
  const visionModel = cleanModelList(trace.models?.vision);

  const chain: string[] = [];
  if (analysis && analysis.modality !== 'text') {
    const mediaModels: string[] = [];
    if (whisperModel) mediaModels.push(whisperModel);
    if (visionModel) mediaModels.push(visionModel);
    if (mediaModels.length > 0) {
      chain.push(mediaModels.join(' + '));
    }
  }

  chain.push(trace.parser_cached ? `${parserModel} (из кэша)` : parserModel);

  const method = resolveRetrievalMethod(response, embeddingModel);
  chain.push(headerRetrievalLabel(method, embeddingModel));

  if (checkerModel) {
    chain.push(`проверка: ${checkerModel}`);
  }

  return chain.join(' → ');
}

function interpretationFacts(interpretation: Interpretation): string[] {
  const facts: string[] = [
    ...interpretation.hard_filters.map((c) => conditionFact(c, ' (поле каталога)')),
    ...interpretation.semantic_conditions.map((c) => conditionFact(c, ' (смысловое условие)')),
    ...interpretation.excluded.map((c) => {
      const phrase = c.source_phrase?.trim();
      const body = `исключить: ${c.value}`;
      return phrase ? `«${phrase}» → ${body}` : body;
    }),
    ...interpretation.preferences.map((c) => conditionFact(c, ' (мягкое пожелание)')),
  ];
  return facts.length > 0 ? facts : ['Условий в запросе нет.'];
}

function poolSummary(after: number, total: number | undefined, hasFilters: boolean): string {
  const afterLabel = formatCount(after);
  const hasTotal = total !== undefined && total > 0;
  return hasFilters
    ? hasTotal
      ? `Фильтры каталога оставили ${afterLabel} из ${formatCount(total)} позиций.`
      : `Фильтры каталога оставили ${afterLabel} позиций.`
    : `Фильтров нет — поиск идёт по всему каталогу (${afterLabel} позиций).`;
}

function watchHistoryFact(
  status: WatchHistoryStatus,
  excluded: number,
): { fact?: string; warn: boolean } {
  if (status === 'applied' && excluded > 0) {
    return {
      fact: `Скрыто ${formatCount(excluded)} просмотренных — до сортировки, чтобы не занимали места в выдаче.`,
      warn: false,
    };
  }
  if (status === 'skipped') {
    return { fact: 'История просмотров не применяется: ищем конкретный тайтл.', warn: false };
  }
  if (status === 'unavailable') {
    return { fact: 'Историю просмотров учесть не удалось — выдача базовая.', warn: true };
  }
  return { warn: false };
}

const PARSE_DETAIL =
  'Парсер переводит фразу в структурированные условия и сверяет значения фильтров со словарём каталога.';

const MEDIA_STEP_MODEL: Record<PipelineStep['kind'], string> = {
  link: 'yt-dlp',
  whisper: DEFAULT_WHISPER_MODEL,
  vision: DEFAULT_VISION_MODEL,
  llm: DEFAULT_PARSER_MODEL,
};

/** Готовый шаг разбора медиа (из этапов link/media) — как в итоговой трассе. */
function mediaDisplayStep(step: PipelineStep): PipelineDisplayStep {
  const fallback = step.status === 'skipped' ? 'Шаг пропущен.' : step.status === 'failed' ? 'Шаг не удался.' : 'Готово.';
  return {
    title: step.label,
    model: step.label === 'Отбор кадров' ? 'CLIP' : MEDIA_STEP_MODEL[step.kind],
    detail: step.output.trim() || fallback,
    durationLabel: step.ms !== null ? formatMs(step.ms) : undefined,
    tone: step.status === 'failed' ? 'warn' : 'default',
  };
}

/**
 * Разбор медиа вживую: ролик скачан (link) → кадры отобраны (frames) → речь и сцена
 * разобраны (media). Шаг в работе помечен state, время — от предыдущего этапа.
 */
function buildLiveMediaSteps(
  modality: Exclude<Modality, 'text'>,
  progress: SearchProgress,
  elapsedMs: number,
): PipelineDisplayStep[] {
  if (progress.media) return progress.media.steps.map(mediaDisplayStep);

  const steps: PipelineDisplayStep[] = [];
  let sinceMs = 0;
  if (modality === 'link') {
    if (!progress.link) {
      return [
        {
          title: 'Скачивание ролика',
          model: 'yt-dlp',
          detail: 'Скачиваем ролик (до 3 минут): видеоряд уйдёт на кадры, звук — на распознавание речи…',
          durationLabel: formatMs(elapsedMs),
          state: 'running',
        },
        { title: 'Отбор кадров', model: 'CLIP', detail: 'После скачивания.', state: 'pending' },
      ];
    }
    steps.push(...progress.link.steps.map(mediaDisplayStep));
    sinceMs = progress.link.at_ms;
  }

  if (modality === 'link' || modality === 'video') {
    if (!progress.frames) {
      steps.push(
        {
          title: 'Отбор кадров',
          model: 'CLIP',
          detail: 'Кадр в секунду: тёмные, однотонные, смазанные и похожие отсекаются…',
          durationLabel: formatMs(Math.max(0, elapsedMs - sinceMs)),
          state: 'running',
        },
        { title: 'Речь и описание кадров', detail: 'После отбора кадров.', state: 'pending' },
      );
      return steps;
    }
    steps.push({
      title: 'Отбор кадров',
      model: 'CLIP',
      detail: progress.frames.frames,
      durationLabel: formatMs(Math.max(0, progress.frames.at_ms - sinceMs)),
    });
    sinceMs = progress.frames.at_ms;
  }

  steps.push(
    modality === 'audio'
      ? { title: 'Распознавание речи', model: DEFAULT_WHISPER_MODEL, detail: 'Переводим запись в текст…' }
      : modality === 'image'
        ? { title: 'Описание кадра', model: DEFAULT_VISION_MODEL, detail: 'Описываем место, эпоху, действия и предметы…' }
        : {
            title: 'Речь и описание кадров',
            model: `${DEFAULT_WHISPER_MODEL} + ${DEFAULT_VISION_MODEL}`,
            detail: 'Распознаём речь и описываем 4 самых разных кадра…',
          },
  );
  steps[steps.length - 1] = {
    ...steps[steps.length - 1],
    durationLabel: formatMs(Math.max(0, elapsedMs - sinceMs)),
    state: 'running',
  };
  return steps;
}

/**
 * Ход поиска, пока ответа нет: шаги заполняются по мере прихода этапов
 * (медиа → черновой отбор → разбор → отбор → проверка). Заголовки те же, что в итоговой
 * трассе, — после ответа её шаги встают на те же места.
 */
function buildLiveSteps(
  modality: Modality,
  query: string,
  progress: SearchProgress,
  elapsedMs: number,
): PipelineDisplayStep[] {
  const { preview, parse, retrieval, check } = progress;
  const steps: PipelineDisplayStep[] = [
    {
      title: 'Вход',
      detail: MODALITY_INPUT_LABELS[modality],
      facts: query.trim() ? [`Запрос: ${quote(query)}`] : undefined,
    },
  ];

  if (modality === 'text') {
    steps.push({ title: 'Контекст для парсера', detail: 'В LLM-парсер уходит текст запроса как есть.' });
  } else {
    const mediaSteps = buildLiveMediaSteps(modality, progress, elapsedMs);
    steps.push(...mediaSteps);
    if (mediaSteps.some((step) => step.state)) {
      steps.push(
        { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'После разбора медиа.', state: 'pending' },
        { title: 'Отбор по каталогу', detail: 'После разбора.', state: 'pending' },
      );
      return steps;
    }
  }
  // Медиа разобрано (или его нет) — отсюда считаем время разбора запроса.
  const parseStartMs = progress.media?.at_ms ?? 0;

  if (preview) {
    steps.push({
      title: 'Черновой отбор',
      model: cleanModelList(preview.parser),
      detail:
        'Быстрая модель разбирает запрос вчерне, пока думает основная: её кандидаты крутятся на ленте и в выдачу не попадают.',
      facts:
        preview.candidates.length > 0
          ? [`Кандидаты: ${preview.candidates.map((c) => c.title).join(', ')}.`]
          : ['Кандидатов не нашлось.'],
      durationLabel: formatMs(preview.parse_ms),
    });
  }

  if (!parse) {
    steps.push(
      {
        title: 'Разбор запроса',
        model: DEFAULT_PARSER_MODEL,
        detail: `${PARSE_DETAIL} Ждём ответ модели…`,
        durationLabel: formatMs(Math.max(0, elapsedMs - parseStartMs)),
        state: 'running',
      },
      { title: 'Выбор маршрута', model: 'правила в коде (без LLM)', detail: 'После разбора.', state: 'pending' },
      { title: 'Отбор по каталогу', detail: 'После разбора.', state: 'pending' },
      { title: 'Смысловой поиск и проверка условий', detail: 'После отбора.', state: 'pending' },
    );
  } else {
    const parserModel = cleanModelList(parse.parser) || DEFAULT_PARSER_MODEL;
    const task = INTENT_LABELS[parse.intent].title.toLowerCase();
    steps.push(
      {
        title: 'Разбор запроса',
        model: parse.parser_cached ? `${parserModel} · из кэша` : parserModel,
        detail: parse.parser_cached
          ? `Разбор взят из кэша без вызова провайдера. Задача: ${task}.`
          : `${PARSE_DETAIL} Задача: ${task}.`,
        facts: interpretationFacts(parse.interpretation),
        durationLabel: formatMs(parse.parse_ms),
      },
      {
        title: 'Выбор маршрута',
        model: 'правила в коде (без LLM)',
        detail: `${ROUTE_LABELS[parse.route].title}. Маршрут выбирает код по заполненным полям, а не модель.`,
        facts: parse.route_reason?.trim() ? [parse.route_reason.trim()] : undefined,
      },
    );

    if (!retrieval) {
      steps.push(
        {
          title: 'Отбор по каталогу',
          detail: 'Ищем кандидатов в каталоге…',
          durationLabel: formatMs(Math.max(0, elapsedMs - parse.at_ms)),
          state: 'running',
        },
        { title: 'Смысловой поиск и проверка условий', detail: 'После отбора.', state: 'pending' },
      );
    } else {
      const embeddingModel = cleanModelList(retrieval.embedding ?? undefined);
      const hasFilters = parse.interpretation.hard_filters.length > 0;
      const history = watchHistoryFact(retrieval.watch_history_status, retrieval.excluded_watched);
      const facts: string[] = [];
      if (history.fact) facts.push(history.fact);
      if (retrieval.top.length > 0) facts.push(`Ближайшие кандидаты: ${retrieval.top.join(', ')}.`);
      steps.push({
        title: 'Отбор по каталогу',
        model: headerRetrievalLabel(retrieval.retrieval_method, embeddingModel),
        detail: `${poolSummary(retrieval.candidates_after_filter, retrieval.candidates_total, hasFilters)} Способ отбора: ${describeRetrievalMethod(retrieval.retrieval_method, embeddingModel)}.`,
        facts: facts.length > 0 ? facts : undefined,
        durationLabel: formatMs(retrieval.retrieval_ms ?? Math.max(0, retrieval.at_ms - parse.at_ms)),
        tone: history.warn ? 'warn' : 'default',
      });
      steps.push(
        check
          ? {
              title: 'Смысловой поиск и проверка условий',
              model: `проверка: ${DEFAULT_PARSER_MODEL}`,
              detail: `Проверяем ${formatCount(check.candidates)} кандидатов по ${formatCount(check.conditions)} условиям: модель ищет подтверждение в описаниях Иви и цитирует его.`,
              durationLabel: formatMs(Math.max(0, elapsedMs - check.at_ms)),
              state: 'running',
            }
          : {
              title: 'Смысловой поиск и проверка условий',
              detail: 'Собираем выдачу…',
              state: 'running',
            },
      );
    }
  }

  steps.push({
    title: 'Итоговое время',
    detail: 'Суммарное время выполнения поискового конвейера.',
    durationLabel: formatMs(elapsedMs),
    state: 'pending',
  });
  return steps;
}

function buildSteps(response: SearchResponse): PipelineDisplayStep[] {
  const steps: PipelineDisplayStep[] = [];
  const { trace, interpretation } = response;
  const analysis = response.input_analysis;
  const modality: Modality = analysis?.modality ?? 'text';
  const isMedia = modality !== 'text';
  const userQuery = response.query.trim();
  // Бэкенд отдаёт разбор медиа шагами (input_analysis.steps); extracted_text и
  // media_context — поля моков, читаем их, если шагов нет.
  const doneStep = (kind: PipelineStep['kind']) =>
    analysis?.steps?.find((step) => step.kind === kind && step.status === 'done');
  const extracted = isMedia
    ? analysis?.extracted_text?.trim() || doneStep('whisper')?.output.trim() || ''
    : '';
  const mediaContext = isMedia
    ? analysis?.media_context?.trim() || doneStep('vision')?.output.trim() || ''
    : '';

  const parserModel = cleanModelList(trace.models?.parser) || DEFAULT_PARSER_MODEL;
  const embeddingModel = cleanModelList(trace.models?.embedding);
  const checkerModel = cleanModelList(trace.models?.checker);
  const whisperModel = cleanModelList(trace.models?.whisper);
  const visionModel = cleanModelList(trace.models?.vision);
  const retrievalMethod = resolveRetrievalMethod(response, embeddingModel);

  const linkMs = trace.timings_ms.link_ms ?? analysis?.timings_ms?.link_ms ?? doneStep('link')?.ms;
  const whisperMs =
    trace.timings_ms.whisper_ms ?? analysis?.timings_ms?.whisper_ms ?? doneStep('whisper')?.ms;
  const visionMs =
    trace.timings_ms.vision_ms ?? analysis?.timings_ms?.vision_ms ?? doneStep('vision')?.ms;

  // 1. Вход
  steps.push({
    title: 'Вход',
    detail: MODALITY_INPUT_LABELS[modality],
    facts: userQuery ? [`Запрос: ${quote(userQuery)}`] : undefined,
  });

  // 2–4. Обработка медиа
  if (modality === 'link') {
    steps.push({
      title: 'Загрузка ролика',
      model: 'yt-dlp',
      detail:
        'Бэкенд скачивает ролик (до 3 минут): видеоряд уходит на кадры, звуковая дорожка — на распознавание речи.',
      durationLabel: formatOptionalMs(linkMs),
    });
  }

  if (extracted) {
    steps.push({
      title: 'Разбор транскрибации',
      model: whisperModel || undefined,
      detail:
        'Распознаётся речь из звуковой дорожки, тишина и музыка отсекаются (VAD). Распознанная реплика — кандидат, а не факт.',
      facts: [quote(extracted)],
      durationLabel: formatOptionalMs(whisperMs),
    });
  }

  // Отбор кадров: сколько отсеяно тёмных, смазанных и похожих (по цвету и CLIP-векторам).
  const framesStep = analysis?.steps?.find((step) => step.kind === 'vision' && step.label === 'Отбор кадров');
  const framesByClip = framesStep?.output.includes('CLIP-векторы') ?? false;

  if (mediaContext) {
    const resolvedVisionModel = visionModel
      ? modality === 'image'
        ? visionModel
        : framesByClip
          ? `CLIP + ${visionModel}`
          : visionModel
      : undefined;
    steps.push({
      title: 'Разбор вижн-модели',
      model: resolvedVisionModel,
      detail:
        modality === 'image'
          ? 'Вижн-модель описывает кадр: место, эпоха, кто в кадре, действия и предметы — без распознавания лиц.'
          : 'Из ролика берётся кадр в секунду, тёмные, однотонные и смазанные отсекаются, похожие убираются по цвету и CLIP-векторам, 4 самых разных кадра описывает вижн-модель.',
      facts: framesStep ? [`Кадры: ${framesStep.output}`, mediaContext] : [mediaContext],
      durationLabel: formatOptionalMs(visionMs),
    });
  }

  if (isMedia && !extracted && !mediaContext && analysis) {
    const fallback = getMediaSummary(analysis);
    if (fallback) {
      steps.push({
        title: 'Разбор фрагмента',
        detail: 'Из фрагмента извлечено описание для поиска.',
        facts: [fallback],
        durationLabel: formatOptionalMs(visionMs ?? whisperMs ?? linkMs),
      });
    }
  }

  // 5. Контекст для парсера
  if (isMedia) {
    const contextFacts: string[] = [];
    if (userQuery && !isOnlyUrl(userQuery)) {
      contextFacts.push(`Запрос пользователя: ${quote(userQuery)}`);
    }
    if (extracted) contextFacts.push(`Расшифровка речи: ${extracted}`);
    if (mediaContext) contextFacts.push(`Описание сцены: ${mediaContext}`);
    steps.push({
      title: 'Контекст для парсера',
      detail: 'В LLM-парсер уходит собранный контекст:',
      facts: contextFacts.length > 0 ? contextFacts : undefined,
    });
  } else {
    steps.push({
      title: 'Контекст для парсера',
      detail: 'В LLM-парсер уходит текст запроса как есть.',
    });
  }

  // 6. Разбор запроса
  const parseMs = trace.timings_ms.parse_ms;
  const parseDetail = trace.parser_cached
    ? `Разбор взят из кэша без вызова провайдера. Задача: ${INTENT_LABELS[trace.intent].title.toLowerCase()}.`
    : `Парсер переводит фразу в структурированные условия и сверяет значения фильтров со словарём каталога. Задача: ${INTENT_LABELS[trace.intent].title.toLowerCase()}.`;
  steps.push({
    title: 'Разбор запроса',
    model: trace.parser_cached ? `${parserModel} · из кэша` : parserModel,
    detail: parseDetail,
    facts: interpretationFacts(interpretation),
    durationLabel: formatOptionalMs(parseMs),
  });

  // 7. Выбор маршрута
  steps.push({
    title: 'Выбор маршрута',
    model: 'правила в коде (без LLM)',
    detail: `${ROUTE_LABELS[trace.route].title}. Маршрут выбирает код по заполненным полям, а не модель.`,
    facts: trace.route_reason?.trim() ? [trace.route_reason.trim()] : undefined,
  });

  // 8. Отбор по каталогу
  const hasFilters =
    (trace.filters_applied?.length ?? 0) > 0 || interpretation.hard_filters.length > 0;
  const pool = poolSummary(trace.candidates_after_filter, trace.candidates_total, hasFilters);

  const methodSummary = `Способ отбора: ${describeRetrievalMethod(retrievalMethod, embeddingModel)}.`;

  const poolFacts: string[] = [];
  const history = watchHistoryFact(trace.watch_history_status, trace.excluded_watched);
  if (history.fact) poolFacts.push(history.fact);
  const poolTone: PipelineDisplayStep['tone'] = history.warn ? 'warn' : 'default';
  if (interpretation.excluded.length > 0) {
    poolFacts.push('Из пула убраны позиции с исключёнными темами.');
  }

  const filterMs = trace.timings_ms.filter_ms;
  const rankMs = trace.timings_ms.rank_ms;
  const innerParts: string[] = [];
  if (filterMs != null) innerParts.push(`фильтрация — ${formatMs(filterMs)}`);
  if (rankMs != null) innerParts.push(`слияние и сортировка — ${formatMs(rankMs)}`);
  if (innerParts.length > 0) {
    poolFacts.push(`В том числе внутри отбора: ${innerParts.join(', ')}.`);
  }

  steps.push({
    title: 'Отбор по каталогу',
    model: headerRetrievalLabel(retrievalMethod, embeddingModel),
    detail: `${pool} ${methodSummary}`,
    facts: poolFacts.length > 0 ? poolFacts : undefined,
    durationLabel: formatOptionalMs(trace.timings_ms.retrieval_ms),
    tone: poolTone,
  });

  // 9. Смысловой поиск и проверка условий
  let confirmed = 0;
  let interpreted = 0;
  for (const item of response.items) {
    for (const reason of item.reasons) {
      if (reason.status === 'confirmed') confirmed += 1;
      else if (reason.status === 'interpreted') interpreted += 1;
    }
  }
  const semanticFacts: string[] = [];
  const searchText = [
    ...interpretation.semantic_conditions.map((c) => c.value),
    ...interpretation.preferences.map((c) => c.value),
  ]
    .map((v) => v.trim())
    .filter(Boolean)
    .join('; ');
  if (searchText) semanticFacts.push(`Текст поиска: ${searchText}`);
  if (confirmed > 0) semanticFacts.push(`Подтверждено полями каталога и фактами: ${confirmed}`);
  if (interpreted > 0) {
    semanticFacts.push(`Совпадение по смыслу описания, фактом не проверено: ${interpreted}`);
  }
  if (response.unverified_items.length > 0) {
    semanticFacts.push(`Требуют проверки: ${response.unverified_items.length}`);
  }
  if (response.clarification) {
    semanticFacts.push(`Уточняющий вопрос: ${response.clarification.question}`);
  }
  if (response.empty_reason) {
    semanticFacts.push(`Причина пустой выдачи: ${response.empty_reason}`);
  }

  const semanticMs = trace.timings_ms.semantic_ms;
  const semanticSkipped = !embeddingModel && !checkerModel && semanticMs == null;

  if (semanticSkipped) {
    steps.push({
      title: 'Смысловой поиск и проверка условий',
      model: 'не выполнялись',
      detail:
        retrievalMethod === 'rating'
          ? 'Смысловой части в запросе нет — выдача отсортирована по рейтингу Иви.'
          : retrievalMethod === 'bm25'
            ? 'Использован только поиск по словам (BM25), векторная модель и проверка условий не запускались.'
            : 'Нейросетевой смысловой поиск и проверка условий не запускались.',
      facts: semanticFacts.length > 0 ? semanticFacts : undefined,
      durationLabel: '—',
      tone: trace.route === 'filters' ? 'green' : 'default',
    });
  } else {
    const modelParts: string[] = [];
    if (embeddingModel) modelParts.push(`эмбеддер: ${embeddingModel}`);
    if (checkerModel) modelParts.push(`проверка: ${checkerModel}`);

    const detailParts: string[] = [];
    if (embeddingModel) {
      detailParts.push(`Векторный поиск ${embeddingModel} по смыслу сюжета.`);
    }
    if (checkerModel) {
      detailParts.push('Проверка смысловых условий по карточкам каталога.');
    }
    if (embeddingModel && retrievalMethod !== 'rating') {
      semanticFacts.push('Кодирование запроса эмбеддером входит и во время отбора, и во время этого шага.');
    }
    if (trace.semantic_calls > 0) {
      detailParts.push(`Всего обращений к смысловым моделям: ${trace.semantic_calls} ${pluralCalls(trace.semantic_calls)}.`);
    }
    detailParts.push(
      response.items.length > 0
        ? `В выдаче ${response.items.length} из топ-5.`
        : 'Подтверждённых позиций в выдаче нет.',
    );

    steps.push({
      title: 'Смысловой поиск и проверка условий',
      model: modelParts.length > 0 ? modelParts.join(' · ') : undefined,
      detail: detailParts.join(' '),
      facts: semanticFacts.length > 0 ? semanticFacts : undefined,
      durationLabel: formatOptionalMs(semanticMs),
    });
  }

  // 10. Итоговое время
  steps.push({
    title: 'Итоговое время',
    detail: 'Суммарное время выполнения поискового конвейера.',
    durationLabel: formatOptionalMs(trace.timings_ms.total_ms),
  });

  return steps;
}

export function InputPipeline({
  isOpen,
  response,
  loadingModality,
  loadingQuery = '',
  progress = {},
  startedAt = null,
  onClose,
}: InputPipelineProps) {
  // Все модальности идут потоком: ход виден вживую, пока нет ответа.
  const live = loadingModality !== null && startedAt !== null;
  const now = useNow(live && isOpen);
  if (!loadingModality && !response) {
    return null;
  }
  const elapsedMs = live ? Math.max(0, now - (startedAt ?? now)) : 0;

  const steps = loadingModality
    ? live
      ? buildLiveSteps(loadingModality, loadingQuery, progress, elapsedMs)
      : LOADING_STEPS_BY_MODALITY[loadingModality]
    : response
      ? buildSteps(response)
      : [];

  if (steps.length === 0) {
    return null;
  }

  const headerModels = buildHeaderModelsSummary(response, loadingModality);

  return (
    <>
      {isOpen && (
        <div
          className="pipeline-mobile-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`pipeline-sidebar ${isOpen ? 'pipeline-sidebar--open' : 'pipeline-sidebar--collapsed'}`}
        aria-label="Ход поиска"
      >
        <div className="pipeline-sidebar-inner">
          <div className="pipeline-sidebar-header">
            <div className="pipeline-sidebar-head-text">
              <div className="pipeline-sidebar-title-row">
                <span className="pipeline-sidebar-title">Ход поиска</span>
                {loadingModality && (
                  <span className="pipeline-sidebar-status">
                    выполняется…{live ? ` ${Math.floor(elapsedMs / 1000)} с` : ''}
                  </span>
                )}
              </div>
              {headerModels && (
                <div className="pipeline-sidebar-models">{headerModels}</div>
              )}
            </div>

            <button
              type="button"
              className="pipeline-sidebar-close"
              aria-label="Свернуть ход поиска"
              title="Свернуть"
              onClick={onClose}
            >
              <CloseIcon />
            </button>
          </div>

          <div className="pipeline-sidebar-body">
            <ol className="pipeline-steps">
              {steps.map((step, index) => {
                const toneClass =
                  step.tone === 'green'
                    ? 'pipeline-step--green'
                    : step.tone === 'warn'
                      ? 'pipeline-step--warn'
                      : '';
                const stateClass = step.state ? `pipeline-step--${step.state}` : '';

                return (
                  <li
                    key={`${index}-${step.title}`}
                    className={`pipeline-step ${toneClass} ${stateClass}`}
                    aria-busy={step.state === 'running' || undefined}
                  >
                    <div className="pipeline-step-title">
                      <span className="pipeline-step-num">{index + 1} ·</span> {step.title}
                      {step.model && <span className="pipeline-step-model"> — {step.model}</span>}
                    </div>
                    <p
                      className={`pipeline-step-detail ${
                        loadingModality && !live ? 'pipeline-step-detail--muted' : ''
                      }`}
                    >
                      {step.detail}
                    </p>
                    {step.facts && step.facts.length > 0 && (
                      <ul className="pipeline-step-facts">
                        {step.facts.map((fact, factIndex) => (
                          <li key={`${factIndex}-${fact.slice(0, 24)}`}>{fact}</li>
                        ))}
                      </ul>
                    )}
                    {step.durationLabel && (
                      <div className="pipeline-step-time">
                        {step.state ? 'Идёт' : 'Затрачено'}: {step.durationLabel}
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
          </div>
        </div>
      </aside>
    </>
  );
}
