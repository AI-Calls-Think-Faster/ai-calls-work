import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { ExternalLinkIcon } from './Icons';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './PosterCard.css';

interface PosterCardProps {
  item: ResultItem;
}

export function PosterCard({ item }: PosterCardProps) {
  const { item: enrichedItem, requestMediaFallback } = useIviMedia(item, 'poster');

  const yearsText = formatYears(enrichedItem.years);
  const ratingText = formatRating(enrichedItem.ivi_rating);
  const metaParts = [
    CONTENT_TYPE_LABELS[enrichedItem.content_type],
    yearsText,
    formatAge(enrichedItem.age_restriction),
  ].filter(Boolean);

  return (
    <article className="poster-card">
      <Poster compact item={enrichedItem} onImageError={requestMediaFallback} />

      <div className="poster-card-body">
        <div className="poster-card-title-row">
          <h3 className="poster-card-title">{enrichedItem.title}</h3>
          <span className="poster-card-rank">#{enrichedItem.rank}</span>
        </div>

        <p className="poster-card-meta">{metaParts.join(' · ')}</p>

        {(ratingText || enrichedItem.ivi_url) && (
          <div className="poster-card-links">
            {ratingText && <span aria-label={`Рейтинг Иви ${ratingText}`}>★ {ratingText}</span>}
            {enrichedItem.ivi_url && (
              <a
                href={enrichedItem.ivi_url}
                target="_blank"
                rel="noopener noreferrer"
                className="poster-card-ext"
                aria-label={`${enrichedItem.title} на Иви`}
              >
                На Иви <ExternalLinkIcon width={12} height={12} />
              </a>
            )}
          </div>
        )}
      </div>
      <WhyFits summaryReason={enrichedItem.reason} reasons={enrichedItem.reasons} />
    </article>
  );
}
