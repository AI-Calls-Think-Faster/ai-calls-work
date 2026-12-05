import { useState } from 'react';
import type { UnverifiedItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatAge, formatRating } from '../utils/format';
import { itemKey } from '../utils/keys';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { AlertIcon, ChevronRightIcon, ExternalLinkIcon } from './Icons';
import './UnverifiedSection.css';

interface UnverifiedSectionProps {
  items: UnverifiedItem[];
  noConfirmedItems: boolean;
}

function UnverifiedCard({ item }: { item: UnverifiedItem }) {
  const { item: enrichedItem } = useIviMedia(item, 'banner');
  const [isMissingOpen, setIsMissingOpen] = useState(false);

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

      {enrichedItem.missing.length > 0 && (
        <div className="unverified-body">
          <button
            type="button"
            className="unverified-missing-toggle"
            aria-expanded={isMissingOpen}
            onClick={() => setIsMissingOpen((prev) => !prev)}
          >
            <span>Что не подтверждено</span>
            <ChevronRightIcon
              className={`unverified-missing-chevron ${
                isMissingOpen ? 'unverified-missing-chevron--open' : ''
              }`}
            />
          </button>

          {isMissingOpen && (
            <div className="unverified-missing-list">
              {enrichedItem.missing.map((gap, idx) => (
                <p key={`${idx}-${gap.slice(0, 12)}`} className="unverified-missing-text">
                  {gap}
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </article>
  );
}

export function UnverifiedSection({
  items,
  noConfirmedItems,
}: UnverifiedSectionProps) {
  if (items.length === 0) {
    return null;
  }

  const gridCountClass =
    items.length === 1
      ? 'unverified-grid--count-1'
      : items.length === 2
        ? 'unverified-grid--count-2'
        : '';

  return (
    <section
      className="ivi-container unverified-section"
      aria-label="Частично подтверждённые варианты"
    >
      {noConfirmedItems && (
        <div className="unverified-banner" role="status">
          <AlertIcon />
          <span>
            Полностью подтверждённых вариантов по всем обязательным условиям нет. Ниже показаны
            близкие кандидаты с явным указанием пробела.
          </span>
        </div>
      )}

      <div className="ivi-section-heading">
        <h2 className="ivi-section-title">
          <span>Частично подтверждённые варианты</span>
          <ChevronRightIcon width={20} height={20} className="ivi-section-chevron" />
        </h2>
      </div>

      <div className={`unverified-grid ${gridCountClass}`.trim()}>
        {items.map((item) => (
          <UnverifiedCard key={itemKey(item)} item={item} />
        ))}
      </div>
    </section>
  );
}
