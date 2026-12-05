import { useEffect } from 'react';
import type { ApiError } from '../api/client';
import type { SearchResponse } from '../api/types';
import type { CompareStatus } from '../hooks/useCompare';
import type { ItemDiff } from '../utils/diff';
import { formatMs } from '../utils/format';
import { itemKey } from '../utils/keys';
import { formatYears } from '../utils/years';
import { DeltaBadge } from './DeltaBadge';
import { ErrorState } from './ErrorState';
import { CloseIcon, ExternalLinkIcon } from './Icons';
import { Poster } from './Poster';
import './CompareView.css';

interface CompareViewProps {
  isOpen: boolean;
  status: CompareStatus;
  before: SearchResponse | null;
  after: SearchResponse | null;
  error: ApiError | null;
  diffMap: Map<string, ItemDiff>;
  onClose: () => void;
  onRetry: () => void;
}

export function CompareView({
  isOpen,
  status,
  before,
  after,
  error,
  diffMap,
  onClose,
  onRetry,
}: CompareViewProps) {
  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  let newCount = 0;
  let upCount = 0;
  let explainedCount = 0;
  diffMap.forEach((d) => {
    if (d.status === 'new') newCount += 1;
    if (d.status === 'up') upCount += 1;
    if (d.status === 'explained' || d.addedEnrichmentEvidence > 0) explainedCount += 1;
  });

  return (
    <div
      className="compare-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="compare-modal"
        role="dialog"
        aria-modal="true"
        aria-label="Сравнение До и После обогащения"
      >
        <div className="compare-head">
          <div>
            <h2 className="compare-title">Сравнение До / После обогащения</h2>
            {status === 'success' && (
              <p className="compare-summary">
                Появилось: {newCount} · Поднялось: {upCount} · Получило новое объяснение:{' '}
                {explainedCount}
              </p>
            )}
          </div>

          <button
            type="button"
            className="expert-close-btn"
            aria-label="Закрыть сравнение"
            onClick={onClose}
          >
            <CloseIcon />
          </button>
        </div>

        <div className="compare-body">
          {status === 'loading' && (
            <div className="compare-loading">
              <div className="skeleton-shimmer compare-skeleton-box" />
              <div className="skeleton-shimmer compare-skeleton-box" />
            </div>
          )}

          {status === 'error' && error && (
            <ErrorState error={error} onRetry={onRetry} />
          )}

          {status === 'success' && before && after && (
            <div className="compare-columns">
              <div className="compare-col">
                <div className="compare-col-head">
                  <h3 className="compare-col-title">До обогащения (ВЫКЛ)</h3>
                  <span className="compare-col-meta">
                    {before.items.length} в выдаче · {formatMs(before.trace.total_ms)}
                  </span>
                </div>

                {before.items.length === 0 ? (
                  <p className="compare-empty">
                    {before.empty_reason ||
                      `Подтверждённых позиций нет (частично подтверждённых: ${before.unverified_items.length}).`}
                  </p>
                ) : (
                  before.items.map((item) => (
                    <div key={itemKey(item)} className="compare-row">
                      <div className="compare-poster-mini">
                        <Poster item={item} compact />
                      </div>
                      <div className="compare-row-body">
                        <div className="compare-row-top">
                          <span className="compare-rank">#{item.rank}</span>
                          <span className="compare-item-title">{item.title}</span>
                        </div>
                        <span className="compare-item-meta">
                          {formatYears(item.years)} · {item.genres.join(', ')}
                        </span>
                      </div>
                    </div>
                  ))
                )}
              </div>

              <div className="compare-col">
                <div className="compare-col-head">
                  <h3 className="compare-col-title">После обогащения (ВКЛ)</h3>
                  <span className="compare-col-meta">
                    {after.items.length} в выдаче · {formatMs(after.trace.total_ms)}
                  </span>
                </div>

                {after.items.length === 0 ? (
                  <p className="compare-empty">
                    {after.empty_reason ||
                      `Подтверждённых позиций нет (частично подтверждённых: ${after.unverified_items.length}).`}
                  </p>
                ) : (
                  after.items.map((item) => {
                    const diff = diffMap.get(itemKey(item));
                    const enrichmentEvidences = item.reasons.flatMap((r) =>
                      r.evidence.filter((ev) => ev.source === 'enrichment'),
                    );

                    return (
                      <div key={itemKey(item)} className="compare-row">
                        <div className="compare-poster-mini">
                          <Poster item={item} compact />
                        </div>
                        <div className="compare-row-body">
                          <div className="compare-row-top">
                            <span className="compare-rank">#{item.rank}</span>
                            <span className="compare-item-title">{item.title}</span>
                            <DeltaBadge diff={diff} />
                          </div>
                          <span className="compare-item-meta">
                            {formatYears(item.years)} · {item.genres.join(', ')}
                          </span>

                          {enrichmentEvidences.length > 0 && (
                            <div className="compare-enrichment-links">
                              {enrichmentEvidences.map((ev, idx) =>
                                ev.url ? (
                                  <a
                                    key={`${ev.url}-${idx}`}
                                    href={ev.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="compare-source-link"
                                  >
                                    <span>{ev.title}</span>
                                    <ExternalLinkIcon width={11} height={11} />
                                  </a>
                                ) : (
                                  <span key={`${ev.title}-${idx}`} className="compare-item-meta">
                                    {ev.title}
                                  </span>
                                ),
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
