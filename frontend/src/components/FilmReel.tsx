import { useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import type { CandidateCard, Modality, SearchProgress, SearchResponse } from '../api/types';
import { useNow } from '../hooks/useNow';
import { useReducedMotion } from '../hooks/useReducedMotion';
import { formatCount } from '../utils/format';
import { itemKey } from '../utils/keys';
import { currentStageLabel } from './PipelineToggle';
import { Poster } from './Poster';
import './FilmReel.css';

/** Кадр ленты: черновик быстрой модели → на проверке → совпал / частично / вырезан. */
type FrameState = 'draft' | 'checking' | 'verified' | 'partial' | 'cut';

interface Frame {
  key: string;
  card: CandidateCard;
  state: FrameState;
  /** Только что вклеен — короткая вспышка. */
  fresh: boolean;
}

interface FilmReelProps {
  modality: Modality;
  progress: SearchProgress;
  startedAt: number | null;
  /** Пришёл ответ — финал: совпавшие подсвечены, остальные вырезаны. */
  result: SearchResponse | null;
}

/** Сколько длится вырезка кадра (CSS: падение + смыкание ленты). */
const CUT_MS = 1100;
/** Скорость ленты, px/мс. Шаг кадра 140 px — кадр проходит за ~3,5 с. */
const SPEED = 0.04;
const LEADER = [8, 7, 6, 5, 4, 3];
const FRAME_TAG: Record<FrameState, string> = {
  draft: 'черновой отбор',
  checking: 'проверяем описание',
  verified: 'совпало',
  partial: 'частично',
  cut: 'вырезано',
};

function mergeFrames(prev: Frame[], cards: CandidateCard[], state: FrameState): Frame[] {
  const incoming = new Map(cards.map((card) => [itemKey(card), card]));
  const kept = prev.map((frame): Frame => {
    if (frame.state === 'cut') return frame;
    const card = incoming.get(frame.key);
    return card ? { ...frame, card, state, fresh: false } : { ...frame, state: 'cut', fresh: false };
  });
  const known = new Set(prev.map((frame) => frame.key));
  const added = cards
    .filter((card) => !known.has(itemKey(card)))
    .map((card): Frame => ({ key: itemKey(card), card, state, fresh: prev.length > 0 }));
  return [...kept, ...added];
}

function finaleFrames(prev: Frame[], result: SearchResponse): Frame[] {
  const verified = new Set(result.items.map(itemKey));
  const partial = new Set(result.unverified_items.map(itemKey));
  const frames = prev.map((frame): Frame => {
    if (frame.state === 'cut') return frame;
    const state: FrameState = verified.has(frame.key)
      ? 'verified'
      : partial.has(frame.key)
        ? 'partial'
        : 'cut';
    return { ...frame, state, fresh: false };
  });
  // Выдача — правда: найденное мимо ленты тоже вклеиваем.
  const known = new Set(prev.map((frame) => frame.key));
  for (const item of [...result.items, ...result.unverified_items]) {
    const key = itemKey(item);
    if (known.has(key)) continue;
    frames.push({ key, card: item, state: verified.has(key) ? 'verified' : 'partial', fresh: true });
  }
  return frames;
}

/**
 * Экран ожидания — живые кандидаты этого запроса на киноленте. Плёнка крутится с бобины
 * по кругу; черновик быстрой модели (~1 с) сменяется отбором основной, лишние кадры
 * вырезаются и выпадают, на ответе совпавшие подсвечиваются.
 */
export function FilmReel({ modality, progress, startedAt, result }: FilmReelProps) {
  const reduced = useReducedMotion();
  const [frames, setFrames] = useState<Frame[]>([]);
  const trackRef = useRef<HTMLDivElement>(null);
  const speedRef = useRef(1);

  const retrievalCards = progress.retrieval?.candidates;
  const previewCards = progress.preview?.candidates;

  useEffect(() => {
    if (result) return;
    if (retrievalCards) setFrames((prev) => mergeFrames(prev, retrievalCards, 'checking'));
    else if (previewCards) setFrames((prev) => mergeFrames(prev, previewCards, 'draft'));
  }, [previewCards, retrievalCards, result]);

  useEffect(() => {
    if (result) setFrames((prev) => finaleFrames(prev, result));
  }, [result]);

  // Вырезанные кадры уходят из ленты, когда доиграла анимация.
  const hasCut = frames.some((frame) => frame.state === 'cut');
  useEffect(() => {
    if (!hasCut) return undefined;
    const timer = window.setTimeout(
      () => setFrames((prev) => prev.filter((frame) => frame.state !== 'cut')),
      reduced ? 300 : CUT_MS,
    );
    return () => window.clearTimeout(timer);
  }, [hasCut, reduced]);

  // На финале плёнка притормаживает.
  useEffect(() => {
    speedRef.current = result ? 0.25 : 1;
  }, [result]);

  // Лента крутится по кругу: несколько копий набора, сдвиг по модулю ширины набора.
  useEffect(() => {
    if (reduced) return undefined;
    let offset = 0;
    let last = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const track = trackRef.current;
      const set = track?.firstElementChild as HTMLElement | null;
      if (track && set) {
        const width = Math.max(1, set.offsetWidth);
        offset = (offset + (now - last) * SPEED * speedRef.current) % width;
        track.style.transform = `translate3d(${offset - width}px, 0, 0)`;
      }
      last = now;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [reduced]);

  const now = useNow(!result && startedAt !== null, 1000);
  const seconds = startedAt !== null ? Math.max(0, Math.floor((now - startedAt) / 1000)) : 0;

  const live = frames.filter((frame) => frame.state !== 'cut');
  const verifiedCount = live.filter((frame) => frame.state === 'verified').length;
  const partialCount = live.filter((frame) => frame.state === 'partial').length;
  const checking = live.some((frame) => frame.state === 'checking');

  let note: string;
  if (result) {
    note =
      verifiedCount > 0
        ? `Совпало: ${formatCount(verifiedCount)}${partialCount ? `, частично: ${formatCount(partialCount)}` : ''}. Остальное вырезано.`
        : partialCount > 0
          ? `Полных совпадений нет, частично: ${formatCount(partialCount)}.`
          : 'Ничего не совпало — плёнка пуста.';
  } else if (frames.length === 0) {
    note =
      modality === 'text'
        ? 'Заряжаем плёнку: кандидаты появятся, как только модель разберёт запрос.'
        : 'Заряжаем плёнку: сначала разбираем медиа, потом подберём кандидатов.';
  } else if (checking) {
    note = 'Сверяем описания Иви с условиями запроса: лишнее вырежем, совпавшее останется.';
  } else {
    note = 'Черновой отбор быстрой модели — основная ещё разбирает запрос, состав уточнится.';
  }

  const shown = reduced ? 1 : Math.max(2, Math.ceil(1700 / (Math.max(1, frames.length) * 140)) + 1);
  const copies = useMemo(() => Array.from({ length: shown }, (_, index) => index), [shown]);

  return (
    <section
      className={`ivi-container film-reel ${result ? 'film-reel--finale' : ''} ${reduced ? 'film-reel--static' : ''}`}
      aria-label="Кандидаты по запросу"
      aria-busy={!result}
    >
      <div className="film-reel-head">
        <h2 className="film-reel-title">Кандидаты по запросу</h2>
        <span className="film-reel-status" aria-live="polite">
          {!result && <span className="film-reel-dot" aria-hidden="true" />}
          {result ? 'готово' : `${currentStageLabel(progress, modality)} · ${seconds} с`}
        </span>
      </div>

      <div className="film-reel-machine">
        <Spool className="film-reel-spool film-reel-spool--supply" />
        <div className="film-reel-window">
          <div className="film-reel-track" ref={trackRef}>
            {copies.map((copy) => (
              <div className="film-reel-set" key={copy} aria-hidden={copy > 0}>
                {frames.length === 0
                  ? LEADER.map((digit) => <LeaderFrame key={digit} digit={digit} />)
                  : frames.map((frame, index) => (
                      <FrameView key={frame.key} frame={frame} index={index} />
                    ))}
              </div>
            ))}
          </div>
        </div>
        <Spool className="film-reel-spool film-reel-spool--takeup" />
      </div>

      <p className="film-reel-note">{note}</p>
    </section>
  );
}

function FrameView({ frame, index }: { frame: Frame; index: number }) {
  const { card, state } = frame;
  const style = { '--drop-rot': `${index % 2 ? -14 : 12}deg` } as CSSProperties;
  return (
    <div
      className={`film-reel-frame film-reel-frame--${state} ${frame.fresh ? 'film-reel-frame--fresh' : ''}`}
      style={style}
    >
      {state === 'cut' && (
        <>
          <span className="film-reel-cut film-reel-cut--left" aria-hidden="true">
            <span className="film-reel-scissors">✂</span>
          </span>
          <span className="film-reel-cut film-reel-cut--right" aria-hidden="true" />
        </>
      )}
      <div className="film-reel-frame-inner">
        <div className="film-reel-picture">
          <Poster
            compact
            item={{
              id: card.id,
              title: card.title,
              poster: card.poster,
              years: card.years,
              content_type: card.content_type ?? 'film',
              ivi_rating: card.ivi_rating ?? null,
              age_restriction: card.age_restriction ?? null,
            }}
          />
        </div>
        <div className="film-reel-caption">
          <span className="film-reel-name" title={card.title}>
            {card.title}
          </span>
          <span className="film-reel-tag">{FRAME_TAG[state]}</span>
        </div>
      </div>
    </div>
  );
}

function LeaderFrame({ digit }: { digit: number }) {
  return (
    <div className="film-reel-frame film-reel-frame--leader">
      <div className="film-reel-frame-inner">
        <div className="film-reel-picture film-reel-leader">
          <span className="film-reel-leader-sweep" aria-hidden="true" />
          <span className="film-reel-leader-digit">{digit}</span>
        </div>
        <div className="film-reel-caption">
          <span className="film-reel-name">&nbsp;</span>
          <span className="film-reel-tag">ракорд</span>
        </div>
      </div>
    </div>
  );
}

/** Бобина: обод, намотанная плёнка, спицы-окна и втулка. Крутится CSS-анимацией. */
function Spool({ className }: { className: string }) {
  return (
    <svg className={className} viewBox="0 0 100 100" aria-hidden="true">
      <circle cx="50" cy="50" r="47" className="film-reel-spool-film" />
      <circle cx="50" cy="50" r="47" className="film-reel-spool-rim" />
      {[0, 60, 120, 180, 240, 300].map((angle) => (
        <circle
          key={angle}
          cx={50 + 27 * Math.cos((angle * Math.PI) / 180)}
          cy={50 + 27 * Math.sin((angle * Math.PI) / 180)}
          r="10"
          className="film-reel-spool-hole"
        />
      ))}
      <circle cx="50" cy="50" r="9" className="film-reel-spool-hub" />
      <circle cx="50" cy="50" r="3.5" className="film-reel-spool-hole" />
    </svg>
  );
}
