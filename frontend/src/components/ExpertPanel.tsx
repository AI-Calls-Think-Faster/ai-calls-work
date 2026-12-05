import { useEffect, useRef } from 'react';
import type { Intent, Route, SearchResponse } from '../api/types';
import {
  INTENT_LABELS,
  ROUTE_LABELS,
  WATCH_HISTORY_STATUS_LABELS,
} from '../config/labels';
import { formatMs } from '../utils/format';
import { CloseIcon, SlidersIcon } from './Icons';
import './ExpertPanel.css';

interface ExpertPanelProps {
  isOpen: boolean;
  data: SearchResponse | null;
  onOpen: () => void;
  onClose: () => void;
}

const INTENTS: Intent[] = ['recommend', 'identify'];
const ROUTES: Route[] = ['filters', 'semantic', 'hybrid'];

export function ExpertPanel({
  isOpen,
  data,
  onOpen,
  onClose,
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
  const totalMs = trace?.timings_ms.total_ms ?? 0;
  const semanticMs = trace?.timings_ms.semantic_ms ?? 0;
  const semanticRatio =
    totalMs > 0 ? Math.min(100, Math.round((semanticMs / totalMs) * 100)) : 0;

  const historyMeta = trace
    ? WATCH_HISTORY_STATUS_LABELS[trace.watch_history_status]
    : null;

  return (
    <>
      <div className="expert-fab-wrap">
        <button
          type="button"
          className="expert-fab-btn"
          aria-label="Открыть панель эксперта"
          onClick={onOpen}
        >
          <SlidersIcon />
          <span>Панель эксперта</span>
          {trace && trace.semantic_calls === 0 && (
            <span className="expert-fab-dot" title="Смысловой поиск не вызывался (0)" />
          )}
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
            aria-label="Панель эксперта и трассировка поиска"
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
              {!trace ? (
                <div className="expert-block">
                  <div className="expert-block-label">Трассировка конвейера</div>
                  <p className="expert-empty-hint">
                    Выполните поиск, чтобы увидеть задачу (подбор или поиск по фрагменту),
                    маршрут агента, извлечённые условия, число кандидатов, статус истории
                    просмотров и тайминги.
                  </p>
                </div>
              ) : (
                <>
                  <div className="expert-block">
                    <div className="expert-block-label">Задача (intent)</div>
                    <div className="expert-intent-grid">
                      {INTENTS.map((intentKey) => (
                        <div
                          key={intentKey}
                          className={`expert-seg ${
                            trace.intent === intentKey ? 'expert-seg--active' : ''
                          }`}
                        >
                          <span>{INTENT_LABELS[intentKey].title}</span>
                          <span className="expert-seg-code">{intentKey}</span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Маршрут (route)</div>
                    <div className="expert-route-segments">
                      {ROUTES.map((routeKey) => (
                        <div
                          key={routeKey}
                          className={`expert-seg ${
                            trace.route === routeKey ? 'expert-seg--active' : ''
                          }`}
                        >
                          <span>{ROUTE_LABELS[routeKey].title}</span>
                          <span className="expert-seg-code">{routeKey}</span>
                        </div>
                      ))}
                    </div>
                    <p className="expert-route-reason">{trace.route_reason}</p>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Извлечённые условия</div>
                    {trace.filters_applied.length > 0 ||
                    (trace.semantic_conditions && trace.semantic_conditions.length > 0) ? (
                      <ul className="expert-conditions-list">
                        {trace.filters_applied.map((f) => (
                          <li
                            key={`${f.field}-${f.value}`}
                            className="expert-condition-row"
                          >
                            <span className="expert-condition-key">{f.label}:</span>
                            <span className="expert-condition-val">{f.value}</span>
                          </li>
                        ))}
                        {trace.semantic_conditions?.map((cond) => (
                          <li
                            key={cond}
                            className="expert-condition-row expert-condition-row--semantic"
                          >
                            <span>{cond}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="expert-empty-hint">
                        Дополнительные ограничения не выделялись.
                      </p>
                    )}
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Вызовы смыслового поиска</div>
                    <div
                      className={`expert-semantic-row ${
                        trace.semantic_calls === 0
                          ? 'expert-semantic-row--zero'
                          : 'expert-semantic-row--nonzero'
                      }`}
                    >
                      <div>
                        <div className="expert-semantic-caption">semantic_calls</div>
                        <div className="expert-empty-hint">
                          {trace.semantic_calls === 0
                            ? 'Только фильтры каталога, без смысловых вызовов'
                            : 'Задействован смысловой этап'}
                        </div>
                      </div>
                      <span className="expert-semantic-num">{trace.semantic_calls}</span>
                    </div>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">История просмотров</div>
                    <div className="expert-history-summary">
                      <div className="expert-history-top">
                        <span className="expert-history-title">
                          {historyMeta?.title ?? trace.watch_history_status}
                        </span>
                        <span
                          className={`expert-history-code expert-history-code--${trace.watch_history_status}`}
                        >
                          {trace.watch_history_status}
                        </span>
                      </div>
                      <div className="expert-history-row">
                        <span className="expert-empty-hint">{historyMeta?.hint}</span>
                        <span className="expert-history-excluded">
                          Исключено: <strong>{trace.excluded_watched}</strong>
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="expert-block">
                    <div className="expert-block-label">Кандидаты и тайминги</div>
                    <div className="expert-metrics-grid">
                      <div className="expert-metric-row">
                        <div className="expert-metric-key">После фильтров</div>
                        <div className="expert-metric-val">
                          {trace.candidates_after_filter} / {trace.candidates_total}
                        </div>
                      </div>
                      <div className="expert-metric-row">
                        <div className="expert-metric-key">Общее время</div>
                        <div className="expert-metric-val">{formatMs(totalMs)}</div>
                      </div>
                      {trace.timings_ms.parse_ms !== undefined && (
                        <div className="expert-metric-row">
                          <div className="expert-metric-key">Разбор запроса</div>
                          <div className="expert-metric-val">
                            {formatMs(trace.timings_ms.parse_ms)}
                          </div>
                        </div>
                      )}
                      {trace.timings_ms.retrieval_ms !== undefined && (
                        <div className="expert-metric-row">
                          <div className="expert-metric-key">Отбор кандидатов</div>
                          <div className="expert-metric-val">
                            {formatMs(trace.timings_ms.retrieval_ms)}
                          </div>
                        </div>
                      )}
                      <div className="expert-metric-row">
                        <div className="expert-metric-key">Смысловой этап</div>
                        <div className="expert-metric-val">{formatMs(semanticMs)}</div>
                      </div>
                      <div className="expert-metric-row">
                        <div className="expert-metric-key">Исключено историей</div>
                        <div className="expert-metric-val">{trace.excluded_watched}</div>
                      </div>
                    </div>

                    <div
                      className="expert-latency-bar"
                      title={`Доля смыслового этапа: ${semanticRatio}%`}
                    >
                      <div
                        className="expert-latency-fill"
                        style={{ width: `${semanticRatio}%` }}
                      />
                    </div>
                  </div>
                </>
              )}
            </div>
          </aside>
        </div>
      )}
    </>
  );
}
