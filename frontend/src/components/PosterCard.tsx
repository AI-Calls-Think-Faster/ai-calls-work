import { useState } from 'react';
import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { ChevronDownIcon, ExternalLinkIcon } from './Icons';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './PosterCard.css';

interface PosterCardProps {
  item: ResultItem;
}

export function PosterCard({ item }: PosterCardProps) {
  const [expanded, setExpanded] = useState(false);
  const { item: enrichedItem, requestPosterFallback } = useIviMedia(item, 'poster');

  const yearsText = formatYears(enrichedItem.years);
  const ratingText = formatRating(enrichedItem.ivi_rating);
  const metaParts = [
    CONTENT_TYPE_LABELS[enrichedItem.content_type],
    yearsText,
    ratingText ? `Иви ${ratingText}` : null,
  ].filter(Boolean);

  return (
    <article className="poster-card">
      <Poster item={enrichedItem} onImageError={requestPosterFallback} />

      <div className="poster-card-body">
        <div className="poster-card-title-row">
          <h3 className="poster-card-title">{enrichedItem.title}</h3>
          <span className="poster-card-rank">#{enrichedItem.rank}</span>
        </div>

        <p className="poster-card-meta">{metaParts.join(' · ')}</p>

        <div className="poster-card-actions">
          {(enrichedItem.reason || enrichedItem.reasons.length > 0) && (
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

          {enrichedItem.ivi_url && (
            <a
              href={enrichedItem.ivi_url}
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
            <WhyFits
              summaryReason={enrichedItem.reason}
              reasons={enrichedItem.reasons}
            />
          </div>
        )}
      </div>
    </article>
  );
}
