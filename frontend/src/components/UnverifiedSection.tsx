import type { UnverifiedItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { AlertIcon, ExternalLinkIcon } from './Icons';
import { WhyFits } from './WhyFits';
import './UnverifiedSection.css';

/** Карточка частичного совпадения: что подтверждено и чего не хватает. */
export function UnverifiedCard({ item }: { item: UnverifiedItem }) {
  const { item: enrichedItem } = useIviMedia(item, 'banner');

  const ratingText = formatRating(enrichedItem.ivi_rating);
  const ageText = formatAge(enrichedItem.age_restriction);
  const badgeText = CONTENT_TYPE_BADGE[enrichedItem.content_type];
  const metaParts = [
    formatYears(enrichedItem.years),
    enrichedItem.origin_country.join(', '),
  ].filter(Boolean);

  return (
    <article className="unverified-card">
      <div className="unverified-banner-wrap">
        <Banner item={enrichedItem} hideFallbackLabel>
          <div className="unverified-banner-top">
            <div className="unverified-banner-left">
              <span
                className={`unverified-type-badge ${
                  enrichedItem.content_type === 'series'
                    ? 'unverified-type-badge--series'
                    : 'unverified-type-badge--film'
                }`}
              >
                {badgeText}
              </span>
              {ageText && <span className="unverified-age-badge">{ageText}</span>}
            </div>
          </div>

          <div className="unverified-banner-scrim" />

          <div className="unverified-banner-overlay">
            <div className="unverified-banner-title-row">
              <h3 className="unverified-banner-title">{enrichedItem.title}</h3>
              {ratingText && (
                <span className="unverified-rating-pill">{ratingText}</span>
              )}
            </div>
            {metaParts.length > 0 && (
              <p className="unverified-banner-meta">{metaParts.join(' · ')}</p>
            )}
            {enrichedItem.synopsis && (
              <p className="unverified-banner-synopsis">{enrichedItem.synopsis}</p>
            )}
            {enrichedItem.ivi_url && (
              <a
                href={enrichedItem.ivi_url}
                target="_blank"
                rel="noopener noreferrer"
                className="unverified-watch-btn"
              >
                <span>Смотреть на Иви</span>
                <ExternalLinkIcon />
              </a>
            )}
          </div>
        </Banner>
      </div>

      <div className="unverified-body">
        <WhyFits reasons={enrichedItem.reasons} heading="Что подтверждено" />

        {enrichedItem.missing.length > 0 && (
          <div className="unverified-missing-list">
            {enrichedItem.missing.map((gap, idx) => (
              <p key={`${idx}-${gap.slice(0, 12)}`} className="unverified-missing-text">
                {gap}
              </p>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

/** Плашка над выдачей, когда полных совпадений нет — только частичные. */
export function NoConfirmedNotice() {
  return (
    <div className="unverified-banner" role="status">
      <AlertIcon />
      <span>
        Полностью подтверждённых вариантов по всем обязательным условиям нет. На ленте — близкие
        кандидаты, в карточке видно, чего им не хватает.
      </span>
    </div>
  );
}
