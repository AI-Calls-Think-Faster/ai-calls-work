import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_BADGE, CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { ExternalLinkIcon } from './Icons';
import { WhyFits } from './WhyFits';
import './TopCard.css';

interface TopCardProps {
  item: ResultItem;
}

export function TopCard({ item }: TopCardProps) {
  const { item: enrichedItem } = useIviMedia(item, 'banner');

  const yearsText = formatYears(enrichedItem.years);
  const ratingText = formatRating(enrichedItem.ivi_rating);
  const ageText = formatAge(enrichedItem.age_restriction);
  const badgeText = CONTENT_TYPE_BADGE[enrichedItem.content_type];
  const metaParts = [
    CONTENT_TYPE_LABELS[enrichedItem.content_type],
    yearsText,
    enrichedItem.origin_country.join(', '),
    enrichedItem.genres.join(', '),
  ].filter(Boolean);

  return (
    <article className="top-card">
      <div className="top-card-banner-wrap">
        <Banner item={enrichedItem}>
          <span
            className={`top-card-type-badge ${
              enrichedItem.content_type === 'series'
                ? 'top-card-type-badge--series'
                : 'top-card-type-badge--film'
            }`}
          >
            {badgeText}
          </span>

          <span
            className="top-card-rank-pill"
            aria-label={`Позиция ${enrichedItem.rank}`}
          >
            #{enrichedItem.rank}
          </span>

          <div className="top-card-banner-scrim" />

          {ratingText && (
            <span className="top-card-rating-pill">{ratingText}</span>
          )}
          {ageText && <span className="top-card-age-badge">{ageText}</span>}
        </Banner>
      </div>

      <div className="top-card-body">
        <h3 className="top-card-title">{enrichedItem.title}</h3>
        <p className="top-card-meta">{metaParts.join(' · ')}</p>

        {enrichedItem.synopsis && (
          <p className="top-card-synopsis">{enrichedItem.synopsis}</p>
        )}

        {enrichedItem.ivi_url && (
          <a
            href={enrichedItem.ivi_url}
            target="_blank"
            rel="noopener noreferrer"
            className="top-card-watch-btn"
          >
            <span>Смотреть на Иви</span>
            <ExternalLinkIcon />
          </a>
        )}

        <WhyFits
          summaryReason={enrichedItem.reason}
          reasons={enrichedItem.reasons}
        />
      </div>
    </article>
  );
}
