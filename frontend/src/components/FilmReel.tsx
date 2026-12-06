import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import type { CandidateCard, Modality, SearchProgress, SearchResponse } from '../api/types';
import { useNow } from '../hooks/useNow';
import { useReducedMotion } from '../hooks/useReducedMotion';
import { formatCount } from '../utils/format';
import { itemKey } from '../utils/keys';
import { asksNarrowing } from '../utils/narrowing';
import { currentStageLabel } from './PipelineToggle';
import { Poster } from './Poster';
import './FilmReel.css';

/**
 * Кадр ленты: ракорд → черновик быстрой модели → на проверке → совпал / частично / вырезан.
 * Ракорд — тоже кадры: когда приходят кандидаты (или сразу ответ), его вырезают, как лишнее.
 * pool — кандидат пула сужения: ждёт ответа на вопрос, лишних вырежет следующий шаг.
 */
type FrameState = 'leader' | 'draft' | 'checking' | 'pool' | 'verified' | 'partial' | 'cut';

interface Frame {
  key: string;
  card: CandidateCard | null;
  /** Цифра обратного отсчёта у кадра ракорда. */
  digit?: number;
  state: FrameState;
  /** Только что вклеен — короткая вспышка. */
  fresh: boolean;
}

/**
 * live — идёт поиск; asking — пришёл вопрос сужения: плёнка встаёт с кадрами пула, ответ
 * продолжит её с того же места; finale — пришёл ответ: лишнее вырезается, плёнка тормозит;
 * settling — плёнка доматывается и встаёт; settled — лента стала выдачей, кадры кликабельны.
 */
type Phase = 'live' | 'asking' | 'finale' | 'settling' | 'settled';

interface FilmReelProps {
  modality: Modality;
  progress: SearchProgress;
  startedAt: number | null;
  /** Ответ поиска. Пришёл во время поиска — отыгрываем финал; был сразу — лента уже стоит. */
  result: SearchResponse | null;
  selectedKey: string | null;
  onSelect: (key: string) => void;
  /** Клик по кадру во время поиска: узнали тайтл, не дожидаясь конца проверки. */
  onPeek: (card: CandidateCard) => void;
  /** Плашка кадра открыта во время поиска: плёнка плавно встаёт, чтобы кадр не уехал. */
  paused: boolean;
  /** Лента встала и стала выдачей. */
  onSettled: () => void;
}

/** Сколько длится вырезка кадра (CSS: падение + смыкание ленты). */
const CUT_MS = 1100;
/** Сколько после ответа плёнка ещё идёт медленно, чтобы было видно, что совпало. */
const FINALE_HOLD_MS = 1300;
/** Скорость ленты, px/мс. Шаг кадра 140 px — кадр проходит за ~3,5 с. */
const SPEED = 0.04;
const FINALE_SPEED = 0.3;
const LEADER = [8, 7, 6, 5, 4, 3];
const FRAME_TAG: Record<FrameState, string> = {
  leader: 'ракорд',
  draft: 'черновой отбор',
  checking: 'проверяем описание',
  pool: 'в пуле',
  verified: 'совпало',
  partial: 'частично',
  cut: 'вырезано',
};

function leaderFrames(): Frame[] {
  return LEADER.map((digit) => ({ key: `leader-${digit}`, card: null, digit, state: 'leader', fresh: false }));
}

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
    .map((card): Frame => ({ key: itemKey(card), card, state, fresh: true }));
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

/** Лента-выдача: совпавшие по рангу, за ними частичные. */
function resultFrames(result: SearchResponse): Frame[] {
  return [
    ...result.items.map((item): Frame => ({ key: itemKey(item), card: item, state: 'verified', fresh: false })),
    ...result.unverified_items.map((item): Frame => ({ key: itemKey(item), card: item, state: 'partial', fresh: false })),
  ];
}

/** Эрмитов сплайн: из x0 со скоростью v0 в x1 с нулевой скоростью за время T — без рывка. */
function hermite(t: number, x0: number, x1: number, v0: number, T: number): number {
  const t2 = t * t;
  const t3 = t2 * t;
  return (2 * t3 - 3 * t2 + 1) * x0 + (t3 - 2 * t2 + t) * T * v0 + (-2 * t3 + 3 * t2) * x1;
}

