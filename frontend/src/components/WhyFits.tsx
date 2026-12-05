import type { Reason } from '../api/types';
import { EVIDENCE_SOURCE_LABELS } from '../config/labels';
import { CheckIcon, ChevronDownIcon, ExternalLinkIcon, InfoIcon } from './Icons';
import './WhyFits.css';

interface WhyFitsProps {
  summaryReason?: string;
  reasons: Reason[];
  heading?: string;
  collapseSummary?: boolean;
}

export function WhyFits({
  summaryReason,
  reasons,
  heading = 'Почему подходит',
  collapseSummary = false,
}: WhyFitsProps) {
  if (!summaryReason && reasons.length === 0) {
    return null;
  }

  const summary = summaryReason && <p className="why-fits-summary">{summaryReason}</p>;

  return (
    <div className="why-fits">
      {(!collapseSummary || reasons.length === 0) && summary}

      {reasons.length > 0 && (
        <details className="why-fits-details">
          <summary>{heading}<ChevronDownIcon width={16} height={16} /></summary>
          {collapseSummary && summary}
          <ul className="why-fits-list">
            {reasons.map((reason, idx) => (
              <li
                key={`${reason.condition_id ?? 'reason'}-${idx}`}
                className="why-fits-item"
              >
                <div className="why-fits-row-top">
                  <span className="why-fits-condition">{reason.condition_label}</span>
                  <span
                    className={`why-fits-status ${
                      reason.status === 'confirmed'
                        ? 'why-fits-status--confirmed'
                        : 'why-fits-status--interpreted'
                    }`}
                  >
                    {reason.status === 'confirmed' ? <CheckIcon /> : <InfoIcon />}
                    <span>
                      {reason.status === 'confirmed' ? 'подтверждено' : 'подходит по смыслу'}
                    </span>
                  </span>
                </div>

                <p className="why-fits-text">{reason.text}</p>

                {reason.evidence.length > 0 && (
                  <div className="why-fits-evidences">
                    {reason.evidence.map((ev, evIdx) => {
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
                              <span
                                className={`why-fits-source-badge ${
                                  ev.source === 'enrichment'
                                    ? 'why-fits-source-badge--enrichment'
                                    : 'why-fits-source-badge--catalog'
                                }`}
                              >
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
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
