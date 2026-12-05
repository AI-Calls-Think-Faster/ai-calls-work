import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import type {
  CatalogItem,
  CatalogTable,
  CatalogTitleSuggestion,
  DemoProfile,
  WatchHistoryEntry,
} from '../api/types';
import { searchCatalogTitles } from '../api/watchHistory';
import { env } from '../config/env';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { itemKey } from '../utils/keys';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { CheckIcon, CloseIcon, PlusIcon, SearchIcon, TrashIcon } from './Icons';
import './WatchHistoryModal.css';

interface WatchHistoryModalProps {
  isOpen: boolean;
  profile: DemoProfile | null;
  items: WatchHistoryEntry[];
  onClose: () => void;
  onAdd: (item: CatalogItem) => Promise<void>;
  onRemove: (table: CatalogTable, id: number) => Promise<void>;
}

function WatchHistorySuggestionRow({
  suggestion,
  alreadyAdded,
  busy,
  onAdd,
}: {
  suggestion: CatalogTitleSuggestion;
  alreadyAdded: boolean;
  busy: boolean;
  onAdd: (item: CatalogItem) => Promise<void>;
}) {
  const baseItem = useMemo<CatalogItem>(
    () => ({
      ...suggestion.item,
      banner_url: suggestion.banner_url ?? suggestion.item.banner_url ?? null,
      poster: suggestion.poster ?? suggestion.item.poster ?? null,
    }),
    [suggestion],
  );
  const { item: enrichedItem, requestMediaFallback } = useIviMedia(baseItem, 'banner');

  const meta = [
    CONTENT_TYPE_LABELS[suggestion.content_type],
    suggestion.years.length > 0 ? formatYears(suggestion.years) : null,
    suggestion.origin_country?.join(', '),
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="wh-suggestion-row">
      <div className="wh-suggestion-thumb">
        <Banner item={enrichedItem} onImageError={requestMediaFallback} compact />
      </div>
      <div className="wh-suggestion-info">
        <div className="wh-suggestion-title">{suggestion.title}</div>
        <div className="wh-suggestion-meta">{meta}</div>
      </div>
      <button
        type="button"
        className={`wh-add-btn ${alreadyAdded ? 'wh-add-btn--added' : ''}`}
        disabled={alreadyAdded || busy}
        onClick={() => void onAdd(enrichedItem)}
      >
        {alreadyAdded ? (
          <>
            <CheckIcon />
            <span>В истории</span>
          </>
        ) : (
          <>
            <PlusIcon />
            <span>{busy ? 'Добавляем…' : 'Добавить'}</span>
          </>
        )}
      </button>
    </div>
  );
}

function WatchHistoryCard({
  entry,
  busy,
  onRemove,
}: {
  entry: WatchHistoryEntry;
  busy: boolean;
  onRemove: (table: CatalogTable, id: number) => Promise<void>;
}) {
  const { item: enrichedEntry, requestMediaFallback } = useIviMedia(entry, 'banner');
  const meta = [
    CONTENT_TYPE_LABELS[enrichedEntry.content_type],
    enrichedEntry.years.length > 0 ? formatYears(enrichedEntry.years) : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <article className="wh-card">
      <div className="wh-card-poster">
        <Banner item={enrichedEntry} onImageError={requestMediaFallback} />
      </div>
      <div className="wh-card-body">
        <h3 className="wh-card-title">{enrichedEntry.title}</h3>
        <p className="wh-card-meta">{meta}</p>
      </div>
      <button
        type="button"
        className="wh-remove-btn"
        disabled={busy}
        aria-label={`Удалить ${enrichedEntry.title} из истории`}
        title="Удалить из истории"
        onClick={() => void onRemove(enrichedEntry.table, enrichedEntry.id)}
      >
        <TrashIcon />
        <span>{busy ? 'Удаляем…' : 'Убрать'}</span>
      </button>
    </article>
  );
}

