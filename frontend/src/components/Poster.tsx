import { useState } from 'react';
import type { CatalogItem } from '../api/types';
import { CONTENT_TYPE_BADGE } from '../config/labels';
import { formatAge, formatRating } from '../utils/format';
import { FilmIcon } from './Icons';
import './Poster.css';

interface PosterProps {
  item: Pick<
    CatalogItem,
    'title' | 'poster' | 'content_type' | 'ivi_rating' | 'age_restriction'
  >;
  compact?: boolean;
}

export function Poster({ item, compact = false }: PosterProps) {
  const [imgFailed, setImgFailed] = useState(false);

  const showFallback = !item.poster || imgFailed;
  const ratingText = formatRating(item.ivi_rating);
  const ageText = formatAge(item.age_restriction);
  const badgeText = CONTENT_TYPE_BADGE[item.content_type];

  return (
    <div className={`poster-frame ${compact ? 'poster-frame--compact' : ''}`}>
      {!showFallback && item.poster ? (
        <img
          src={item.poster}
          alt={item.title}
          className="poster-img"
          loading="lazy"
          onError={() => setImgFailed(true)}
        />
      ) : (
        <div className="poster-fallback" aria-label={`Постер отсутствует: ${item.title}`}>
          <div />
          <div className="poster-fallback-center">
            {!compact && <span className="poster-fallback-logo">иви</span>}
            <FilmIcon className="poster-fallback-icon" />
          </div>
          {!compact && <span className="poster-fallback-title">{item.title}</span>}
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
