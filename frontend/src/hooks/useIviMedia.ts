import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  fetchIviMedia,
  getCachedIviMedia,
  mergeIviMedia,
  needsIviEnrichment,
  type IviEnrichmentMode,
  type IviMediaEnrichment,
  type IviMediaTarget,
} from '../api/iviMedia';

interface MediaState {
  key: string;
  data: IviMediaEnrichment | null | undefined;
}

export function useIviMedia<T extends IviMediaTarget>(
  item: T,
  mode: IviEnrichmentMode,
): { item: T; requestPosterFallback: () => void } {
  const key = `${item.table}-${item.id}`;
  const [posterBroken, setPosterBroken] = useState(false);
  const [state, setState] = useState<MediaState>(() => ({
    key,
    data: getCachedIviMedia(item.table, item.id),
  }));

  useEffect(() => {
    setPosterBroken(false);
  }, [item.table, item.id, item.poster]);

  const cachedMedia = getCachedIviMedia(item.table, item.id);
  const effectiveMedia =
    cachedMedia !== undefined
      ? cachedMedia
      : state.key === key
        ? state.data
        : undefined;

  const shouldFetch =
    effectiveMedia === undefined && needsIviEnrichment(item, mode, posterBroken);

  useEffect(() => {
    if (!shouldFetch) return;

    let cancelled = false;
    void fetchIviMedia(item.table, item.id).then((result) => {
      if (cancelled) return;
      setState({ key, data: result });
    });

    return () => {
      cancelled = true;
    };
  }, [item.table, item.id, key, shouldFetch]);

  const requestPosterFallback = useCallback(() => {
    setPosterBroken(true);
  }, []);

  const enrichedItem = useMemo(
    () =>
      mergeIviMedia(item, effectiveMedia, {
        replaceBrokenPoster: posterBroken,
      }),
    [item, effectiveMedia, posterBroken],
  );

  return {
    item: enrichedItem,
    requestPosterFallback,
  };
}
