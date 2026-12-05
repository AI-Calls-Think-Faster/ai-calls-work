import type { Modality, SearchProgress, SearchResponse } from '../api/types';
import { useNow } from '../hooks/useNow';
import { formatMs } from '../utils/format';
import { ChevronRightIcon, PanelRightIcon } from './Icons';
import './PipelineToggle.css';

interface PipelineToggleProps {
  isOpen: boolean;
  isLoading: boolean;
  modality: Modality | null;
  progress: SearchProgress;
  startedAt: number | null;
  response: SearchResponse | null;
  onToggle: () => void;
}

/** Что делает поиск прямо сейчас — по последнему пришедшему этапу. */
export function currentStageLabel(progress: SearchProgress, modality: Modality | null = 'text'): string {
  if (modality && modality !== 'text' && !progress.media) {
    if (modality === 'link' && !progress.link) return 'скачиваем ролик';
    if ((modality === 'link' || modality === 'video') && !progress.frames) return 'отбираем кадры';
    if (modality === 'audio') return 'распознаём речь';
    if (modality === 'image') return 'описываем кадр';
    return 'распознаём речь и кадры';
  }
  if (!progress.parse) return progress.preview ? 'уточняем разбор запроса' : 'разбор запроса';
  if (!progress.retrieval) return 'отбор по каталогу';
  if (progress.check) return `проверка ${progress.check.candidates} кандидатов по описаниям`;
  return 'сборка выдачи';
}

/** Кнопка «Ход поиска» под поисковиком: трасса сама не открывается, только по ней. */
export function PipelineToggle({
  isOpen,
  isLoading,
  modality,
  progress,
  startedAt,
  response,
  onToggle,
}: PipelineToggleProps) {
  const now = useNow(isLoading && startedAt !== null, 1000);
  const elapsed = startedAt !== null ? now - startedAt : null;

  let status = '';
  let time = '';
  if (isLoading) {
    status = currentStageLabel(progress, modality);
    time = elapsed !== null ? `${Math.max(0, Math.floor(elapsed / 1000))} с` : '';
  } else if (response) {
    status = 'готово за';
    time = formatMs(response.trace.timings_ms.total_ms ?? null);
  }

  return (
    <div className="ivi-container pipeline-toggle-row">
      <button
        type="button"
        className={`pipeline-toggle ${isOpen ? 'pipeline-toggle--open' : ''} ${isLoading ? 'pipeline-toggle--live' : ''}`}
        onClick={onToggle}
        aria-expanded={isOpen}
        aria-label={isOpen ? 'Свернуть ход поиска' : 'Открыть ход поиска'}
      >
        <span className="pipeline-toggle-icon" aria-hidden="true">
          <PanelRightIcon width={14} height={14} />
        </span>
        <span className="pipeline-toggle-title">Ход поиска</span>
        {status && (
          <span className="pipeline-toggle-status" aria-live="polite">
            <span className="pipeline-toggle-dot" aria-hidden="true" />
            <span className="pipeline-toggle-stage">{status}</span>
            {time && <span className="pipeline-toggle-time">{time}</span>}
          </span>
        )}
        <ChevronRightIcon width={16} height={16} className="pipeline-toggle-chevron" />
      </button>
    </div>
  );
}
