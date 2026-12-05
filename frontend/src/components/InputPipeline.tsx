import type { Condition, Modality, PipelineStep, RetrievalMethod, SearchResponse } from '../api/types';
import { INTENT_LABELS, ROUTE_LABELS } from '../config/labels';
import { formatCount, formatMs, getMediaSummary } from '../utils/format';
import { CloseIcon } from './Icons';
import './InputPipeline.css';

interface InputPipelineProps {
  isOpen: boolean;
  response: SearchResponse | null;
  loadingModality: Modality | null;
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
}

const DEFAULT_PARSER_MODEL = 'deepseek-v4.1-flash';
const DEFAULT_EMBEDDING_MODEL = 'BAAI/bge-m3';
const DEFAULT_WHISPER_MODEL = 'Whisper large-v3-turbo';
const DEFAULT_VISION_MODEL = 'Qwen-VL';

const LOADING_STEPS_BY_MODALITY: Record<Modality, PipelineDisplayStep[]> = {
  link: [
    { title: 'Загрузка ролика', model: 'yt-dlp', detail: 'Скачиваем ролик и делим на кадры и звук…' },
    { title: 'Разбор транскрибации', model: DEFAULT_WHISPER_MODEL, detail: 'Распознаём речь из звуковой дорожки…' },
    { title: 'Разбор вижн-модели', model: `SigLIP + ${DEFAULT_VISION_MODEL}`, detail: 'Описываем самые разные кадры…' },
    { title: 'Разбор запроса', model: DEFAULT_PARSER_MODEL, detail: 'Переводим контекст в условия поиска…' },
    { title: 'Отбор и смысловой поиск', model: `BM25 + ${DEFAULT_EMBEDDING_MODEL}`, detail: 'Ищем совпадения в каталоге…' },
  ],
  video: [
    { title: 'Разбор транскрибации', model: DEFAULT_WHISPER_MODEL, detail: 'Распознаём речь из аудиодорожки…' },
    { title: 'Разбор вижн-модели', model: `SigLIP + ${DEFAULT_VISION_MODEL}`, detail: 'Описываем ключевые кадры…' },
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

  if (mediaContext) {
    const resolvedVisionModel = visionModel
      ? modality === 'image'
        ? visionModel
        : `SigLIP + ${visionModel}`
      : undefined;
    steps.push({
      title: 'Разбор вижн-модели',
      model: resolvedVisionModel,
      detail:
        modality === 'image'
          ? 'Вижн-модель описывает кадр: место, эпоха, кто в кадре, действия и предметы — без распознавания лиц.'
          : 'Из ролика берутся 1–2 кадра в секунду, похожие и смазанные отсекаются, 3–4 самых разных кадра описывает вижн-модель.',
      facts: [mediaContext],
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
  const conditionFacts: string[] = [
    ...interpretation.hard_filters.map((c) => conditionFact(c, ' (поле каталога)')),
    ...interpretation.semantic_conditions.map((c) => conditionFact(c, ' (смысловое условие)')),
    ...interpretation.excluded.map((c) => {
      const phrase = c.source_phrase?.trim();
      const body = `исключить: ${c.value}`;
      return phrase ? `«${phrase}» → ${body}` : body;
    }),
    ...interpretation.preferences.map((c) => conditionFact(c, ' (мягкое пожелание)')),
  ];
  steps.push({
    title: 'Разбор запроса',
    model: trace.parser_cached ? `${parserModel} · из кэша` : parserModel,
    detail: parseDetail,
    facts: conditionFacts.length > 0 ? conditionFacts : ['Условий в запросе нет.'],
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
  const after = formatCount(trace.candidates_after_filter);
  const hasTotal = trace.candidates_total !== undefined && trace.candidates_total > 0;
  const hasFilters =
    (trace.filters_applied?.length ?? 0) > 0 || interpretation.hard_filters.length > 0;

  const poolSummary = hasFilters
    ? hasTotal
      ? `Фильтры каталога оставили ${after} из ${formatCount(trace.candidates_total)} позиций.`
      : `Фильтры каталога оставили ${after} позиций.`
    : `Фильтров нет — поиск идёт по всему каталогу (${after} позиций).`;

  const methodSummary = `Способ отбора: ${describeRetrievalMethod(retrievalMethod, embeddingModel)}.`;

  const poolFacts: string[] = [];
  let poolTone: PipelineDisplayStep['tone'] = 'default';
  if (trace.watch_history_status === 'applied' && trace.excluded_watched > 0) {
    poolFacts.push(
      `Скрыто ${formatCount(trace.excluded_watched)} просмотренных — до сортировки, чтобы не занимали места в выдаче.`,
    );
  } else if (trace.watch_history_status === 'skipped') {
    poolFacts.push('История просмотров не применяется: ищем конкретный тайтл.');
  } else if (trace.watch_history_status === 'unavailable') {
    poolFacts.push('Историю просмотров учесть не удалось — выдача базовая.');
    poolTone = 'warn';
  }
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
    detail: `${poolSummary} ${methodSummary}`,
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
  onClose,
}: InputPipelineProps) {
  if (!loadingModality && !response) {
    return null;
  }

  const steps = loadingModality
    ? LOADING_STEPS_BY_MODALITY[loadingModality]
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

      <aside inert={!isOpen}
        className={`pipeline-sidebar ${isOpen ? 'pipeline-sidebar--open' : 'pipeline-sidebar--collapsed'}`}
        aria-label="Ход поиска"
      >
        <div className="pipeline-sidebar-inner">
          <div className="pipeline-sidebar-header">
            <div className="pipeline-sidebar-head-text">
              <div className="pipeline-sidebar-title-row">
                <span className="pipeline-sidebar-title">Ход поиска</span>
                {loadingModality && (
                  <span className="pipeline-sidebar-status">выполняется…</span>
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

                return (
                  <li key={`${index}-${step.title}`} className={`pipeline-step ${toneClass}`}>
                    <div className="pipeline-step-title">
                      <span className="pipeline-step-num">{index + 1} ·</span> {step.title}
                      {step.model && <span className="pipeline-step-model"> — {step.model}</span>}
                    </div>
                    <p
                      className={`pipeline-step-detail ${
                        loadingModality ? 'pipeline-step-detail--muted' : ''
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
                      <div className="pipeline-step-time">Затрачено: {step.durationLabel}</div>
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
