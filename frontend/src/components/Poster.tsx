import { useState } from 'react';
import type { CatalogItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import './Poster.css';

interface PosterProps {
  item: Pick<
    CatalogItem,
    'id' | 'title' | 'poster' | 'shots' | 'banner_url' | 'content_type' | 'ivi_rating' | 'age_restriction' | 'years'
  >;
  compact?: boolean;
  onImageError?: () => void;
}

const COVER_TONES = [
  'poster-cover--crimson',
  'poster-cover--violet',
  'poster-cover--emerald',
  'poster-cover--slate',
  'poster-cover--indigo',
] as const;

export function Poster({ item, compact = false, onImageError }: PosterProps) {
  const [failedUrls, setFailedUrls] = useState<string[]>([]);
  const sources = [item.poster, item.banner_url, ...(item.shots ?? [])];
  const activeSrc = sources.find((url) => url && !failedUrls.includes(url));
  const ratingText = formatRating(item.ivi_rating);
  const ageText = formatAge(item.age_restriction);
  const badgeText = CONTENT_TYPE_BADGE[item.content_type];
  const yearsText = item.years.length > 0 ? formatYears(item.years) : '';
  const toneClass = COVER_TONES[Math.abs(item.id) % COVER_TONES.length];

  return (
    <div className={`poster-frame ${compact ? 'poster-frame--compact' : ''}`}>
      {activeSrc ? (
        <img
          key={activeSrc}
          src={activeSrc}
          alt={item.title}
          className="poster-img"
          loading="lazy"
          onError={() => {
            setFailedUrls((previous) => [...previous, activeSrc]);
            onImageError?.();
          }}
        />
      ) : (
        <div
          className={`poster-cover ${toneClass}`}
          aria-label={`Обложка: ${item.title}`}
        >
          <span className="poster-cover-title">{item.title}</span>
          {!compact && yearsText && (
            <span className="poster-cover-year">{yearsText}</span>
          )}
        </div>
      )}

      {!compact && (
        <>
          <span
            className={`poster-type-badge ${
              item.content_type === 'series'
                ? 'poster-type-badge--series'
                : 'poster-type-badge--film'
            }`}
          >
            {badgeText}
          </span>

          <div className="poster-bottom-scrim" />

          {ratingText && <span className="poster-rating-pill">{ratingText}</span>}
          {ageText && <span className="poster-age-badge">{ageText}</span>}
        </>
      )}
    </div>
  );
}
