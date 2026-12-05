import type { UnverifiedItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatRating } from '../utils/format';
import { formatYears } from '../utils/years';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './UnverifiedCard.css';

export function UnverifiedCard({ item }: { item: UnverifiedItem }) {
  const { item: enrichedItem, requestMediaFallback } = useIviMedia(item, 'poster');

  const ratingText = formatRating(enrichedItem.ivi_rating);
  const metaParts = [
    CONTENT_TYPE_LABELS[enrichedItem.content_type],
    formatYears(enrichedItem.years),
    enrichedItem.origin_country.join(', '),
    ratingText ? `Иви ${ratingText}` : null,
  ].filter(Boolean);

  return (
    <article className="unverified-card">
      <div className="unverified-head">
        <div className="unverified-poster-wrap">
          <Poster item={enrichedItem} onImageError={requestMediaFallback} />
        </div>

        <div className="unverified-info">
          <h3 className="unverified-title">{enrichedItem.title}</h3>
          <p className="unverified-meta">{metaParts.join(' · ')}</p>

          <div className="unverified-missing-box">
            <div className="unverified-missing-label">Не удалось подтвердить</div>
            <ul className="unverified-missing-list">
              {enrichedItem.missing.map((gap, idx) => (
                <li key={`${idx}-${gap.slice(0, 12)}`}>{gap}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      <WhyFits reasons={enrichedItem.reasons} heading="Условия и источники" />
    </article>
  );
}
