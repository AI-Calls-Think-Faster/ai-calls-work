import { useState } from 'react';
import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import type { ItemDiff } from '../utils/diff';
import { formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { DeltaBadge } from './DeltaBadge';
import { ChevronDownIcon, ExternalLinkIcon } from './Icons';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './PosterCard.css';

interface PosterCardProps {
  item: ResultItem;
  diff?: ItemDiff;
}

export function PosterCard({ item, diff }: PosterCardProps) {
  const [expanded, setExpanded] = useState(false);

  const yearsText = formatYears(item.years);
  const ratingText = formatRating(item.ivi_rating);
  const metaParts = [
    CONTENT_TYPE_LABELS[item.content_type],
    yearsText,
    ratingText ? `Иви ${ratingText}` : null,
  ].filter(Boolean);

  return (
    <article className="poster-card">
      <Poster item={item} />

      <div className="poster-card-body">
        <div className="poster-card-title-row">
          <h3 className="poster-card-title">{item.title}</h3>
          <span className="poster-card-rank">#{item.rank}</span>
        </div>

        <p className="poster-card-meta">{metaParts.join(' · ')}</p>

        <DeltaBadge diff={diff} />

        <div className="poster-card-actions">
          {item.reasons.length > 0 && (
            <button
              type="button"
              className="poster-card-why-btn"
              onClick={() => setExpanded((prev) => !prev)}
              aria-expanded={expanded}
            >
              <span>Почему подходит</span>
              <ChevronDownIcon
                width={13}
                height={13}
                style={{
                  transform: expanded ? 'rotate(180deg)' : 'rotate(0deg)',
                  transition: 'transform 0.15s ease',
                }}
              />
            </button>
          )}

          {item.ivi_url && (
            <a
              href={item.ivi_url}
              target="_blank"
              rel="noopener noreferrer"
              className="poster-card-ext"
            >
              <span>Иви</span>
              <ExternalLinkIcon width={12} height={12} />
            </a>
          )}
        </div>

        {expanded && (
          <div className="poster-card-why-drawer">
            <WhyFits reasons={item.reasons} />
          </div>
        )}
      </div>
    </article>
  );
}
