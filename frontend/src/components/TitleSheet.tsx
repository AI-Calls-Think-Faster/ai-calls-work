import { useEffect, useRef, useState } from 'react';
import type { CatalogItem, Condition, Reason, ResultItem, UnverifiedItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { pickNextCta } from '../config/ctaPhrases';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import type { LiveFacts } from '../utils/chosen';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { AlertIcon, CheckIcon, CloseIcon, ExternalLinkIcon, InfoIcon } from './Icons';
import './TitleSheet.css';

interface TitleSheetProps {
  item: ResultItem | UnverifiedItem | CatalogItem;
  /** Поиск ещё идёт: факты — только известные сейчас, кнопка останавливает подбор. */
  live?: LiveFacts;
  /** Жёсткие условия запроса: чип фильтра — со значением («Страна: Франция»), а не одной подписью. */
  filters?: Condition[];
  onClose: () => void;
  /** Остановить поиск на этом тайтле. */
  onChoose?: () => void;
  /** Прокрутить к полной карточке под лентой: цитаты, источники, что не сошлось. */
  onDetails?: () => void;
}

/** Тип («фильм»/«сериал») — уже в мете; «узнан без подтверждения» — не факт. */
function isTypeCondition(id: string | null, label: string): boolean {
  const key = (id ?? '').trim().toLowerCase();
  return key === 'f-content_type' || key === 'content_type' || key === 'f-type' || label.trim().toLowerCase() === 'тип';
}

function matchedFacts(reasons: Reason[]): Reason[] {
  return reasons.filter(
    (reason) =>
      (reason.condition_id ?? '').toLowerCase() !== 'named' &&
      !isTypeCondition(reason.condition_id, reason.condition_label),
  );
}

function conditionText(condition: Condition): string {
  return condition.field === 'alternatives' ? condition.value : `${condition.label}: ${condition.value}`;
}

const LIVE_HEADING: Record<LiveFacts['stage'], string> = {
  draft: 'Черновой отбор',
  checking: 'Уже сошлось',
  dropped: 'Основной отбор его не оставил',
};

/**
 * Плашка тайтла снизу экрана: широкий баннер, поверх него — описание, справа — сошедшиеся
 * факты и кнопка «вот оно». Во время поиска кнопка останавливает подбор на этом тайтле,
 * после выдачи — ведёт на Иви. Полная карточка с цитатами — под лентой.
 */
export function TitleSheet({ item, live, filters, onClose, onChoose, onDetails }: TitleSheetProps) {
  const { item: media } = useIviMedia(item, 'banner');
  const key = `${item.table}-${item.id}`;
  const [cta, setCta] = useState(() => pickNextCta());
  const lastKey = useRef(key);
  const closeRef = useRef<HTMLButtonElement>(null);

  // Новый тайтл — новая фраза, без повтора прежней.
  useEffect(() => {
    if (lastKey.current === key) return;
    lastKey.current = key;
    setCta((prev) => pickNextCta(prev));
  }, [key]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  // Клик мимо плашки закрывает её. Клик по кадру ленты не считаем: кадр сам переключает тайтл.
  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (event.button !== 0 || !(event.target instanceof Element)) return;
      if (event.target.closest('.title-sheet-inner, .film-reel-frame--interactive')) return;
      onClose();
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => document.removeEventListener('pointerdown', onPointerDown);
  }, [onClose]);

  useEffect(() => {
    closeRef.current?.focus({ preventScroll: true });
  }, []);

  const meta = [
    CONTENT_TYPE_BADGE[media.content_type],
    formatYears(media.years),
    media.origin_country.join(', '),
    media.genres.slice(0, 3).join(', '),
    formatRating(media.ivi_rating),
    formatAge(media.age_restriction),
  ].filter(Boolean);

  return (
    <aside
      className={`title-sheet ${live ? 'title-sheet--live' : ''}`}
      role="dialog"
      aria-label={`${media.title}: описание и совпадения`}
    >
      <div className="ivi-container">
        <div className="title-sheet-inner">
          <div className="title-sheet-backdrop" aria-hidden="true">
            <Banner item={media} hideFallbackLabel />
          </div>

          <div className="title-sheet-text">
            <h3 className="title-sheet-title">{media.title}</h3>
            {meta.length > 0 && <p className="title-sheet-meta">{meta.join(' · ')}</p>}
            <p className="title-sheet-synopsis" tabIndex={0}>
              {media.synopsis ?? 'Описания в каталоге нет.'}
            </p>
          </div>

          <div className="title-sheet-side">
            {live ? <LiveFactsView facts={live} /> : <ResultFactsView item={item} filters={filters ?? []} />}

            <div className="title-sheet-actions">
              {live ? (
                <button
                  type="button"
                  className="title-sheet-cta"
                  onClick={onChoose}
                  aria-label={`${cta} Остановить поиск на «${media.title}»`}
                >
                  <span>{cta}</span>
                </button>
              ) : (
                media.ivi_url && (
                  <a
                    className="title-sheet-cta"
                    href={media.ivi_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={`${cta} Смотреть «${media.title}» на Иви`}
                  >
                    <span>{cta}</span>
                    <ExternalLinkIcon />
                  </a>
                )
              )}
              {live ? (
                <p className="title-sheet-hint">Поиск остановится на этом тайтле</p>
              ) : (
                onDetails && (
                  <button type="button" className="title-sheet-details" onClick={onDetails}>
                    Подробнее
                  </button>
                )
              )}
            </div>
          </div>

          <button
            ref={closeRef}
            type="button"
            className="title-sheet-close"
            aria-label="Закрыть"
            onClick={onClose}
          >
            <CloseIcon />
          </button>
        </div>
      </div>
    </aside>
  );
}

function ResultFactsView({ item, filters }: { item: TitleSheetProps['item']; filters: Condition[] }) {
  const byId = new Map(filters.map((c) => [c.id, c]));
  const reasons = 'reasons' in item ? item.reasons : [];
  const facts = matchedFacts(reasons);
  const missing = 'missing' in item ? item.missing.length : 0;
  const summary = 'reason' in item && facts.length === 0 ? item.reason : null;
  return (
    <div className="title-sheet-facts">
      <div className="title-sheet-facts-heading">Совпало с запросом</div>
      {facts.length > 0 ? (
        <ul className="title-sheet-fact-list">
          {facts.map((reason, index) => (
            <li
              key={`${reason.condition_id ?? 'fact'}-${index}`}
              className={`title-sheet-fact title-sheet-fact--${reason.status}`}
              title={reason.status === 'confirmed' ? 'подтверждено карточкой' : 'совпадает по смыслу описания'}
            >
              {reason.status === 'confirmed' ? <CheckIcon /> : <InfoIcon />}
              <span>
                {reason.status === 'confirmed' && byId.has(reason.condition_id ?? '')
                  ? conditionText(byId.get(reason.condition_id ?? '')!)
                  : reason.condition_label}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="title-sheet-summary">{summary ?? 'Совпадений с условиями запроса не нашлось.'}</p>
      )}
      {missing > 0 && (
        <p className="title-sheet-missing">
          Не нашлось в описании: {missing} {missing === 1 ? 'условие' : missing < 5 ? 'условия' : 'условий'}
        </p>
      )}
    </div>
  );
}

function LiveFactsView({ facts }: { facts: LiveFacts }) {
  const matched = facts.matched.filter((c) => !isTypeCondition(c.id, c.label));
  return (
    <div className="title-sheet-facts">
      <div className="title-sheet-facts-heading">{LIVE_HEADING[facts.stage]}</div>
      {facts.stage === 'draft' && (
        <p className="title-sheet-summary">Быстрая модель угадала его по запросу — условия ещё не сверяли.</p>
      )}
      {facts.stage === 'dropped' && (
        <p className="title-sheet-summary">По карточке он не прошёл условия запроса. Узнали его — выбирайте.</p>
      )}
      {(matched.length > 0 || facts.missed.length > 0) && (
        <ul className="title-sheet-fact-list">
          {matched.map((c) => (
            <li key={c.id} className="title-sheet-fact title-sheet-fact--confirmed" title="по карточке каталога">
              <CheckIcon />
              <span>{conditionText(c)}</span>
            </li>
          ))}
          {facts.missed.map((c) => (
            <li key={c.id} className="title-sheet-fact title-sheet-fact--missed" title="по карточке не сходится">
              <AlertIcon />
              <span>{conditionText(c)}</span>
            </li>
          ))}
        </ul>
      )}
      {facts.stage === 'checking' && matched.length === 0 && facts.missed.length === 0 && (
        <p className="title-sheet-summary">Условий по карточке каталога в запросе нет.</p>
      )}
      {facts.stage !== 'draft' && facts.pending.length > 0 && (
        <p className="title-sheet-pending">
          <span className="title-sheet-pending-label">Ещё сверяем с описанием:</span>{' '}
          {facts.pending.map((c) => c.value).join('; ')}
        </p>
      )}
    </div>
  );
}
