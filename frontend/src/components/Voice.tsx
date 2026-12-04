import { useEffect, useRef, useState, type RefObject } from 'react';
import { VOICE_BARS } from '../hooks/useVoiceRecorder';
import { formatDuration } from '../utils/format';
import { CheckIcon, CloseIcon, PauseIcon, PlayIcon } from './Icons';
import './Voice.css';

interface RecorderBarProps {
  elapsedMs: number;
  levels: RefObject<number[]>;
  onCancel: () => void;
  onDone: () => void;
}

/** Полоса записи вместо поля ввода: отмена (Esc), таймер, живая волна, «Готово» (Enter). */
export function VoiceRecorderBar({ elapsedMs, levels, onCancel, onDone }: RecorderBarProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const doneRef = useRef<HTMLButtonElement>(null);
  const actions = useRef({ onCancel, onDone });
  actions.current = { onCancel, onDone };

  // Подписка и фокус — один раз на запись: колбэки берутся из ref, иначе каждый тик таймера
  // переподписывал бы клавиатуру и заново ставил фокус.
  useEffect(() => {
    doneRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); actions.current.onCancel(); }
      if (e.key === 'Enter') { e.preventDefault(); actions.current.onDone(); }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  // Новые полоски появляются справа и уезжают влево, как в мессенджерах.
  useEffect(() => {
    const c = canvasRef.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth;
    const h = c.clientHeight;
    if (c.width !== Math.round(w * dpr)) {
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
    }
    const g = c.getContext('2d');
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.fillStyle = getComputedStyle(c).color;
    const step = 4;
    const tail = levels.current.slice(-Math.floor(w / step));
    tail.forEach((lv, i) => {
      const bh = Math.max(2, lv * h);
      g.fillRect(w - (tail.length - i) * step, (h - bh) / 2, 2.5, bh);
    });
  }, [elapsedMs, levels]);

  return (
    <div className="rec-bar" role="group" aria-label="Запись голоса">
      <button type="button" className="rec-x" onClick={onCancel} aria-label="Отменить запись" title="Отменить (Esc)">
        <CloseIcon />
      </button>
      <span className="rec-dot" aria-hidden="true" />
      <span className="rec-time">{formatDuration(elapsedMs)}</span>
      <canvas ref={canvasRef} className="rec-bars" aria-hidden="true" />
      <button ref={doneRef} type="button" className="rec-ok" onClick={onDone} aria-label="Готово — прикрепить запись" title="Готово (Enter)">
        <CheckIcon />
      </button>
    </div>
  );
}

interface VoiceNoteProps {
  file: File;
  durationMs: number;
  peaks: number[];
  onRemove: () => void;
}

/** Чип записи: ▶, волна с прогрессом, длительность, «убрать». */
export function VoiceNote({ file, durationMs, peaks, onRemove }: VoiceNoteProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0); // секунды

  useEffect(() => {
    const url = URL.createObjectURL(file);
    const audio = new Audio(url);
    // у записи из MediaRecorder длительность часто неизвестна (Infinity) — берём свою
    audio.addEventListener('timeupdate', () => setPosition(audio.currentTime));
    audio.addEventListener('play', () => setPlaying(true));
    audio.addEventListener('pause', () => setPlaying(false));
    audio.addEventListener('ended', () => { audio.currentTime = 0; setPosition(0); });
    audioRef.current = audio;
    return () => {
      audio.pause();
      URL.revokeObjectURL(url);
      audioRef.current = null;
    };
  }, [file]);

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) audio.play().catch(() => setPlaying(false));
    else audio.pause();
  };

  const total = durationMs / 1000;
  const progress = total ? Math.min(1, position / total) : 0;
  const bars = peaks.length ? peaks : Array<number>(VOICE_BARS).fill(30);
  const shown = playing || position > 0 ? position * 1000 : durationMs;

  return (
    <div className={`vnote ${playing ? 'vnote--playing' : ''}`}>
      <button type="button" className="vplay" onClick={toggle} aria-label={playing ? 'Пауза' : 'Прослушать'}>
        {playing ? <PauseIcon /> : <PlayIcon />}
      </button>
      <span className="vwave" aria-hidden="true">
        {bars.map((p, i) => (
          <i
            key={i}
            className={(i + 0.5) / bars.length <= progress ? 'on' : undefined}
            style={{ height: `${Math.max(12, Math.min(100, p))}%` }}
          />
        ))}
      </span>
      <span className="vdur">{formatDuration(shown)}</span>
      <span className="vstat">Голосовой запрос</span>
      <button type="button" className="search-file-remove" aria-label="Убрать запись" onClick={onRemove}>
        <CloseIcon />
      </button>
    </div>
  );
}
