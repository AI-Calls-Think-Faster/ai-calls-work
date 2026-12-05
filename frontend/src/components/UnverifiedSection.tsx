import type { UnverifiedItem } from '../api/types';
import { CONTENT_TYPE_LABELS } from '../config/labels';
import { useIviMedia } from '../hooks/useIviMedia';
import { formatRating } from '../utils/format';
import { itemKey } from '../utils/keys';
import { formatYears } from '../utils/years';
import { AlertIcon, ChevronRightIcon } from './Icons';
import { Poster } from './Poster';
import { WhyFits } from './WhyFits';
import './UnverifiedSection.css';

interface UnverifiedSectionProps {
  items: UnverifiedItem[];
  noConfirmedItems: boolean;
}

function UnverifiedCard({ item }: { item: UnverifiedItem }) {
  const { item: enrichedItem, requestPosterFallback } = useIviMedia(item, 'poster');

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
          <Poster item={enrichedItem} onImageError={requestPosterFallback} />
        </div>

        <div className="unverified-info">
          <h3 className="unverified-title">{enrichedItem.title}</h3>
          <p className="unverified-meta">{metaParts.join(' · ')}</p>

          <div className="unverified-missing-box">
            <div className="unverified-missing-label">Чего не хватило</div>
            <ul className="unverified-missing-list">
              {enrichedItem.missing.map((gap, idx) => (
                <li key={`${idx}-${gap.slice(0, 12)}`}>{gap}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      <WhyFits reasons={enrichedItem.reasons} heading="Что подтверждено" />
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
        <span className="ivi-section-count">{items.length}</span>
      </div>

      <div className="unverified-grid">
        {items.map((item) => (
          <UnverifiedCard key={itemKey(item)} item={item} />
        ))}
      </div>
    </section>
  );
}