interface SettlePlan {
  start: number;
  x0: number;
  x1: number;
  v0: number;
  T: number;
}

/**
 * Кинолента с живыми кандидатами — и экран ожидания, и выдача. Плёнка крутится с бобины
 * по кругу; черновик быстрой модели (~1 с) сменяется отбором основной, лишние кадры
 * вырезаются и выпадают. На ответе плёнка тормозит, доматывается и встаёт: совпавшие
 * по рангу, за ними частичные, кадр открывает карточку с объяснением.
 */
export function FilmReel({
  modality,
  progress,
  startedAt,
  result,
  selectedKey,
  onSelect,
  onPeek,
  paused,
  onSettled,
}: FilmReelProps) {
  const reduced = useReducedMotion();
  // Ответ был до монтирования (диалог из истории) — сразу выдача, без отыгрыша.
  const [phase, setPhase] = useState<Phase>(() => (result ? 'settled' : 'live'));
  const [frames, setFrames] = useState<Frame[]>(() => (result ? resultFrames(result) : leaderFrames()));
  const windowRef = useRef<HTMLDivElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);
  const supplyRef = useRef<SVGSVGElement>(null);
  const takeupRef = useRef<SVGSVGElement>(null);
  const phaseRef = useRef(phase);
  const pausedRef = useRef(paused);
  const finaleAtRef = useRef(0);
  /** Где стояли кадры перед раскладкой по рангу — для плавной перестановки (FLIP). */
  const flipRef = useRef<Map<string, number> | null>(null);
  const settledNotified = useRef(false);

  /** Цикл плёнки создан до ответа — ответ читает отсюда, а не из своего замыкания. */
  const resultRef = useRef(result);

  useEffect(() => {
    phaseRef.current = phase;
  }, [phase]);

  useEffect(() => {
    resultRef.current = result;
  }, [result]);

  useEffect(() => {
    pausedRef.current = paused;
  }, [paused]);

  const retrievalCards = progress.retrieval?.candidates;
  const previewCards = progress.preview?.candidates;
  // Вопрос сужения читает кандидатов шага отсюда: эффект обновлён раньше эффекта ответа.
  const retrievalCardsRef = useRef(retrievalCards);
  useEffect(() => {
    retrievalCardsRef.current = retrievalCards;
  }, [retrievalCards]);

  // Ответили на вопрос сужения — следующий шаг идёт на этой же плёнке, с теми же кадрами.
  useEffect(() => {
    if (phase === 'asking' && !result) setPhase('live');
  }, [phase, result]);

  useEffect(() => {
    if (phase !== 'live') return;
    if (retrievalCards) setFrames((prev) => mergeFrames(prev, retrievalCards, 'checking'));
    else if (previewCards) setFrames((prev) => mergeFrames(prev, previewCards, 'draft'));
  }, [previewCards, retrievalCards, phase]);

  // Пришёл ответ: финал. Без анимаций — сразу выдача. Вопрос сужения — не финал: плёнка
  // встаёт с кадрами пула (кандидаты отбора этого шага), остальное вырезается.
  useEffect(() => {
    if (!result || (phaseRef.current !== 'live' && phaseRef.current !== 'asking')) return;
    if (asksNarrowing(result)) {
      setFrames((prev) =>
        retrievalCardsRef.current
          ? mergeFrames(prev, retrievalCardsRef.current, 'pool')
          : prev.map((frame): Frame => ({ ...frame, state: frame.card ? 'pool' : 'cut', fresh: false })),
      );
      setPhase('asking');
      return;
    }
    if (reduced) {
      setFrames(resultFrames(result));
      setPhase('settled');
      return;
    }
    finaleAtRef.current = performance.now();
    setFrames((prev) => finaleFrames(prev, result));
    setPhase('finale');
  }, [result, reduced]);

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

  // Вырезали лишнее и дали посмотреть — плёнку пора останавливать.
  useEffect(() => {
    if (phase !== 'finale' || hasCut) return undefined;
    const wait = Math.max(0, FINALE_HOLD_MS - (performance.now() - finaleAtRef.current));
    const timer = window.setTimeout(() => setPhase('settling'), wait);
    return () => window.clearTimeout(timer);
  }, [phase, hasCut]);

  // Лента крутится по кругу: несколько копий набора, сдвиг по модулю ширины набора.
  // На финале скорость плавно падает, затем плёнка доматывается так, что одна из копий
  // встаёт ровно туда, где будет стоять выдача, — и подмена копий на выдачу незаметна.
  useEffect(() => {
    if (reduced || phase === 'settled') return undefined;
    let offset = 0;
    let x = 0;
    let speed = 1;
    /** Сколько плёнки прошло — по нему крутятся бобины: тормозят и встают вместе с лентой. */
    let travelled = 0;
    const turnSpools = (distance: number) => {
      supplyRef.current?.style.setProperty('transform', `rotate(${distance * 2.2}deg)`);
      takeupRef.current?.style.setProperty('transform', `rotate(${distance * 2.8}deg)`);
    };
    let plan: SettlePlan | null = null;
    let last = performance.now();
    let raf = 0;

    const finish = () => {
      const track = trackRef.current;
      const main = track?.querySelector<HTMLElement>('.film-reel-set--main');
      flipRef.current = new Map(
        Array.from(main?.querySelectorAll<HTMLElement>('[data-key]') ?? []).map((el) => [
          el.dataset.key ?? '',
          el.getBoundingClientRect().left,
        ]),
      );
      const answer = resultRef.current;
      if (answer) setFrames(resultFrames(answer));
      setPhase('settled');
    };

    const tick = (now: number) => {
      const dt = Math.min(64, now - last);
      last = now;
      const track = trackRef.current;
      const win = windowRef.current;
      const set = track?.firstElementChild as HTMLElement | null;
      if (!track || !win || !set) {
        raf = requestAnimationFrame(tick);
        return;
      }
      const width = Math.max(1, set.offsetWidth);

      if (phaseRef.current === 'settling') {
        if (!plan) {
          plan = planSettle(track, win, width, x, SPEED * speed, now);
          if (!plan) {
            finish();
            return;
          }
        }
        const t = Math.min(1, (now - plan.start) / plan.T);
        const pos = hermite(t, plan.x0, plan.x1, plan.v0, plan.T);
        track.style.transform = `translate3d(${pos}px, 0, 0)`;
        turnSpools(travelled + pos - plan.x0);
        if (t >= 1) {
          finish();
          return;
        }
      } else {
        const target =
          phaseRef.current === 'finale'
            ? FINALE_SPEED
            : pausedRef.current || phaseRef.current === 'asking'
              ? 0
              : 1;
        speed += (target - speed) * Math.min(1, dt / 450);
        const step = dt * SPEED * speed;
        offset = (offset + step) % width;
        travelled += step;
        x = offset - width;
        track.style.transform = `translate3d(${x}px, 0, 0)`;
        turnSpools(travelled);
      }
      raf = requestAnimationFrame(tick);
    };

    /** Куда доматывать: ближайшая копия набора встаёт на место выдачи. */
    const planSettle = (
      track: HTMLElement,
      win: HTMLElement,
      width: number,
      x0: number,
      v0: number,
      now: number,
    ): SettlePlan | null => {
      const sets = Array.from(track.children) as HTMLElement[];
      if (sets.length === 0 || !sets[0].querySelector('[data-key]')) return null;
      // Тот же отступ, что у выдачи в CSS (--reel-pad): конец ленты выходит из-под бобины.
      const spool = supplyRef.current?.getBoundingClientRect().width ?? 0;
      const pad = spool * 0.42 + 10;
      const winW = win.clientWidth;
      const target = width + 2 * pad <= winW ? (winW - width) / 2 : pad;
      let best = 0;
      sets.forEach((_, c) => {
        if (Math.abs(target - (x0 + c * width)) < Math.abs(target - (x0 + best * width))) best = c;
      });
      sets.forEach((el, c) => el.classList.toggle('film-reel-set--main', c === best));
      const d = target - (x0 + best * width);
      return { start: now, x0, x1: x0 + d, v0, T: Math.min(1800, Math.max(800, 700 + Math.abs(d) * 1.1)) };
    };

    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
    // Цикл живёт до остановки; фаза и ответ читаются через ref.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reduced, phase === 'settled']);

  // Встали: снять сдвиг (выдача стоит на том же месте), переставить кадры по рангу плавно.
  useLayoutEffect(() => {
    if (phase !== 'settled') return;
    const track = trackRef.current;
    if (track) track.style.transform = '';
    if (windowRef.current) windowRef.current.scrollLeft = 0;
    const before = flipRef.current;
    flipRef.current = null;
    if (before && track) {
      track.querySelectorAll<HTMLElement>('[data-key]').forEach((el) => {
        const old = before.get(el.dataset.key ?? '');
        if (old === undefined) return;
        const dx = old - el.getBoundingClientRect().left;
        if (Math.abs(dx) < 1) return;
        el.animate([{ transform: `translateX(${dx}px)` }, { transform: 'none' }], {
          duration: 560,
          easing: 'cubic-bezier(0.2, 0.7, 0.2, 1)',
        });
      });
    }
    if (!settledNotified.current) {
      settledNotified.current = true;
      onSettled();
    }
  }, [phase, onSettled]);

  const now = useNow(phase === 'live' && startedAt !== null, 1000);
  const seconds = startedAt !== null ? Math.max(0, Math.floor((now - startedAt) / 1000)) : 0;

  const live = frames.filter((frame) => frame.state !== 'cut');
  const verifiedCount = live.filter((frame) => frame.state === 'verified').length;
  const partialCount = live.filter((frame) => frame.state === 'partial').length;
  const checking = live.some((frame) => frame.state === 'checking');
  const hasCards = live.some((frame) => frame.card);
  const settled = phase === 'settled';
  const asking = phase === 'asking';
  const poolCount = frames.filter((frame) => frame.state === 'pool').length;
  const ranks = useMemo(
    () => new Map((result?.items ?? []).map((item) => [itemKey(item), item.rank])),
    [result],
  );

  let note: string;
  if (asking) {
    const remaining = result?.narrowing?.remaining ?? poolCount;
    note =
      remaining > poolCount
        ? `Кандидатов: ${formatCount(remaining)}, на плёнке первые ${formatCount(poolCount)}. Ответ на вопрос ниже вырежет лишние. Узнали своё — нажмите на кадр.`
        : `Кандидатов: ${formatCount(remaining)}. Ответ на вопрос ниже вырежет лишние. Узнали своё — нажмите на кадр.`;
  } else if (result) {
    const tail = settled ? ' Нажмите на кадр — покажем, почему он подходит.' : ' Остальное вырезано.';
    note =
      verifiedCount > 0
        ? `Совпало: ${formatCount(verifiedCount)}${partialCount ? `, частично: ${formatCount(partialCount)}` : ''}.${tail}`
        : partialCount > 0
          ? `Полных совпадений нет, частично: ${formatCount(partialCount)}.${settled ? tail : ''}`
          : 'Ничего не совпало — плёнка пуста.';
  } else if (!hasCards) {
    note =
      modality === 'text'
        ? 'Заряжаем плёнку: кандидаты появятся, как только модель разберёт запрос.'
        : 'Заряжаем плёнку: сначала разбираем медиа, потом подберём кандидатов.';
  } else if (checking) {
    note = 'Сверяем описания Иви с условиями запроса: лишнее вырежем, совпавшее останется. Узнали своё — нажмите на кадр.';
  } else {
    note = 'Черновой отбор быстрой модели — основная ещё разбирает запрос. Узнали своё — нажмите на кадр.';
  }

  const shown =
    reduced || settled ? 1 : Math.max(2, Math.ceil(1700 / (Math.max(1, frames.length) * 140)) + 1);
  const copies = useMemo(() => Array.from({ length: shown }, (_, index) => index), [shown]);

  const status = settled
    ? 'готово'
    : asking
      ? 'ждём ответа на вопрос'
      : result
      ? 'останавливаем плёнку'
      : `${currentStageLabel(progress, modality)} · ${seconds} с`;

  return (
    <section
      style={{ '--frame-n': frames.length } as CSSProperties}
      className={`ivi-container film-reel film-reel--${phase} ${result && !asking ? 'film-reel--finale' : ''} ${reduced ? 'film-reel--static' : ''}`}
      aria-label={settled ? 'Результаты поиска' : 'Кандидаты по запросу'}
      aria-busy={!settled && !asking}
    >
      <div className="film-reel-head">
        <h2 className="film-reel-title">{settled ? 'Что нашлось' : 'Кандидаты по запросу'}</h2>
        <span className="film-reel-status" aria-live="polite">
          {!result && <span className="film-reel-dot" aria-hidden="true" />}
          {status}
        </span>
      </div>

      <div className="film-reel-machine">
        <Spool ref={supplyRef} className="film-reel-spool film-reel-spool--supply" />
        <div className="film-reel-window" ref={windowRef}>
          <div className="film-reel-track" ref={trackRef}>
            {copies.map((copy) => (
              <div className="film-reel-set" key={copy} aria-hidden={copy > 0}>
                {frames.map((frame, index) => (
                  <FrameView
                    key={frame.key}
                    frame={frame}
                    index={index}
                    rank={ranks.get(frame.key)}
                    interactive={
                      frame.card !== null &&
                      frame.state !== 'cut' &&
                      (settled ? copy === 0 : phase === 'live' || asking)
                    }
                    focusable={copy === 0}
                    selected={(settled || phase === 'live' || asking) && frame.key === selectedKey}
                    onSelect={
                      settled
                        ? onSelect
                        : () => {
                            if (frame.card) onPeek(frame.card);
                          }
                    }
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
        <Spool ref={takeupRef} className="film-reel-spool film-reel-spool--takeup" />
      </div>

      <p className="film-reel-note">{note}</p>
    </section>
  );
}

interface FrameViewProps {
  frame: Frame;
  index: number;
  rank: number | undefined;
  interactive: boolean;
  /** Копии ленты (бесшовный круг) скрыты от скринридера — и с клавиатуры в них не попасть. */
  focusable: boolean;
  selected: boolean;
  onSelect: (key: string) => void;
}

function FrameView({ frame, index, rank, interactive, focusable, selected, onSelect }: FrameViewProps) {
  const { card, state } = frame;
  const style = { '--drop-rot': `${index % 2 ? -14 : 12}deg` } as CSSProperties;
  const className = [
    'film-reel-frame',
    `film-reel-frame--${state}`,
    frame.fresh ? 'film-reel-frame--fresh' : '',
    interactive ? 'film-reel-frame--interactive' : '',
    selected ? 'film-reel-frame--selected' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const inner = (
    <>
      {state === 'cut' && (
        <>
          <span className="film-reel-cut film-reel-cut--left" aria-hidden="true">
            <span className="film-reel-scissors">✂</span>
          </span>
          <span className="film-reel-cut film-reel-cut--right" aria-hidden="true" />
        </>
      )}
      <span className="film-reel-frame-inner">
        <span className="film-reel-picture">
          {card ? (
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
          ) : (
            <span className="film-reel-leader">
              <span className="film-reel-leader-sweep" aria-hidden="true" />
              <span className="film-reel-leader-digit">{frame.digit}</span>
            </span>
          )}
          {rank !== undefined && state === 'verified' && (
            <span className="film-reel-rank">#{rank}</span>
          )}
        </span>
        <span className="film-reel-caption">
          <span className="film-reel-name" title={card?.title}>
            {card ? card.title : ' '}
          </span>
          <span className="film-reel-tag">{FRAME_TAG[state]}</span>
        </span>
      </span>
    </>
  );

  if (interactive && card) {
    return (
      <button
        type="button"
        className={className}
        style={style}
        data-key={frame.key}
        tabIndex={focusable ? undefined : -1}
        aria-pressed={selected}
        aria-label={`${card.title} — ${FRAME_TAG[state]}`}
        onClick={() => onSelect(frame.key)}
      >
        {inner}
      </button>
    );
  }
  return (
    <div className={className} style={style} data-key={frame.card ? frame.key : undefined}>
      {inner}
    </div>
  );
}

/** Бобина: обод, намотанная плёнка, спицы-окна и втулка. Крутит её цикл ленты. */
function Spool({ className, ref }: { className: string; ref?: React.Ref<SVGSVGElement> }) {
  return (
    <svg ref={ref} className={className} viewBox="0 0 100 100" aria-hidden="true">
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
