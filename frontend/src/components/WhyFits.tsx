import type { Evidence, Reason } from '../api/types';
import { EVIDENCE_SOURCE_LABELS } from '../config/labels';
import { CheckIcon, ChevronDownIcon, ExternalLinkIcon, InfoIcon } from './Icons';
import './WhyFits.css';

interface WhyFitsProps {
  summaryReason?: string;
  reasons: Reason[];
  heading?: string;
  collapseSummary?: boolean;
}

function EvidenceCitation({ evidence }: { evidence: Evidence }) {
  const { title, quote, url, source } = evidence;
  const sourceLabel = EVIDENCE_SOURCE_LABELS[source];
  return (
    <figure className="why-fits-evidence">
      {quote && <blockquote className="why-fits-quote">«{quote}»</blockquote>}
      <figcaption className="why-fits-source">
        {!title.toLowerCase().startsWith(sourceLabel.toLowerCase()) && (
          <span>{sourceLabel} · </span>
        )}
        {url ? (
          <a href={url} target="_blank" rel="noopener noreferrer" className="why-fits-link">
            {title}<ExternalLinkIcon width={12} height={12} />
          </a>
        ) : title}
      </figcaption>
    </figure>
  );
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
                  <p className="why-fits-condition">{reason.condition_label}</p>
                  <p className="why-fits-status">
                    {reason.status === 'confirmed' ? <CheckIcon /> : <InfoIcon />}
                    {reason.status === 'confirmed' ? 'Подтверждено' : 'Подходит по смыслу'}
                  </p>
                </div>

                <p className="why-fits-text">{reason.text}</p>

                {reason.evidence.length > 0 && (
                  <div className="why-fits-evidences">
                    {reason.evidence.map((ev, evIdx) => (
                      <EvidenceCitation key={`${ev.source}-${ev.title}-${evIdx}`} evidence={ev} />
                    ))}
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
