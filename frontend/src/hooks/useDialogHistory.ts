import { useCallback, useEffect, useState } from 'react';
import type { Modality, SearchResponse } from '../api/types';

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

const DIALOGS_STORAGE_KEY = 'ivi-ai-dialogs-v1';
const MAX_DIALOGS = 30;

function readInitialDialogs(): SearchDialog[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(DIALOGS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as SearchDialog[];
    return Array.isArray(parsed) ? parsed : [];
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
