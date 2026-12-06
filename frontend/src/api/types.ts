export type CatalogTable = 'movie' | 'compilation';
export type Intent = 'recommend' | 'identify';
export type Route = 'filters' | 'semantic' | 'hybrid';
export type Modality = 'text' | 'image' | 'audio' | 'video' | 'link';
export type WatchHistoryStatus = 'applied' | 'empty' | 'skipped' | 'unavailable';
export type RetrievalMethod = 'rating' | 'bm25' | 'dense' | 'bm25+dense' | 'none';

export interface Condition {
  id: string;
  kind: 'filter' | 'semantic' | 'exclude' | 'preference';
  field: string;
  label: string;
  value: string;
  source_phrase?: string | null;
}

export interface Interpretation {
  hard_filters: Condition[];
  semantic_conditions: Condition[];
  excluded: Condition[];
  preferences: Condition[];
  assumptions: string[];
}

/**
 * Ответ на вопрос сужения при поиске конкретного тайтла (`ml/ivi_ml/narrowing.py`).
 * `value`: type — movie | compilation; era — before:<год> | since:<год>; country — ru | foreign;
 * genre — yes:<жанр> | no:<жанр>; «не помню» — skip (у жанра skip:<жанр>); stop — «хватит».
 * `label` ставит сервер: подпись чипа, у «не помню» и «хватит» её нет.
 */
export interface NarrowingAnswer {
  feature: 'type' | 'era' | 'country' | 'genre' | 'stop';
  value: string;
  label?: string | null;
}

export interface NarrowingState {
  pool: number;
  remaining: number;
  answers: NarrowingAnswer[];
}

export interface ClarificationOption {
  id: string;
  label: string;
  refined_query: string | null;
  /** Вариант вопроса сужения: не новый текст, а ответ, который добавляется к прежним. */
  narrowing?: NarrowingAnswer | null;
}

export interface Clarification {
  question: string;
  options: ClarificationOption[];
  allow_free_text: boolean;
}

export interface Evidence {
  source: 'catalog' | 'enrichment';
  title: string;
  url: string | null;
  quote: string | null;
}

export interface Reason {
  condition_id: string | null;
  condition_label: string;
  text: string;
  status: 'confirmed' | 'interpreted';
  evidence: Evidence[];
}

export interface CatalogItem {
  table: CatalogTable;
  id: number;
  title: string;
  content_type: 'film' | 'series';
  years: number[];
  poster: string | null;
  banner_url?: string | null;
  shots?: string[];
  ivi_rating: number | null;
  age_restriction: number | null;
  genres: string[];
  origin_country: string[];
  synopsis: string | null;
  ivi_url: string | null;
}

export interface CatalogTitleSuggestion {
  key: {
    table: CatalogTable;
    id: number;
  };
  title: string;
  content_type: 'film' | 'series';
  years: number[];
  poster: string | null;
  banner_url?: string | null;
  origin_country?: string[];
  item: CatalogItem;
}

export interface WatchHistoryEntry extends CatalogItem {
  added_at: string;
}

export interface DemoProfile {
  id: string;
  name: string;
  initial: string;
  accent: string;
  handle: string;
}

export interface ResultItem extends CatalogItem {
  rank: number;
  reason: string;
  reasons: Reason[];
}

export interface UnverifiedItem extends CatalogItem {
  reasons: Reason[];
  missing: string[];
}

export interface TraceFilter {
  field: string;
  label: string;
  value: string;
}

export interface SearchTraceTimings {
  parse_ms?: number;
  retrieval_ms?: number;
  filter_ms?: number;
  semantic_ms?: number;
  rank_ms?: number;
  link_ms?: number;
  whisper_ms?: number;
  vision_ms?: number;
  total_ms: number;
}

export interface SearchTraceModels {
  parser?: string;
  embedding?: string;
  checker?: string;
  whisper?: string;
  vision?: string;
}

export interface SearchTrace {
  intent: Intent;
  route: Route;
  route_reason: string;
  filters_applied: TraceFilter[];
  semantic_conditions?: string[];
  candidates_total?: number;
  candidates_after_filter: number;
  semantic_calls: number;
  watch_history_status: WatchHistoryStatus;
  excluded_watched: number;
  timings_ms: SearchTraceTimings;
  models?: SearchTraceModels;
  parser_cached?: boolean;
  retrieval_method?: RetrievalMethod;
}

