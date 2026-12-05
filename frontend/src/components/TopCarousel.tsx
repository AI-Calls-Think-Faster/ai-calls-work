import { useEffect, useState } from 'react';
import type { ResultItem } from '../api/types';
import { useIviMedia } from '../hooks/useIviMedia';
import { itemKey } from '../utils/keys';
import { formatYears } from '../utils/years';
import { Banner } from './Banner';
import { ChevronLeftIcon, ChevronRightIcon } from './Icons';
import { TopCard } from './TopCard';
import './TopCarousel.css';

interface TopCarouselProps {
  items: ResultItem[];
}

function SidePreviewCard({
  item,
  side,
  onSelect,
}: {
  item: ResultItem;
  side: 'left' | 'right';
  onSelect: () => void;
}) {
  const { item: enrichedItem } = useIviMedia(item, 'banner');
  const yearsText = formatYears(enrichedItem.years);

  return (
    <button
      type="button"
      className={`top-carousel-preview top-carousel-preview--${side}`}
      onClick={onSelect}
      aria-label={`Показать ${enrichedItem.title}`}
    >
      <div className="top-carousel-preview-banner">
        <Banner item={enrichedItem} hideFallbackLabel>
          <span className="top-carousel-preview-rank">#{enrichedItem.rank}</span>
        </Banner>
      </div>
      <div className="top-carousel-preview-meta">
        <div className="top-carousel-preview-title">{enrichedItem.title}</div>
        {yearsText && (
          <div className="top-carousel-preview-year">{yearsText}</div>
        )}
      </div>
    </button>
  );
}

function SideGhostCard({ side }: { side: 'left' | 'right' }) {
  return (
    <div
      className={`top-carousel-ghost top-carousel-ghost--${side}`}
      aria-hidden="true"
    />
  );
}

export function TopCarousel({ items }: TopCarouselProps) {
  const [activeIndex, setActiveIndex] = useState(0);
  const signature = items.map(itemKey).join(',');

  useEffect(() => {
    setActiveIndex(0);
  }, [signature]);

  if (items.length === 0) {
    return null;
  }

  const count = items.length;
  const currentIndex = activeIndex % count;
  const activeItem = items[currentIndex];
  const hasMultiple = count > 1;

  const goPrev = () => {
    setActiveIndex((prev) => (prev - 1 + count) % count);
  };

  const goNext = () => {
    setActiveIndex((prev) => (prev + 1) % count);
  };

  let leftItem: ResultItem | null = null;
  let rightItem: ResultItem | null = null;

  if (count >= 3) {
    leftItem = items[(currentIndex - 1 + count) % count];
    rightItem = items[(currentIndex + 1) % count];
  } else if (count === 2) {
    leftItem = currentIndex === 1 ? items[0] : null;
    rightItem = currentIndex === 0 ? items[1] : null;
  }

  return (
    <div className="top-carousel">
      <div className="top-carousel-stage">
        <div className="top-carousel-side top-carousel-side--left">
          {leftItem ? (
            <SidePreviewCard item={leftItem} side="left" onSelect={goPrev} />
          ) : (
            <SideGhostCard side="left" />
          )}
        </div>

        <div className="top-carousel-center">
          {hasMultiple && (
            <button
              type="button"
              className="top-carousel-arrow top-carousel-arrow--prev"
              onClick={goPrev}
              aria-label="Предыдущий вариант"
            >
              <ChevronLeftIcon />
            </button>
          )}

          <TopCard key={itemKey(activeItem)} item={activeItem} />

          {hasMultiple && (
            <button
              type="button"
              className="top-carousel-arrow top-carousel-arrow--next"
              onClick={goNext}
              aria-label="Следующий вариант"
            >
              <ChevronRightIcon />
            </button>
          )}
        </div>

        <div className="top-carousel-side top-carousel-side--right">
          {rightItem ? (
            <SidePreviewCard item={rightItem} side="right" onSelect={goNext} />
          ) : (
            <SideGhostCard side="right" />
          )}
        </div>
      </div>

      {hasMultiple && (
        <div className="top-carousel-dots" role="tablist" aria-label="Выбор фильма">
          {items.map((item, idx) => (
            <button
              key={itemKey(item)}
              type="button"
              role="tab"
              aria-selected={idx === currentIndex}
              aria-label={`Показать #${item.rank} ${item.title}`}
              className={`top-carousel-dot ${
                idx === currentIndex ? 'top-carousel-dot--active' : ''
              }`}
              onClick={() => setActiveIndex(idx)}
            />
          ))}
        </div>
      )}
    </div>
  );
}
