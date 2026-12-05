import { useState } from 'react';
import type { Condition, Modality, SearchResponse } from '../api/types';
import { INTENT_LABELS, ROUTE_LABELS } from '../config/labels';
import { formatCount, formatMs, getMediaSummary } from '../utils/format';
import { ChevronDownIcon } from './Icons';
import './InputPipeline.css';

interface InputPipelineProps {
  response: SearchResponse | null;
  loadingModality: Modality | null;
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
    { title: 'Отбор по каталогу', model: 'PostgreSQL', detail: 'Ищем подходящие фильмы и сериалы…' },
  ],
};

const MODALITY_INPUT_LABELS: Record<Modality, string> = {
  text: 'Текстовый запрос.',
  audio: 'Голосовая запись или аудиофайл.',
  video: 'Видеофайл.',
  image: 'Кадр или скриншот.',
  link: 'Ссылка на ролик.',
};

function cleanModelName(raw?: string): string {
  if (!raw) return '';
  return raw.trim().replace(/^(itmai:|openai\/)/i, '');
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
  const parserModel = cleanModelName(trace.models?.parser) || DEFAULT_PARSER_MODEL;
  const embeddingModel = cleanModelName(trace.models?.embedding) || DEFAULT_EMBEDDING_MODEL;
  const whisperModel = cleanModelName(trace.models?.whisper) || DEFAULT_WHISPER_MODEL;
  const visionModel = cleanModelName(trace.models?.vision) || DEFAULT_VISION_MODEL;

  const chain: string[] = [];
  if (analysis && analysis.modality !== 'text') {
    const mediaModels: string[] = [];
    if (analysis.extracted_text?.trim()) mediaModels.push(whisperModel);
    if (analysis.media_context?.trim()) mediaModels.push(visionModel);
    if (mediaModels.length > 0) {
      chain.push(mediaModels.join(' + '));
    }
  }

  chain.push(parserModel);

  if (trace.route === 'filters') {
    chain.push('PostgreSQL');
  } else if (trace.semantic_calls > 0) {
    chain.push(`BM25 + ${embeddingModel}`);
  } else {
    chain.push('BM25');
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
  const extracted = isMedia ? analysis?.extracted_text?.trim() || '' : '';
  const mediaContext = isMedia ? analysis?.media_context?.trim() || '' : '';

  const parserModel = cleanModelName(trace.models?.parser) || DEFAULT_PARSER_MODEL;
  const embeddingModel = cleanModelName(trace.models?.embedding) || DEFAULT_EMBEDDING_MODEL;
  const whisperModel = cleanModelName(trace.models?.whisper) || DEFAULT_WHISPER_MODEL;
  const visionModel = cleanModelName(trace.models?.vision) || DEFAULT_VISION_MODEL;

  const linkMs = analysis?.timings_ms?.link_ms ?? trace.timings_ms.link_ms;
  const whisperMs = analysis?.timings_ms?.whisper_ms ?? trace.timings_ms.whisper_ms;
  const visionMs = analysis?.timings_ms?.vision_ms ?? trace.timings_ms.vision_ms;

  // 1. Вход
  steps.push({
    title: 'Вход',
    detail: MODALITY_INPUT_LABELS[modality],
    facts: userQuery ? [`Запрос: ${quote(userQuery)}`] : undefined,
    durationLabel: '< 1 мс',
  });

  // 2–4. Обработка медиа
  if (modality === 'link') {
    steps.push({
      title: 'Загрузка ролика',
      model: 'yt-dlp',
      detail:
        'Бэкенд скачивает ролик (до 3 минут): видеоряд уходит на кадры, звуковая дорожка — на распознавание речи.',
      durationLabel: linkMs != null ? formatMs(linkMs) : 'нет замера',
    });
  }

  if (extracted) {
    steps.push({
      title: 'Разбор транскрибации',
      model: whisperModel,
      detail:
        'Whisper распознаёт речь, тишина и музыка отсекаются (VAD). Распознанная реплика — кандидат, а не факт.',
      facts: [quote(extracted)],
      durationLabel: whisperMs != null ? formatMs(whisperMs) : 'нет замера',
    });
  }

  if (mediaContext) {
    steps.push({
      title: 'Разбор вижн-модели',
      model: modality === 'image' ? visionModel : `SigLIP + ${visionModel}`,
      detail:
        modality === 'image'
          ? 'Вижн-модель описывает кадр: место, эпоха, кто в кадре, действия и предметы — без распознавания лиц.'
          : 'Из ролика берутся 1–2 кадра в секунду, похожие и смазанные отсеиваются, 3–4 самых разных кадра описывает вижн-модель.',
      facts: [mediaContext],
      durationLabel: visionMs != null ? formatMs(visionMs) : 'нет замера',
    });
  }

  if (isMedia && !extracted && !mediaContext && analysis) {
    const fallback = getMediaSummary(analysis);
    if (fallback) {
      steps.push({
        title: 'Разбор фрагмента',
        detail: 'Из фрагмента извлечено описание для поиска.',
        facts: [fallback],
        durationLabel: 'нет замера',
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
      durationLabel: '< 1 мс',
    });
  } else {
    steps.push({
      title: 'Контекст для парсера',
      detail: 'В LLM-парсер уходит текст запроса как есть.',
      durationLabel: '< 1 мс',
    });
  }

  // 6. Разбор запроса
  const parseMs = trace.timings_ms.parse_ms;
  const parseDetail = `Парсер переводит фразу в структурированные условия и сверяет значения фильтров со словарём каталога. Задача: ${INTENT_LABELS[trace.intent].title.toLowerCase()}.`;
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
    model: parserModel,
    detail: parseDetail,
    facts: conditionFacts.length > 0 ? conditionFacts : ['Условий в запросе нет.'],
    durationLabel: parseMs != null ? formatMs(parseMs) : 'нет замера',
  });

  // 7. Выбор маршрута
  steps.push({
    title: 'Выбор маршрута',
    model: 'правила в коде (без LLM)',
    detail: `${ROUTE_LABELS[trace.route].title}. Маршрут выбирает код по заполненным полям, а не модель.`,
    facts: trace.route_reason?.trim() ? [trace.route_reason.trim()] : undefined,
    durationLabel: '< 1 мс',
  });

  // 8. Отбор по каталогу
  const after = formatCount(trace.candidates_after_filter);
  const hasTotal = trace.candidates_total !== undefined && trace.candidates_total > 0;
  const hasFilters =
    (trace.filters_applied?.length ?? 0) > 0 || interpretation.hard_filters.length > 0;

  const poolDetail = hasFilters
    ? hasTotal
      ? `Фильтры каталога оставили ${after} из ${formatCount(trace.candidates_total)} позиций.`
      : `Фильтры каталога оставили ${after} позиций.`
    : `Фильтров нет — поиск идёт по всему каталогу (${after} позиций).`;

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

  const filterOrRetrievalMs = trace.timings_ms.filter_ms ?? trace.timings_ms.retrieval_ms;
  steps.push({
    title: 'Отбор по каталогу',
    model: 'PostgreSQL',
    detail: poolDetail,
    facts: poolFacts.length > 0 ? poolFacts : undefined,
    durationLabel: filterOrRetrievalMs != null ? formatMs(filterOrRetrievalMs) : 'нет замера',
    tone: poolTone,
  });

  // 9. Смысловой поиск
  const semanticMs = trace.timings_ms.semantic_ms;
  if (trace.route === 'filters') {
    steps.push({
      title: 'Смысловой поиск не запускался',
      model: 'без нейросетей',
      detail: 'Все условия — поля каталога: выдача отсортирована по рейтингу Иви. 0 вызовов, 0 мс.',
      durationLabel: '0 мс',
      tone: 'green',
    });
  } else {
    let semanticDetail = 'BM25 ищет совпадения по названию, жанрам и синопсису внутри пула.';
    if (trace.semantic_calls > 0) {
      semanticDetail += ` Плюс векторы ${embeddingModel} по смыслу описания, списки слиты через RRF (${trace.semantic_calls} ${pluralCalls(trace.semantic_calls)}, ${formatMs(semanticMs ?? null)}).`;
    } else {
      semanticDetail += ' Векторная модель не вызывалась — только совпадение слов.';
    }
    const searchText = [
      ...interpretation.semantic_conditions.map((c) => c.value),
      ...interpretation.preferences.map((c) => c.value),
    ]
      .map((v) => v.trim())
      .filter(Boolean)
      .join('; ');
    steps.push({
      title: 'Смысловой поиск',
      model: trace.semantic_calls > 0 ? `BM25 + ${embeddingModel} (RRF)` : 'BM25',
      detail: semanticDetail,
      facts: searchText ? [`Текст поиска: ${searchText}`] : undefined,
      durationLabel:
        semanticMs != null
          ? formatMs(semanticMs)
          : trace.semantic_calls === 0
            ? '0 мс'
            : 'нет замера',
    });
  }

  // 10. Ранжирование и проверка
  let confirmed = 0;
  let interpreted = 0;
  for (const item of response.items) {
    for (const reason of item.reasons) {
      if (reason.status === 'confirmed') confirmed += 1;
      else if (reason.status === 'interpreted') interpreted += 1;
    }
  }
  const rankFacts: string[] = [];
  if (confirmed > 0) rankFacts.push(`Подтверждено полями каталога: ${confirmed} условий`);
  if (interpreted > 0) {
    rankFacts.push(`Совпадение по смыслу описания, фактом не проверено: ${interpreted}`);
  }
  if (response.unverified_items.length > 0) {
    rankFacts.push(`Требуют проверки: ${response.unverified_items.length}`);
  }
  if (response.clarification) {
    rankFacts.push(`Уточняющий вопрос: ${response.clarification.question}`);
  }
  if (response.empty_reason) {
    rankFacts.push(`Причина пустой выдачи: ${response.empty_reason}`);
  }

  const rankMs = trace.timings_ms.rank_ms;
  const residualRankMs = Math.max(
    0,
    trace.timings_ms.total_ms -
      (parseMs ?? 0) -
      (trace.timings_ms.retrieval_ms ?? 0) -
      (semanticMs ?? 0),
  );
  const rankDuration =
    rankMs != null
      ? formatMs(rankMs)
      : residualRankMs === 0
        ? '< 1 мс'
        : formatMs(residualRankMs);

  steps.push({
    title: 'Ранжирование и проверка',
    model: trace.route === 'filters' ? 'рейтинг Иви' : 'RRF + проверка условий',
    detail:
      response.items.length > 0
        ? `В выдаче ${response.items.length} из топ-5.`
        : 'Выдача пуста.',
    facts: rankFacts.length > 0 ? rankFacts : undefined,
    durationLabel: rankDuration,
  });

  // 11. Итоговое время
  steps.push({
    title: 'Итоговое время',
    detail: 'Суммарное время выполнения поискового конвейера.',
    durationLabel: formatMs(trace.timings_ms.total_ms),
  });

  return steps;
}

export function InputPipeline({ response, loadingModality }: InputPipelineProps) {
  const [isOpen, setIsOpen] = useState(false);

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
    <section className="ivi-container pipeline-section" aria-label="Ход поиска">
      <button
        type="button"
        className="pipeline-toggle"
        aria-expanded={isOpen}
        onClick={() => setIsOpen((prev) => !prev)}
      >
        <span>Ход поиска</span>
        {headerModels && <span className="pipeline-toggle-models">· {headerModels}</span>}
        {loadingModality && <span className="pipeline-toggle-status">· выполняется…</span>}
        <ChevronDownIcon
          className={`pipeline-toggle-chevron ${isOpen ? 'pipeline-toggle-chevron--open' : ''}`}
        />
      </button>

      {isOpen && (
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
      )}
    </section>
  );
}