export interface PipelineStep {
  kind: 'link' | 'whisper' | 'vision' | 'llm';
  label: string;
  status: 'done' | 'skipped' | 'failed';
  output: string;
  ms: number | null;
}

export interface InputAnalysis {
  modality: Modality;
  summary?: string | null;
  extracted_text?: string | null;
  media_context?: string | null;
  timings_ms?: {
    link_ms?: number;
    whisper_ms?: number;
    vision_ms?: number;
  };
  steps?: PipelineStep[];
}

export interface SearchResponse {
  request_id: string;
  query: string;
  interpretation: Interpretation;
  clarification: Clarification | null;
  items: ResultItem[];
  unverified_items: UnverifiedItem[];
  empty_reason: string | null;
  narrowing?: NarrowingState | null;
  trace: SearchTrace;
  input_analysis: InputAnalysis | null;
}

export interface SearchInput {
  modality: Modality;
  query: string;
  file: File | null;
  linkUrl?: string | null;
  watchedKeys?: string[];
  hasProfile?: boolean;
  profileId?: string | null;
  dialogContext?: string | null;
  /** Ответы на вопросы сужения; только текстовый поиск. */
  narrowing?: NarrowingAnswer[];
}

/**
 * Этапы потокового поиска (`POST /api/v1/search/text/stream`, SSE): приходят по мере работы,
 * до итогового SearchResponse. `at_ms` — от начала запроса на бэкенде.
 */
export interface ParseStage {
  stage: 'parse';
  at_ms: number;
  parse_ms: number;
  parser: string;
  parser_cached: boolean;
  intent: Intent;
  route: Route;
  route_reason: string;
  search_mode: 'identify' | 'title' | 'recommend';
  interpretation: Interpretation;
}

/**
 * Кандидат отбора — карточка для живой ленты на экране ожидания. Описание, страна и жанры —
 * для плашки тайтла: его можно выбрать, не дожидаясь конца поиска.
 */
export type CandidateCard = Pick<
  CatalogItem,
  'table' | 'id' | 'title' | 'years' | 'poster'
> &
  Partial<
    Pick<
      CatalogItem,
      'content_type' | 'ivi_rating' | 'age_restriction' | 'genres' | 'origin_country' | 'synopsis' | 'ivi_url'
    >
  > & {
    /** id жёстких условий (`Interpretation.hard_filters`), которые карточка уже выполняет.
     *  Есть только у кандидатов основного отбора: черновой не знает разбора. */
    matched?: string[];
  };

/** Черновой отбор быстрой моделью (gpt-oss, ~1 с), пока основной разбор ещё думает. В выдачу не идёт. */
export interface PreviewStage {
  stage: 'preview';
  at_ms: number;
  parser: string;
  parse_ms: number;
  candidates: CandidateCard[];
}

export interface RetrievalStage {
  stage: 'retrieval';
  at_ms: number;
  retrieval_ms?: number | null;
  retrieval_method: RetrievalMethod;
  embedding?: string | null;
  candidates_total: number;
  candidates_after_filter: number;
  watch_history_status: WatchHistoryStatus;
  excluded_watched: number;
  /** Названия ближайших кандидатов — до проверки условий. */
  top: string[];
  /** Те же кандидаты карточками (сколько уйдёт на проверку условий). */
  candidates?: CandidateCard[];
}

export interface CheckStage {
  stage: 'check';
  at_ms: number;
  candidates: number;
  conditions: number;
}

/** Этапы разбора медиа: ролик скачан, кадры отобраны, речь и сцена разобраны. */
export interface LinkStage {
  stage: 'link';
  at_ms: number;
  steps: PipelineStep[];
}

export interface FramesStage {
  stage: 'frames';
  at_ms: number;
  frames: string;
}

export interface MediaStage {
  stage: 'media';
  at_ms: number;
  steps: PipelineStep[];
}

export type SearchStage =
  | PreviewStage
  | ParseStage
  | RetrievalStage
  | CheckStage
  | LinkStage
  | FramesStage
  | MediaStage;

export interface SearchProgress {
  link?: LinkStage;
  frames?: FramesStage;
  media?: MediaStage;
  preview?: PreviewStage;
  parse?: ParseStage;
  retrieval?: RetrievalStage;
  check?: CheckStage;
}
