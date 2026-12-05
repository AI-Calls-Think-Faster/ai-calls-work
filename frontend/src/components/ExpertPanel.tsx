import { useEffect, useRef } from 'react';
import type { Route, SearchResponse } from '../api/types';
import { ROUTE_LABELS } from '../config/labels';
import { formatMs } from '../utils/format';
import { CloseIcon, CompareIcon, SlidersIcon } from './Icons';
import './ExpertPanel.css';

interface ExpertPanelProps {
  isOpen: boolean;
  enrichment: boolean;
  data: SearchResponse | null;
  hasActiveQuery: boolean;
  isComparing: boolean;
  onOpen: () => void;
  onClose: () => void;
  onToggleEnrichment: (next: boolean) => void;
  onCompare: () => void;
}

const ROUTES: Route[] = ['filters', 'semantic', 'hybrid'];

export function ExpertPanel({
  isOpen,
  enrichment,
  data,
  hasActiveQuery,
  isComparing,
  onOpen,
  onClose,
  onToggleEnrichment,
  onCompare,
}: ExpertPanelProps) {
  const drawerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!isOpen) return;
    drawerRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  const trace = data?.trace;
  const semanticRatio =
    trace && trace.total_ms > 0
      ? Math.min(100, Math.round((trace.semantic_ms / trace.total_ms) * 100))
      : 0;

  return (
    <>
      <div className="expert-fab-wrap">
        <button
          type="button"
          className="expert-fab-tooltip"
          onClick={onOpen}
        >
          <span>Режим эксперта</span>
          {trace && trace.semantic_calls === 0 && (
            <span className="expert-fab-dot" title="semantic_calls = 0" />
          )}
        </button>

        <button
          type="button"
          className="expert-fab-btn"
          aria-label="Открыть панель эксперта"
          onClick={onOpen}
        >
          <SlidersIcon />
        </button>
      </div>

      {isOpen && (
        <div
          className="expert-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              onClose();
            }
          }}
        >
          <aside
            ref={drawerRef}
            tabIndex={-1}
            className="expert-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Панель эксперта и трассировка маршрута"
          >
            <div className="expert-drawer-head">
              <h2 className="expert-drawer-title">Панель эксперта</h2>
              <button
                type="button"
                className="expert-close-btn"
                aria-label="Закрыть панель эксперта"
                onClick={onClose}
              >
                <CloseIcon />
              </button>
            </div>

            <div className="expert-drawer-body">
              <div className="expert-block">
                <div className="expert-block-label">Внешнее обогащение</div>
                <div className="expert-toggle-row">
                  <div>
                    <div className="expert-toggle-title">
                      Обогащение (Enrichment): {enrichment ? 'ВКЛ' : 'ВЫКЛ'}
                    </div>
                    <div className="expert-toggle-sub">
                      Передаётся в запрос поиска и перезапускает текущий запрос
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={enrichment}
                    aria-label="Обогащение (Enrichment)"
                    className={`expert-switch ${enrichment ? 'expert-switch--on' : ''}`}
                    onClick={() => onToggleEnrichment(!enrichment)}
                  >
                    <span className="expert-switch-thumb" />
                  </button>
                </div>

                <button
                  type="button"
                  className="expert-compare-btn"
                  disabled={!hasActiveQuery || isComparing}
                  onClick={onCompare}
                >
                  <CompareIcon />
                  <span>{isComparing ? 'Сравниваем…' : 'Сравнить До / После'}</span>
                </button>
              </div>

              {!trace ? (
                <div className="expert-block">
                  <div className="expert-block-label">Трассировка маршрута</div>
                  <p className="expert-empty-hint">
                    Выполните поиск, чтобы увидеть выбранный маршрут (filters / semantic / hybrid),
                    воронку кандидатов, число вызовов смыслового поиска и тайминги.
                  </p>
                </div>
              ) : (
                <>
                  <div className="expert-block">
                    <div className="expert-block-label">Маршрут агента</div>
                    <div className="expert-route-segments">
                      {ROUTES.map((routeKey) => (
                        <div
                          key={routeKey}
                          className={`expert-route-seg ${
                            trace.route === routeKey ? 'expert-route-seg--active' : ''
                          }`}
                        >
                          {ROUTE_LABELS[routeKey].title} ({routeKey})
                        </div>
                      ))}
                    </div>
                    <p className="expert-route-reason">{trace.route_reason}</p>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Выделенные фильтры</div>
                    {trace.filters_applied.length > 0 ? (
                      <div className="expert-filter-chips">
                        {trace.filters_applied.map((f) => (
                          <span key={`${f.field}-${f.value}`} className="expert-filter-chip">
                            {f.label}: {f.value}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="expert-empty-hint">Жёсткие фильтры не применялись.</p>
                    )}
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Вызовы смыслового поиска</div>
                    <div
                      className={`expert-semantic-hero ${
                        trace.semantic_calls === 0
                          ? 'expert-semantic-hero--zero'
                          : 'expert-semantic-hero--nonzero'
                      }`}
                    >
                      <div>
                        <div className="expert-semantic-caption">semantic_calls</div>
                        <div className="expert-empty-hint">
                          {trace.semantic_calls === 0
                            ? 'Дорогой поиск не вызывался'
                            : 'Выполнен смысловой этап'}
                        </div>
                      </div>
                      <span className="expert-semantic-num">{trace.semantic_calls}</span>
                    </div>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Воронка и тайминги</div>
                    <div className="expert-metrics-grid">
                      <div className="expert-metric-tile">
                        <div className="expert-metric-key">candidates_after_filter</div>
                        <div className="expert-metric-val">
                          {trace.candidates_after_filter} / {trace.candidates_total}
                        </div>
                      </div>
                      <div className="expert-metric-tile">
                        <div className="expert-metric-key">enrichment_used</div>
                        <div className="expert-metric-val">
                          {trace.enrichment_used ? 'ВКЛ' : 'ВЫКЛ'}
                        </div>
                      </div>
                      <div className="expert-metric-tile">
                        <div className="expert-metric-key">total_ms</div>
                        <div className="expert-metric-val">{formatMs(trace.total_ms)}</div>
                      </div>
                      <div className="expert-metric-tile">
                        <div className="expert-metric-key">semantic_ms</div>
                        <div className="expert-metric-val">{formatMs(trace.semantic_ms)}</div>
                      </div>
                    </div>

                    <div
                      className="expert-latency-bar"
                      title={`Доля semantic_ms: ${semanticRatio}%`}
                    >
                      <div
                        className="expert-latency-fill"
                        style={{ width: `${semanticRatio}%` }}
                      />
                    </div>
                  </div>

                  {data && (
                    <div className="expert-block">
                      <div className="expert-block-label">
                        Отладка · {data.request_id}
                      </div>
                      <details className="expert-raw-details">
                        <summary>Сырой JSON ответа</summary>
                        <pre className="expert-raw-pre">
                          {JSON.stringify(data, null, 2)}
                        </pre>
                      </details>
                    </div>
                  )}
                </>
              )}
            </div>
          </aside>
        </div>
      )}
    </>
  );
}
