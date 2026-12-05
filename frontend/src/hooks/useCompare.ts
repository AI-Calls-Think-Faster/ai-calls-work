import { useCallback, useMemo, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { searchCatalog } from '../api/search';
import type { SearchInput, SearchResponse } from '../api/types';
import { diffResults, type ItemDiff } from '../utils/diff';

export type CompareStatus = 'idle' | 'loading' | 'success' | 'error';

export interface CompareState {
  isOpen: boolean;
  status: CompareStatus;
  queryKey: string | null;
  before: SearchResponse | null;
  after: SearchResponse | null;
  error: ApiError | null;
}

export function buildCompareKey(input: SearchInput): string {
  const filePart = input.file ? `${input.file.name}:${input.file.size}` : 'nofile';
  return `${input.modality}|${input.query.trim()}|${filePart}`;
}

export function useCompare() {
  const [state, setState] = useState<CompareState>({
    isOpen: false,
    status: 'idle',
    queryKey: null,
    before: null,
    after: null,
    error: null,
  });

  const controllerRef = useRef<AbortController | null>(null);

  const runCompare = useCallback(async (input: SearchInput) => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const key = buildCompareKey(input);

    setState({
      isOpen: true,
      status: 'loading',
      queryKey: key,
      before: null,
      after: null,
      error: null,
    });

    try {
      const [before, after] = await Promise.all([
        searchCatalog({ ...input, enrichment: false }, controller.signal),
        searchCatalog({ ...input, enrichment: true }, controller.signal),
      ]);

      if (controller.signal.aborted) return;

      setState({
        isOpen: true,
        status: 'success',
        queryKey: key,
        before,
        after,
        error: null,
      });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (controller.signal.aborted) return;

      const apiError =
        err instanceof ApiError
          ? err
          : new ApiError(
              'server',
              err instanceof Error ? err.message : 'Ошибка сравнения режимов',
            );

      setState({
        isOpen: true,
        status: 'error',
        queryKey: key,
        before: null,
        after: null,
        error: apiError,
      });
    }
  }, []);

  const closeCompare = useCallback(() => {
    setState((prev) => ({ ...prev, isOpen: false }));
  }, []);

  const openExisting = useCallback(() => {
    setState((prev) => ({ ...prev, isOpen: true }));
  }, []);

  const diffMap = useMemo<Map<string, ItemDiff>>(() => {
    if (!state.before || !state.after) {
      return new Map();
    }
    return diffResults(state.before.items, state.after.items);
  }, [state.before, state.after]);

  return {
    ...state,
    diffMap,
    runCompare,
    closeCompare,
    openExisting,
  };
}
