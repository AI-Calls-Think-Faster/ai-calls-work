import { useEffect, useState, type ReactNode } from 'react';
import type { CatalogItem } from '../api/types';
import { formatYears } from '../utils/years';
import './Banner.css';

interface BannerProps {
  item: Pick<
    CatalogItem,
    'id' | 'title' | 'banner_url' | 'poster' | 'years'
  >;
  compact?: boolean;
  hideFallbackLabel?: boolean;
  children?: ReactNode;
}

const BANNER_TONES = [
  'banner-cover--crimson',
  'banner-cover--violet',
  'banner-cover--emerald',
  'banner-cover--slate',
  'banner-cover--indigo',
] as const;

export function Banner({
  item,
  compact = false,
  hideFallbackLabel = false,
  children,
}: BannerProps) {
  const [bannerFailed, setBannerFailed] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);

  useEffect(() => {
    setBannerFailed(false);
    setPosterFailed(false);
  }, [item.banner_url, item.poster]);

  const activeSrc =
    item.banner_url && !bannerFailed
      ? item.banner_url
      : item.poster && !posterFailed
        ? item.poster
        : null;

  const isBannerSrc = Boolean(item.banner_url && !bannerFailed);
  const yearsText = item.years.length > 0 ? formatYears(item.years) : '';
  const toneClass = BANNER_TONES[Math.abs(item.id) % BANNER_TONES.length];

  return (
    <div className={`banner-frame ${compact ? 'banner-frame--compact' : ''}`}>
      {activeSrc ? (
        <img
          src={activeSrc}
          alt={item.title}
          className="banner-img"
          loading="lazy"
          onError={() => {
            if (isBannerSrc) {
              setBannerFailed(true);
            } else {
              setPosterFailed(true);
            }
          }}
        />
      ) : (
        <div
          className={`banner-cover ${toneClass}`}
          aria-label={`Обложка: ${item.title}`}
        >
          {!hideFallbackLabel && (
            <>
              <span className="banner-cover-title">{item.title}</span>
              {!compact && yearsText && (
                <span className="banner-cover-year">{yearsText}</span>
              )}
            </>
          )}
        </div>
      )}
      {children}
    </div>
  );
}
