import type { ResultItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import type { ItemDiff } from '../utils/diff';
import { formatAge, formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { DeltaBadge } from './DeltaBadge';
import { ExternalLinkIcon } from './Icons';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './TopCard.css';

interface TopCardProps {
  item: ResultItem;
  diff?: ItemDiff;
}

export function TopCard({ item, diff }: TopCardProps) {
  const yearsText = formatYears(item.years);
  const ratingText = formatRating(item.ivi_rating);
  const ageText = formatAge(item.age_restriction);
  const metaParts = [
    CONTENT_TYPE_LABELS[item.content_type],
    yearsText,
    item.origin_country.join(', '),
    item.genres.join(', '),
  ].filter(Boolean);

  return (
    <article className="top-card">
      <div className="top-card-head">
        <div className="top-card-poster-wrap">
          <Poster item={item} />
        </div>

        <div className="top-card-info">
          <div className="top-card-rank-row">
            <span className="top-card-rank" aria-label={`Позиция ${item.rank}`}>
              #{item.rank}
            </span>
            <DeltaBadge diff={diff} />
          </div>

          <h3 className="top-card-title">{item.title}</h3>
          <p className="top-card-meta">{metaParts.join(' · ')}</p>

          <div className="top-card-rating-row">
            {ratingText && (
              <span className="top-card-rating">Рейтинг Иви {ratingText}</span>
            )}
            {ageText && <span className="top-card-age">{ageText}</span>}
          </div>

          {item.synopsis && <p className="top-card-synopsis">{item.synopsis}</p>}

          {item.ivi_url && (
            <a
              href={item.ivi_url}
              target="_blank"
              rel="noopener noreferrer"
              className="top-card-watch-btn"
            >
              <span>Смотреть на Иви</span>
              <ExternalLinkIcon />
            </a>
          )}
        </div>
      </div>

      <WhyFits reasons={item.reasons} />
    </article>
  );
}
