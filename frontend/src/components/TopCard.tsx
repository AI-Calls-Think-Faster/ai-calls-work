import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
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
  const { item: enrichedItem, requestMediaFallback } = useIviMedia(item, 'banner');

  const yearsText = formatYears(enrichedItem.years);
  const ratingText = formatRating(enrichedItem.ivi_rating);
  const ageText = formatAge(enrichedItem.age_restriction);
  const metaParts = [
    CONTENT_TYPE_LABELS[enrichedItem.content_type],
    yearsText,
    enrichedItem.origin_country.join(', '),
    enrichedItem.genres.join(', '),
  ].filter(Boolean);

  return (
    <article className="top-card">
      <div className="top-card-banner-wrap">
        <Banner item={enrichedItem} onImageError={requestMediaFallback} />
      </div>
      <div className="top-card-body">
        <div className="top-card-facts">
          {ratingText && <span className="top-card-rating">Иви {ratingText}</span>}
          {ageText && <span>{ageText}</span>}
        </div>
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
      </div>
      <WhyFits collapseSummary summaryReason={enrichedItem.reason} reasons={enrichedItem.reasons} />
    </article>
  );
}
