import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { ExternalLinkIcon } from './Icons';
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
    yearsText,
    enrichedItem.origin_country.join(', '),
    enrichedItem.genres.join(', '),
  ].filter(Boolean);

  const visibleReasons = enrichedItem.reasons.filter((reason) => {
    const label = reason.condition_label.trim().toLowerCase();
    const id = (reason.condition_id ?? '').trim().toLowerCase();
    return label !== 'тип' && id !== 'f-type' && id !== 'content_type';
  });

  const forYouText =
    enrichedItem.reason?.trim() ||
    visibleReasons
      .map(
        (reason) =>
          reason.text?.trim() ||
          reason.evidence.find((ev) => ev.quote)?.quote?.trim() ||
          reason.condition_label.trim(),
      )
      .filter(Boolean)
      .slice(0, 2)
      .join(' · ');

  return (
    <article className="top-card">
      <div className="top-card-banner-wrap">
        <Banner item={enrichedItem} hideFallbackLabel>
          <div className="top-card-banner-top">
            <div className="top-card-banner-left">
              <span
                className={`top-card-type-badge ${
                  enrichedItem.content_type === 'series'
                    ? 'top-card-type-badge--series'
                    : 'top-card-type-badge--film'
                }`}
              >
                {badgeText}
              </span>
              {ageText && <span className="top-card-age-badge">{ageText}</span>}
            </div>

            <div className="top-card-banner-badges">
              <span
                className="top-card-rank-pill"
                aria-label={`Позиция ${enrichedItem.rank}`}
              >
                #{enrichedItem.rank}
              </span>
            </div>
          </div>

          <div className="top-card-banner-scrim" />

          <div className="top-card-banner-overlay">
            <div className="top-card-banner-title-row">
              <h3 className="top-card-banner-title">{enrichedItem.title}</h3>
              {ratingText && (
                <span className="top-card-rating-pill">{ratingText}</span>
              )}
            </div>
            {metaParts.length > 0 && (
              <p className="top-card-banner-meta">{metaParts.join(' · ')}</p>
            )}
            {forYouText && (
              <div className="top-card-banner-for-you">
                <span className="top-card-banner-for-you-label">Это для вас!</span>
                <p className="top-card-banner-for-you-text">{forYouText}</p>
              </div>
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
        </Banner>
      </div>
    </article>
  );
}
