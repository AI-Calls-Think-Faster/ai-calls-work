import { useState, type ReactNode } from 'react';
import type { CatalogItem } from '../api/types';
import { formatYears } from '../utils/years';
import './Banner.css';

interface BannerProps {
  item: Pick<
    CatalogItem,
    'table' | 'id' | 'title' | 'banner_url' | 'shots' | 'poster' | 'years'
  >;
  compact?: boolean;
  children?: ReactNode;
  onImageError?: () => void;
}

const BANNER_TONES = [
  'banner-cover--crimson',
  'banner-cover--violet',
  'banner-cover--emerald',
  'banner-cover--slate',
  'banner-cover--indigo',
] as const;

export function Banner(props: BannerProps) {
  return <ItemBanner key={`${props.item.table}-${props.item.id}`} {...props} />;
}

function ItemBanner({ item, compact = false, children, onImageError }: BannerProps) {
  const [failedUrls, setFailedUrls] = useState<string[]>([]);
  const sources = [item.banner_url, ...(item.shots ?? []), item.poster];
  const activeSrc = sources.find((url) => url && !failedUrls.includes(url));

  const yearsText = item.years.length > 0 ? formatYears(item.years) : '';
  const toneClass = BANNER_TONES[Math.abs(item.id) % BANNER_TONES.length];

  return (
    <div className={`banner-frame ${compact ? 'banner-frame--compact' : ''}`}>
      {activeSrc ? (
        <img
          src={activeSrc}
          alt={item.title}
          className="banner-img"
          key={activeSrc}
          loading={compact ? 'lazy' : undefined}
          onError={() => {
            setFailedUrls((previous) => [...previous, activeSrc]);
            onImageError?.();
          }}
        />
      ) : (
        <div
          className={`banner-cover ${toneClass}`}
          aria-label={`Обложка: ${item.title}`}
        >
          <span className="banner-cover-title">{item.title}</span>
          {!compact && yearsText && (
            <span className="banner-cover-year">{yearsText}</span>
          )}
        </div>
      )}
      {children}
    </div>
  );
}
