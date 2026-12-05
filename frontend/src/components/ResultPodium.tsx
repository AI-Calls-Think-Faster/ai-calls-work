import { useLayoutEffect, useRef, useState } from 'react';
import type { Intent, ResultItem, UnverifiedItem } from '../api/types';
import { itemKey } from '../utils/keys';
import { AlertIcon, ChevronRightIcon } from './Icons';
import { PosterCard } from './PosterCard';
import { TopCard } from './TopCard';
import { UnverifiedCard } from './UnverifiedCard';
import './ResultPodium.css';

interface ResultPodiumProps {
  intent: Intent;
  best?: ResultItem;
  others: ResultItem[];
  partial: UnverifiedItem[];
}

type Layout = 'wide' | 'pair' | 'single';

interface AlternativeProps {
  item: ResultItem | UnverifiedItem;
  position: 'first' | 'second';
}

function Alternative({ item, position }: AlternativeProps) {
  const partial = 'missing' in item;
  return (
    <div className={`podium-alternative podium-${position}`}>
      <h2 className="podium-caption">{partial ? 'Частичное совпадение' : 'Ещё по запросу'}</h2>
      {partial ? <UnverifiedCard item={item} /> : <PosterCard item={item} />}
    </div>
  );
}

export function ResultPodium({ intent, best, others, partial }: ResultPodiumProps) {
  const stage = useRef<HTMLDivElement>(null);
  const [layout, setLayout] = useState<Layout>('single');
  const [offset, setOffset] = useState(0);

  useLayoutEffect(() => {
    const element = stage.current;
    if (!element) return;
    const updateLayout = () => {
      const width = element.clientWidth;
      setLayout(width >= 980 ? 'wide' : width >= 680 ? 'pair' : 'single');
    };
    updateLayout();
    const observer = new ResizeObserver(updateLayout);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const alternatives = [...others, ...partial];
  const single = layout === 'single';
  const bestHasPage = Boolean(best) && single;
  const pageSize = layout === 'wide' || (!best && !single) ? 2 : 1;
  const count = alternatives.length + (bestHasPage ? 1 : 0);
  const pages = Math.max(1, Math.ceil(count / pageSize));
  const page = Math.min(Math.floor(offset / pageSize), pages - 1);
  const start = page * pageSize;
  const showBest = best && (!single || page === 0);
  // On narrow screens the first page belongs to the best match.
  const firstAlternative = bestHasPage ? page - 1 : start;
  const visible = firstAlternative < 0
    ? []
    : alternatives.slice(firstAlternative, firstAlternative + pageSize);

  const stageLayout = !best ? 'partial' : alternatives.length === 0 ? 'solo' : layout;

  let heading = 'Лучшее совпадение';
  if (intent === 'identify' && stageLayout === 'solo') {
    heading = best?.content_type === 'series' ? 'Найденный сериал' : 'Найденный фильм';
  }

  return (
    <section className="ivi-container result-podium" aria-label="Результаты поиска">
      {!best && (
        <div className="unverified-banner" role="status">
          <AlertIcon />
          <span>В каталоге не нашлось вариантов, для которых подтверждены все условия.</span>
        </div>
      )}
      <div ref={stage} className={`podium-stage podium-stage--${stageLayout}`}>
        {showBest && (
          <div className="podium-best">
            <h2 className="podium-heading">{heading}</h2>
            <TopCard item={best} />
          </div>
        )}
        {visible.map((item, index) => (
          <Alternative key={itemKey(item)} item={item} position={index === 0 ? 'first' : 'second'} />
        ))}
      </div>
      {pages > 1 && (
        <nav className="podium-pager" aria-label="Переключение вариантов">
          <button
            type="button"
            aria-label="Предыдущие варианты"
            disabled={page === 0}
            onClick={() => setOffset(start - pageSize)}
          >
            <ChevronRightIcon width={18} height={18} />
          </button>
          <span aria-live="polite" aria-atomic="true">{page + 1} из {pages}</span>
          <button
            type="button"
            aria-label="Следующие варианты"
            disabled={page + 1 === pages}
            onClick={() => setOffset(start + pageSize)}
          >
            <ChevronRightIcon width={18} height={18} />
          </button>
        </nav>
      )}
    </section>
  );
}
