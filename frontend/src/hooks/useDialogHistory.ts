import { useCallback, useEffect, useState } from 'react';
import type { Modality, SearchResponse } from '../api/types';
import { env } from '../config/env';

export interface SearchDialogTurn {
  query: string;
  modality: Modality;
  linkUrl?: string | null;
  response: SearchResponse;
  createdAt: string;
}

export interface SearchDialog {
  id: string;
  title: string;
  updatedAt: string;
  turns: SearchDialogTurn[];
}

const LEGACY_DIALOGS_KEY = 'ivi-ai-dialogs-v1';
// Диалоги API и моков хранятся раздельно: ответ мока не должен всплыть в истории стенда.
const DIALOGS_STORAGE_KEY = env.useMocks ? LEGACY_DIALOGS_KEY : 'ivi-ai-dialogs-api-v1';
const API_REQUEST_ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const MAX_DIALOGS = 30;

function readInitialDialogs(): SearchDialog[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(DIALOGS_STORAGE_KEY);
    if (raw !== null) {
      const parsed = JSON.parse(raw) as SearchDialog[];
      return Array.isArray(parsed) ? parsed : [];
    }
    if (env.useMocks) return [];
    // Прежние версии писали ответы API и моков под один ключ; у ответов API request_id — UUID.
    const legacy = JSON.parse(window.localStorage.getItem(LEGACY_DIALOGS_KEY) ?? '[]') as SearchDialog[];
    if (!Array.isArray(legacy)) return [];
    return legacy.flatMap((dialog) => {
      const turns = dialog.turns.filter((turn) => API_REQUEST_ID.test(turn.response?.request_id ?? ''));
      if (turns.length === 0) return [];
      const title = turns[0] === dialog.turns[0] ? dialog.title : turns[0].query || 'Поиск по фрагменту';
      return [{ ...dialog, title, turns }];
    });
  } catch {
    return [];
  }
}

export function useDialogHistory() {
  const [dialogs, setDialogs] = useState<SearchDialog[]>(readInitialDialogs);
  const [activeDialogId, setActiveDialogId] = useState<string | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(DIALOGS_STORAGE_KEY, JSON.stringify(dialogs));
    } catch {
      // Ignore storage quota errors
    }
  }, [dialogs]);

  const recordSearchTurn = useCallback(
    (
      turn: Omit<SearchDialogTurn, 'createdAt'>,
      options?: { appendToActive?: boolean },
    ): string => {
      const now = new Date().toISOString();
      const fullTurn: SearchDialogTurn = { ...turn, createdAt: now };
      const titleSource =
        turn.query.trim() ||
        (turn.modality === 'link'
          ? 'Поиск по видеоссылке'
          : turn.modality === 'image'
            ? 'Поиск по кадру'
            : turn.modality === 'audio'
              ? 'Голосовой запрос'
              : 'Поиск по видео');
      const shortTitle =
        titleSource.length > 56 ? `${titleSource.slice(0, 56)}…` : titleSource;

      if (options?.appendToActive && activeDialogId) {
        let updatedId = activeDialogId;
        setDialogs((prev) => {
          const exists = prev.some((d) => d.id === activeDialogId);
          if (!exists) {
            const created: SearchDialog = {
              id: `dlg-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
              title: shortTitle,
              updatedAt: now,
              turns: [fullTurn],
            };
            updatedId = created.id;
            return [created, ...prev].slice(0, MAX_DIALOGS);
          }

          const next = prev.map((d) =>
            d.id === activeDialogId
              ? {
                  ...d,
                  updatedAt: now,
                  turns: [...d.turns, fullTurn],
                }
              : d,
          );
          const active = next.find((d) => d.id === activeDialogId)!;
          return [active, ...next.filter((d) => d.id !== activeDialogId)];
        });
        return updatedId;
      }

      const newId = `dlg-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`;
      const created: SearchDialog = {
        id: newId,
        title: shortTitle,
        updatedAt: now,
        turns: [fullTurn],
      };
      setDialogs((prev) => [created, ...prev].slice(0, MAX_DIALOGS));
      setActiveDialogId(newId);
      return newId;
    },
    [activeDialogId],
  );

  const selectDialog = useCallback((dialogId: string) => {
    setActiveDialogId(dialogId);
  }, []);

  const clearActiveDialog = useCallback(() => {
    setActiveDialogId(null);
  }, []);

  const deleteDialog = useCallback(
    (dialogId: string) => {
      setDialogs((prev) => prev.filter((d) => d.id !== dialogId));
      setActiveDialogId((prev) => (prev === dialogId ? null : prev));
    },
    [],
  );

  const clearAllDialogs = useCallback(() => {
    setDialogs([]);
    setActiveDialogId(null);
  }, []);

  const activeDialog =
    dialogs.find((d) => d.id === activeDialogId) ?? null;

  return {
    dialogs,
    activeDialogId,
    activeDialog,
    recordSearchTurn,
    selectDialog,
    clearActiveDialog,
    deleteDialog,
    clearAllDialogs,
  };
}
