import { useCallback, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { searchCatalog } from '../api/search';
import type { SearchInput, SearchProgress, SearchResponse } from '../api/types';

export type SearchStatus = 'idle' | 'loading' | 'success' | 'error';

export interface UseSearchState {
  status: SearchStatus;
  input: SearchInput | null;
  data: SearchResponse | null;
  error: ApiError | null;
  /** Этапы, уже пришедшие по текущему запросу (потоковый поиск). */
  progress: SearchProgress;
  /** Момент отправки запроса (performance.now) — для живого таймера этапов. */
  startedAt: number | null;
}

export function useSearch() {
  const [state, setState] = useState<UseSearchState>({
    status: 'idle',
    input: null,
    data: null,
    error: null,
    progress: {},
    startedAt: null,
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
      progress: {},
      startedAt: performance.now(),
    }));

    try {
      const data = await searchCatalog(input, controller.signal, (stage) => {
        if (controller.signal.aborted) return;
        setState((prev) => ({ ...prev, progress: { ...prev.progress, [stage.stage]: stage } }));
      });
      if (controller.signal.aborted) return null;
      setState((prev) => ({
        status: 'success',
        input,
        data,
        error: null,
        progress: prev.progress,
        startedAt: prev.startedAt,
      }));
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

      setState((prev) => ({
        status: 'error',
        input,
        data: null,
        error: apiError,
        progress: prev.progress,
        startedAt: prev.startedAt,
      }));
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
      progress: {},
      startedAt: null,
    });
  }, []);

  /**
   * Остановить поиск на выбранном ответе: пользователь узнал тайтл в ленте раньше, чем
   * закончилась проверка. Этапы и время старта остаются — лента отыграет финал, а не начнётся заново.
   */
  const stopWith = useCallback((data: SearchResponse) => {
    controllerRef.current?.abort();
    setState((prev) => (prev.status === 'loading' ? { ...prev, status: 'success', data, error: null } : prev));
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
      progress: {},
      startedAt: null,
    });
  }, []);

  return {
    ...state,
    run,
    restore,
    stopWith,
    retry,
    reset,
  };
}