export function WatchHistoryModal({
  isOpen,
  profile,
  items,
  onClose,
  onAdd,
  onRemove,
}: WatchHistoryModalProps) {
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<CatalogTitleSuggestion[]>([]);
  const [searching, setSearching] = useState(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const watchedKeySet = useMemo(
    () => new Set(items.map((entry) => itemKey(entry))),
    [items],
  );

  useEffect(() => {
    if (!isOpen) {
      setActionError(null);
      setCatalogError(null);
      setPendingKey(null);
      return;
    }
    const timer = window.setTimeout(() => inputRef.current?.focus(), 40);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen) return;
    const controller = new AbortController();
    setSearching(true);
    setCatalogError(null);

    const delay = env.useMocks ? 0 : 200;
    const timer = window.setTimeout(() => {
      searchCatalogTitles(query, 10, controller.signal)
        .then((res) => {
          if (!controller.signal.aborted) {
            setSuggestions(res);
          }
        })
        .catch((err) => {
          if (!controller.signal.aborted) {
            setSuggestions([]);
            setCatalogError(
              err instanceof ApiError
                ? err.message
                : 'Не удалось загрузить каталог.',
            );
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setSearching(false);
          }
        });
    }, delay);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [isOpen, query]);

  const handleAdd = async (item: CatalogItem) => {
    if (pendingKey) return;
    const key = itemKey(item);
    setActionError(null);
    setPendingKey(key);
    try {
      await onAdd(item);
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : 'Не удалось добавить фильм в историю.',
      );
    } finally {
      setPendingKey(null);
    }
  };

  const handleRemove = async (table: CatalogTable, id: number) => {
    if (pendingKey) return;
    const key = `${table}-${id}`;
    setActionError(null);
    setPendingKey(key);
    try {
      await onRemove(table, id);
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : 'Не удалось удалить фильм из истории.',
      );
    } finally {
      setPendingKey(null);
    }
  };

  if (!isOpen) {
    return null;
  }

  return (
    <div
      className="wh-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        className="wh-modal"
        role="dialog"
        aria-modal="true"
        aria-label="История просмотров"
      >
        <header className="wh-head">
          <div>
            <h2 className="wh-title">История просмотров</h2>
            <p className="wh-subtitle">
              {profile
                ? `Профиль «${profile.name}» · просмотренные тайтлы исключаются из тематических подборок`
                : 'Выберите профиль, чтобы сохранять историю просмотров'}
            </p>
          </div>
          <button
            type="button"
            className="wh-close-btn"
            aria-label="Закрыть историю просмотров"
            onClick={onClose}
          >
            <CloseIcon />
          </button>
        </header>

        <div className="wh-search-box">
          <div className="wh-search-field-wrap">
            <SearchIcon className="wh-search-icon" />
            <input
              ref={inputRef}
              type="text"
              className="wh-search-input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Найти фильм или сериал в каталоге, чтобы отметить просмотренным..."
              aria-label="Поиск по каталогу для добавления в историю"
            />
            {query && (
              <button
                type="button"
                className="wh-clear-btn"
                aria-label="Очистить поиск"
                onClick={() => setQuery('')}
              >
                <CloseIcon />
              </button>
            )}
          </div>

          <div className="wh-suggestions" aria-label="Подсказки каталога">
            {searching && suggestions.length === 0 ? (
              <div className="wh-suggestions-empty">Ищем в каталоге…</div>
            ) : catalogError ? (
              <div className="wh-suggestions-error" role="alert">
                {catalogError}
              </div>
            ) : suggestions.length === 0 ? (
              <div className="wh-suggestions-empty">
                {query.trim()
                  ? `По запросу «${query.trim()}» ничего не найдено в каталоге.`
                  : 'В каталоге пока нет доступных позиций.'}
              </div>
            ) : (
              suggestions.map((sug) => {
                const keyStr = `${sug.key.table}-${sug.key.id}`;
                return (
                  <WatchHistorySuggestionRow
                    key={keyStr}
                    suggestion={sug}
                    alreadyAdded={watchedKeySet.has(keyStr)}
                    busy={pendingKey === keyStr}
                    onAdd={handleAdd}
                  />
                );
              })
            )}
          </div>
        </div>

        <div className="wh-body">
          {actionError && (
            <div className="wh-action-error" role="alert">
              {actionError}
            </div>
          )}

          <div className="wh-section-head">
            <span>Отмеченные фильмы и сериалы</span>
            <span className="wh-count">{items.length}</span>
          </div>

          {items.length === 0 ? (
            <div className="wh-empty">
              Пока ничего не отмечено. Добавьте просмотренный фильм выше, чтобы агент не
              предлагал его в новых тематических подборках.
            </div>
          ) : (
            <div className="wh-grid">
              {items.map((entry) => {
                const keyStr = itemKey(entry);
                return (
                  <WatchHistoryCard
                    key={keyStr}
                    entry={entry}
                    busy={pendingKey === keyStr}
                    onRemove={handleRemove}
                  />
                );
              })}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
