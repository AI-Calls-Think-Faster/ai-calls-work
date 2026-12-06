import type { Reason } from '../api/types';
import { EVIDENCE_SOURCE_LABELS } from '../config/labels';
import { AlertIcon, CheckIcon, CloseIcon, ExternalLinkIcon, InfoIcon } from './Icons';
import './WhyFits.css';

interface WhyFitsProps {
  summaryReason?: string;
  reasons: Reason[];
  /** Условия, которые не сошлись: строки ML вида «условие — пояснение». */
  missing?: string[];
  heading?: string;
}

/** «Условие» — пояснение → условие в заголовок пункта, пояснение под ним, как у причин. */
function splitMissing(gap: string): { label: string; text: string } {
  const cut = gap.indexOf(' — ');
  if (cut < 0) return { label: gap, text: '' };
  return { label: gap.slice(0, cut).replace(/^«(.*)»$/, '$1'), text: gap.slice(cut + 3) };
}

function isRedundantTypeReason(reason: Reason): boolean {
  const label = reason.condition_label.trim().toLowerCase();
  const id = (reason.condition_id ?? '').trim().toLowerCase();
  return label === 'тип' || id === 'f-type' || id === 'content_type';
}

/** Причина «почему тайтл показан без подтверждения» (назван или узнан моделью) — от ML. */
const NAMED_REASON_ID = 'named';

function ReasonStatus({ reason }: { reason: Reason }) {
  if (reason.condition_id === NAMED_REASON_ID) {
    return (
      <span className="why-fits-status why-fits-status--unconfirmed">
        <AlertIcon />
        <span>без подтверждения</span>
      </span>
    );
  }
  if (reason.status === 'confirmed') {
    return (
      <span className="why-fits-status why-fits-status--confirmed">
        <CheckIcon />
        <span>подтверждено</span>
      </span>
    );
  }
  return (
    <span className="why-fits-status why-fits-status--interpreted">
      <InfoIcon />
      <span>по смыслу</span>
    </span>
  );
}

export function WhyFits({
  summaryReason,
  reasons,
  missing = [],
  heading = 'Почему подходит',
}: WhyFitsProps) {
  const visibleReasons = reasons.filter((reason) => !isRedundantTypeReason(reason));

  if (!summaryReason && visibleReasons.length === 0 && missing.length === 0) {
    return null;
  }

  return (
    <div className="why-fits">
      <div className="why-fits-heading">{heading}</div>

      {summaryReason && visibleReasons.length === 0 && (
        <p className="why-fits-summary">{summaryReason}</p>
      )}

      {visibleReasons.length + missing.length > 0 && (
        <ul className="why-fits-list">
          {visibleReasons.map((reason, idx) => {
            const catalogQuotes = reason.evidence.filter(
              (ev) => ev.source === 'catalog' && Boolean(ev.quote),
            );
            const enrichmentEvidences = reason.evidence.filter(
              (ev) => ev.source === 'enrichment',
            );
            const hasQuotes = reason.evidence.some((ev) => Boolean(ev.quote));
            const named = reason.condition_id === NAMED_REASON_ID;
            // «Совпадение в описании Иви:» перед цитатой ничего не добавляет; объяснение
            // узнанного тайтла — главное, его показываем всегда.
            const showText = Boolean(reason.text) && (named || !hasQuotes);

            return (
              <li
                key={`${reason.condition_id ?? 'reason'}-${idx}`}
                className={`why-fits-item ${named ? 'why-fits-item--named' : ''}`.trim()}
              >
                <div className="why-fits-row-top">
                  <span className="why-fits-condition">{reason.condition_label}</span>
                  <ReasonStatus reason={reason} />
                </div>

                {showText && <p className="why-fits-text">{reason.text}</p>}

                {catalogQuotes.length > 0 && (
                  <div className="why-fits-evidences">
                    {catalogQuotes.map((ev, evIdx) => (
                      <blockquote
                        key={`cat-${evIdx}-${ev.quote?.slice(0, 12)}`}
                        className="why-fits-quote"
                      >
                        «{ev.quote}»
                      </blockquote>
                    ))}
                  </div>
                )}

                {enrichmentEvidences.length > 0 && (
                  <div className="why-fits-evidences">
                    {enrichmentEvidences.map((ev, evIdx) => {
                      const sourceLabel = EVIDENCE_SOURCE_LABELS[ev.source];
                      const showSourceBadge = !ev.title
                        .toLowerCase()
                        .startsWith(sourceLabel.toLowerCase());

                      return (
                        <div
                          key={`${ev.source}-${ev.title}-${evIdx}`}
                          className="why-fits-evidence"
                        >
                          <div className="why-fits-source-row">
                            {showSourceBadge && (
                              <span className="why-fits-source-badge why-fits-source-badge--enrichment">
                                {sourceLabel}
                              </span>
                            )}

                            {ev.url ? (
                              <a
                                href={ev.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="why-fits-link"
                              >
                                <span>{ev.title}</span>
                                <ExternalLinkIcon />
                              </a>
                            ) : (
                              <span className="why-fits-source-label">{ev.title}</span>
                            )}
                          </div>

                          {ev.quote && (
                            <blockquote className="why-fits-quote">«{ev.quote}»</blockquote>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </li>
            );
          })}

          {missing.map((gap, idx) => {
            const { label, text } = splitMissing(gap);
            return (
              <li key={`missing-${idx}-${gap.slice(0, 12)}`} className="why-fits-item">
                <div className="why-fits-row-top">
                  <span className="why-fits-condition">{label}</span>
                  <span className="why-fits-status why-fits-status--missing">
                    <CloseIcon />
                    <span>не найдено</span>
                  </span>
                </div>
                {text && <p className="why-fits-text">{text}</p>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
