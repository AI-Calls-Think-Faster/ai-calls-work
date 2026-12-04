import { useCallback, useEffect, useRef, useState } from 'react';
import { env } from '../config/env';

/** Готовая запись: файл для `/search/audio`, длительность и волна для чипа. */
export interface VoiceRecording {
  file: File;
  durationMs: number;
  peaks: number[];
}

interface Options {
  onDone: (recording: VoiceRecording) => void;
  onError: (message: string) => void;
}

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4', 'audio/webm'];
const EXT: Record<string, string> = { 'audio/webm': 'webm', 'audio/ogg': 'ogg', 'audio/mp4': 'm4a' };
const TICK_MS = 100;
const MIN_DURATION_MS = 700;
// Тишину не отправляем: Whisper на ней «слышит» титры вроде «Продолжение следует...»
const MIN_PEAK = 0.02;
export const VOICE_BARS = 40;

export function voiceSupported(): boolean {
  return typeof window !== 'undefined'
    && Boolean(navigator.mediaDevices?.getUserMedia)
    && typeof window.MediaRecorder !== 'undefined';
}

function pickMime(): string {
  return MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m)) ?? '';
}

/** Волна для чипа: VOICE_BARS столбиков 0…100 по максимуму в каждом отрезке записи. */
export function wavePeaks(levels: number[]): number[] {
  if (!levels.length) return [];
  const top = Math.max(...levels) || 1;
  const out: number[] = [];
  for (let i = 0; i < VOICE_BARS; i++) {
    const a = Math.floor((i * levels.length) / VOICE_BARS);
    const b = Math.max(a + 1, Math.floor(((i + 1) * levels.length) / VOICE_BARS));
    out.push(Math.round((100 * Math.max(...levels.slice(a, b))) / top));
  }
  return out;
}

interface Session {
  rec: MediaRecorder;
  stream: MediaStream;
  chunks: Blob[];
  cancelled: boolean;
  t0: number;
  peak: number;
  ctx: AudioContext | null;
  analyser: AnalyserNode | null;
  buf: Float32Array<ArrayBuffer> | null;
  tick: number;
  maxTimer: number;
}

/**
 * Запись голоса с микрофона: MediaRecorder + уровень громкости для живой волны.
 * Короткие (< 0,7 с) и беззвучные записи отбрасываются с понятной ошибкой.
 */
export function useVoiceRecorder({ onDone, onError }: Options) {
  const [recording, setRecording] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const levels = useRef<number[]>([]);
  const session = useRef<Session | null>(null);
  const handlers = useRef({ onDone, onError });
  handlers.current = { onDone, onError };

  // Уровень 0…1 по последним ~100 мс: среднеквадратичное, под корнем — тихая речь тоже видна.
  const sample = (s: Session): number => {
    if (!s.analyser || !s.buf) return 0;
    s.analyser.getFloatTimeDomainData(s.buf);
    let sum = 0;
    for (const v of s.buf) {
      sum += v * v;
      if (Math.abs(v) > s.peak) s.peak = Math.abs(v);
    }
    return Math.min(1, Math.sqrt(Math.sqrt(sum / s.buf.length)) * 1.8);
  };

  const finish = useCallback((s: Session, mime: string) => {
    window.clearInterval(s.tick);
    window.clearTimeout(s.maxTimer);
    const durationMs = Math.round(performance.now() - s.t0);
    s.stream.getTracks().forEach((track) => track.stop());
    s.ctx?.close().catch(() => {});
    session.current = null;
    setRecording(false);

    const type = (s.rec.mimeType || mime || 'audio/webm').split(';')[0];
    const blob = new Blob(s.chunks, { type });
    if (s.cancelled || !blob.size) return;
    if (durationMs < MIN_DURATION_MS) {
      handlers.current.onError('Слишком коротко — держите запись хотя бы секунду.');
      return;
    }
    if (s.analyser && s.peak < MIN_PEAK) {
      handlers.current.onError('Ничего не слышно — проверьте микрофон.');
      return;
    }
    const name = `voice-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.${EXT[type] ?? 'webm'}`;
    handlers.current.onDone({
      file: new File([blob], name, { type }),
      durationMs,
      peaks: wavePeaks(levels.current),
    });
  }, []);

  const start = useCallback(async () => {
    if (session.current) return;
    let stream: MediaStream;
    try {
      // Шумоподавление выключено: оно глушит музыку и звук фильма из колонок, а их тоже нужно узнавать.
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: false },
      });
    } catch (error) {
      handlers.current.onError(
        (error as DOMException)?.name === 'NotAllowedError' ? 'Нет доступа к микрофону.' : 'Микрофон недоступен.',
      );
      return;
    }
    const mime = pickMime();
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const s: Session = {
      rec, stream, chunks: [], cancelled: false, t0: performance.now(), peak: 0,
      ctx: null, analyser: null, buf: null, tick: 0, maxTimer: 0,
    };
    try {
      s.ctx = new AudioContext();
      s.analyser = s.ctx.createAnalyser();
      s.analyser.fftSize = 2048;
      s.ctx.createMediaStreamSource(stream).connect(s.analyser);
      s.buf = new Float32Array(s.analyser.fftSize);
    } catch {
      s.ctx = null;
      s.analyser = null;
    }
    rec.ondataavailable = (e) => {
      if (e.data?.size) s.chunks.push(e.data);
    };
    rec.onstop = () => finish(s, mime);
    session.current = s;
    levels.current = [];
    setElapsedMs(0);
    rec.start();
    setRecording(true);
    s.tick = window.setInterval(() => {
      levels.current.push(sample(s));
      setElapsedMs(performance.now() - s.t0);
    }, TICK_MS);
    s.maxTimer = window.setTimeout(() => {
      if (session.current === s) rec.stop();
    }, env.voiceMaxSeconds * 1000);
  }, [finish]);

  /** Остановить запись: `cancel` — выбросить, иначе отдать в onDone. */
  const stop = useCallback((cancel = false) => {
    const s = session.current;
    if (!s || s.rec.state === 'inactive') return;
    s.cancelled = cancel;
    s.rec.stop();
  }, []);

  // Уход со страницы во время записи: освобождаем микрофон.
  useEffect(() => () => {
    const s = session.current;
    if (!s) return;
    s.cancelled = true;
    if (s.rec.state !== 'inactive') s.rec.stop();
  }, []);

  return { recording, elapsedMs, levels, start, stop };
}
