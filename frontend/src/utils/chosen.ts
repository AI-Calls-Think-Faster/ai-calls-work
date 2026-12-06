import type {
  CandidateCard,
  CatalogItem,
  Condition,
  Interpretation,
  Modality,
  Reason,
  ResultItem,
  SearchProgress,
  SearchResponse,
} from '../api/types';
import { itemKey } from './keys';

/**
 * Тайтл, выбранный из ленты во время поиска. Факты — только то, что уже известно:
 * условия каталога, которые карточка выполняет (`matched` от отбора). Смысловые условия
 * ещё проверяются — их не выдаём за совпавшие.
 */

/** draft — только в черновом отборе; checking — в основном, идёт проверка описаний;
 *  dropped — основной отбор его не оставил (выбрать всё равно можно: пользователь узнал своё). */
export type LiveStage = 'draft' | 'checking' | 'dropped';

export interface LiveFacts {
  stage: LiveStage;
  /** Условия каталога, которые тайтл выполняет. */
  matched: Condition[];
  /** Условия каталога, которые у него не сошлись. */
  missed: Condition[];
  /** Смысловые условия — их ещё сверяют с описанием. */
  pending: Condition[];
}

const EMPTY_INTERPRETATION: Interpretation = {
  hard_filters: [],
  semantic_conditions: [],
  excluded: [],
  preferences: [],
  assumptions: [],
};

/** Карточка кандидата как тайтл каталога: недостающее — пустым, а не выдуманным. */
export function cardItem(card: CandidateCard): CatalogItem {
  return {
    table: card.table,
    id: card.id,
    title: card.title,
    years: card.years,
    poster: card.poster,
    content_type: card.content_type ?? (card.table === 'compilation' ? 'series' : 'film'),
    ivi_rating: card.ivi_rating ?? null,
    age_restriction: card.age_restriction ?? null,
    genres: card.genres ?? [],
    origin_country: card.origin_country ?? [],
    synopsis: card.synopsis ?? null,
    ivi_url: card.ivi_url ?? null,
  };
}

/** Свежая версия кадра: у основного отбора есть `matched`, у чернового — нет. */
export function liveCard(card: CandidateCard, progress: SearchProgress): CandidateCard {
  const key = itemKey(card);
  return progress.retrieval?.candidates?.find((c) => itemKey(c) === key) ?? card;
}

export function liveFacts(card: CandidateCard, progress: SearchProgress): LiveFacts {
  const interpretation = progress.parse?.interpretation ?? EMPTY_INTERPRETATION;
  const retrieval = progress.retrieval?.candidates;
  const key = itemKey(card);
  const fresh = retrieval?.find((c) => itemKey(c) === key);
  const stage: LiveStage = !retrieval ? 'draft' : fresh ? 'checking' : 'dropped';
  const ids = new Set(fresh?.matched ?? []);
  const known = stage === 'checking' && fresh?.matched !== undefined;
  return {
    stage,
    matched: known ? interpretation.hard_filters.filter((c) => ids.has(c.id)) : [],
    missed: known ? interpretation.hard_filters.filter((c) => !ids.has(c.id)) : [],
    pending: progress.parse ? interpretation.semantic_conditions : [],
  };
}

/** Ответ из выбранного тайтла: в выдаче он один, причины — сошедшиеся условия каталога. */
export function chosenResponse(
  card: CandidateCard,
  progress: SearchProgress,
  input: { query: string; modality: Modality },
  totalMs: number,
): SearchResponse {
  const parse = progress.parse;
  const retrieval = progress.retrieval;
  const interpretation = parse?.interpretation ?? EMPTY_INTERPRETATION;
  const facts = liveFacts(card, progress);
  const reasons: Reason[] = [
    ...facts.matched.map(
      (c): Reason => ({
        condition_id: c.id,
        condition_label: c.label,
        text: `${c.label}: ${c.value} — по карточке каталога.`,
        status: 'confirmed',
        evidence: [],
      }),
    ),
    ...facts.missed.map(
      (c): Reason => ({
        condition_id: c.id,
        condition_label: c.label,
        text: `В запросе: ${c.value.toLowerCase()}, по карточке каталога не сходится.`,
        status: 'interpreted',
        evidence: [],
      }),
    ),
  ];
  const item: ResultItem = {
    ...cardItem(liveCard(card, progress)),
    rank: 1,
    reason: 'Вы узнали его в ленте — поиск остановлен до конца проверки описаний.',
    reasons,
  };
  const steps = [...(progress.link?.steps ?? []), ...(progress.media?.steps ?? [])];
  return {
    request_id: `chosen-${itemKey(card)}-${Math.round(totalMs)}`,
    query: input.query,
    interpretation,
    clarification: null,
    items: [item],
    unverified_items: [],
    empty_reason: null,
    narrowing: null,
    trace: {
      intent: parse?.intent ?? 'identify',
      route: parse?.route ?? 'semantic',
      route_reason: parse?.route_reason ?? 'Тайтл выбран из ленты до конца разбора запроса.',
      filters_applied: interpretation.hard_filters.map((c) => ({
        field: c.field,
        label: c.label,
        value: c.value,
      })),
      semantic_conditions: interpretation.semantic_conditions.map((c) => c.label),
      candidates_total: retrieval?.candidates_total,
      candidates_after_filter: retrieval?.candidates_after_filter ?? 0,
      semantic_calls: 0,
      watch_history_status: retrieval?.watch_history_status ?? 'empty',
      excluded_watched: retrieval?.excluded_watched ?? 0,
      timings_ms: {
        parse_ms: parse?.parse_ms,
        retrieval_ms: retrieval?.retrieval_ms ?? undefined,
        total_ms: Math.round(totalMs),
      },
      models: parse ? { parser: parse.parser } : undefined,
      parser_cached: parse?.parser_cached,
      retrieval_method: retrieval?.retrieval_method,
    },
    input_analysis:
      input.modality === 'text' ? null : { modality: input.modality, steps: steps.length ? steps : undefined },
  };
}
