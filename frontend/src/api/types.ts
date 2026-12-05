export type CatalogTable = 'movie' | 'compilation';
export type Route = 'filters' | 'semantic' | 'hybrid';
export type Modality = 'text' | 'image' | 'audio' | 'video';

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

export interface ClarificationOption {
  id: string;
  label: string;
  refined_query: string | null;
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
  ivi_rating: number | null;
  age_restriction: number | null;
  genres: string[];
  origin_country: string[];
  synopsis: string | null;
  ivi_url: string | null;
}

export interface ResultItem extends CatalogItem {
  rank: number;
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

export interface SearchTrace {
  route: Route;
  route_reason: string;
  filters_applied: TraceFilter[];
  candidates_total: number;
  candidates_after_filter: number;
  semantic_calls: number;
  total_ms: number;
  semantic_ms: number;
  enrichment_used: boolean;
}

export interface PipelineStep {
  kind: 'whisper' | 'vision' | 'llm' | 'json';
  label: string;
  status: 'done' | 'skipped' | 'failed';
  output: string;
  ms: number | null;
}

export interface InputAnalysis {
  modality: Modality;
  steps: PipelineStep[];
  structured_query: Record<string, unknown>;
}

export interface SearchResponse {
  request_id: string;
  query: string;
  enrichment: boolean;
  interpretation: Interpretation;
  clarification: Clarification | null;
  items: ResultItem[];
  unverified_items: UnverifiedItem[];
  empty_reason: string | null;
  trace: SearchTrace;
  input_analysis: InputAnalysis | null;
}

export interface SearchInput {
  modality: Modality;
  query: string;
  file: File | null;
  enrichment: boolean;
}
