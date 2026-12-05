import { useCallback, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { searchCatalog } from '../api/search';
import type { SearchInput, SearchResponse } from '../api/types';

export type SearchStatus = 'idle' | 'loading' | 'success' | 'error';

export interface UseSearchState {
  status: SearchStatus;
  input: SearchInput | null;
  data: SearchResponse | null;
  error: ApiError | null;
}

export function useSearch() {
  const [state, setState] = useState<UseSearchState>({
    status: 'idle',
    input: null,
    data: null,
    error: null,
  });

  const controllerRef = useRef<AbortController | null>(null);

  const run = useCallback(async (input: SearchInput): Promise<SearchResponse | null> => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;

    setState((prev) => ({
      status: 'loading',
      input,
      data: prev.data,
      error: null,
    }));

    try {
      const data = await searchCatalog(input, controller.signal);
      if (controller.signal.aborted) return null;
      setState({
        status: 'success',
        input,
        data,
        error: null,
      });
      return data;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return null;
      }
      if (controller.signal.aborted) return null;

      const apiError =
        err instanceof ApiError
          ? err
          : new ApiError(
              'server',
              err instanceof Error ? err.message : 'Неизвестная ошибка поиска',
            );

      setState({
        status: 'error',
        input,
        data: null,
        error: apiError,
      });
      return null;
    }
  }, []);

  const restore = useCallback((input: SearchInput, data: SearchResponse) => {
    controllerRef.current?.abort();
    setState({
      status: 'success',
      input,
      data,
      error: null,
    });
  }, []);

  const retry = useCallback(() => {
    if (state.input) {
      void run(state.input);
    }
  }, [run, state.input]);

  const reset = useCallback(() => {
    controllerRef.current?.abort();
    setState({
      status: 'idle',
      input: null,
      data: null,
      error: null,
    });
  }, []);

  return {
    ...state,
    run,
    restore,
    retry,
    reset,
  };
}
