import type { SearchResponse } from '../api/types';

/** Ответ — вопрос сужения: выдачи ещё нет, пул кандидатов ждёт ответа. */
export function asksNarrowing(data: SearchResponse | null | undefined): boolean {
  return Boolean(data?.clarification?.options.some((option) => option.narrowing));
}
