import { useEffect, useMemo, useRef, useState } from 'react';
import type {
  CatalogItem,
  CatalogTable,
  CatalogTitleSuggestion,
  DemoProfile,
  WatchHistoryEntry,
} from '../api/types';
import { searchCatalogTitles } from '../api/watchHistory';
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
  onAdd,
}: {
  suggestion: CatalogTitleSuggestion;
  alreadyAdded: boolean;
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
  const { item: enrichedItem } = useIviMedia(baseItem, 'banner');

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
        <Banner item={enrichedItem} compact />
      </div>
      <div className="wh-suggestion-info">
        <div className="wh-suggestion-title">{suggestion.title}</div>
        <div className="wh-suggestion-meta">{meta}</div>
      </div>
      <button
        type="button"
        className={`wh-add-btn ${alreadyAdded ? 'wh-add-btn--added' : ''}`}
        disabled={alreadyAdded}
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
            <span>Добавить</span>
          </>
        )}
      </button>
    </div>
  );
}

function WatchHistoryCard({
  entry,
  onRemove,
}: {
  entry: WatchHistoryEntry;
  onRemove: (table: CatalogTable, id: number) => Promise<void>;
}) {
  const { item: enrichedEntry } = useIviMedia(entry, 'banner');
  const meta = [
    CONTENT_TYPE_LABELS[enrichedEntry.content_type],
    enrichedEntry.years.length > 0 ? formatYears(enrichedEntry.years) : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <article className="wh-card">
      <div className="wh-card-poster">
        <Banner item={enrichedEntry} />
      </div>
      <div className="wh-card-body">
        <h3 className="wh-card-title">{enrichedEntry.title}</h3>
        <p className="wh-card-meta">{meta}</p>
      </div>
      <button
        type="button"
        className="wh-remove-btn"
        aria-label={`Удалить ${enrichedEntry.title} из истории`}
        title="Удалить из истории"
        onClick={() => void onRemove(enrichedEntry.table, enrichedEntry.id)}
      >
        <TrashIcon />
        <span>Убрать</span>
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
  const inputRef = useRef<HTMLInputElement>(null);

  const watchedKeySet = useMemo(
    () => new Set(items.map((entry) => itemKey(entry))),
    [items],
  );

  useEffect(() => {
    if (!isOpen) return;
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
    searchCatalogTitles(query, 10, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setSuggestions(res);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setSuggestions([]);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setSearching(false);
        }
      });

    return () => controller.abort();
  }, [isOpen, query]);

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
            ) : suggestions.length === 0 ? (
              <div className="wh-suggestions-empty">
                По запросу «{query}» ничего не найдено в каталоге.
              </div>
            ) : (
              suggestions.map((sug) => {
                const keyStr = `${sug.key.table}-${sug.key.id}`;
                return (
                  <WatchHistorySuggestionRow
                    key={keyStr}
                    suggestion={sug}
                    alreadyAdded={watchedKeySet.has(keyStr)}
                    onAdd={onAdd}
                  />
                );
              })
            )}
          </div>
        </div>

        <div className="wh-body">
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
              {items.map((entry) => (
                <WatchHistoryCard
                  key={itemKey(entry)}
                  entry={entry}
                  onRemove={onRemove}
                />
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
