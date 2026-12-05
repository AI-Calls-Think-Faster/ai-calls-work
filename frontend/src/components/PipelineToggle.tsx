import type { SearchProgress, SearchResponse } from '../api/types';
import { useNow } from '../hooks/useNow';
import { formatMs } from '../utils/format';
import { ChevronRightIcon, PanelRightIcon } from './Icons';
import './PipelineToggle.css';

interface PipelineToggleProps {
  isOpen: boolean;
  isLoading: boolean;
  progress: SearchProgress;
  startedAt: number | null;
  response: SearchResponse | null;
  onToggle: () => void;
}

/** Что делает поиск прямо сейчас — по последнему пришедшему этапу. */
export function currentStageLabel(progress: SearchProgress): string {
  if (!progress.parse) return 'разбор запроса';
  if (!progress.retrieval) return 'отбор по каталогу';
  if (progress.check) return `проверка ${progress.check.candidates} кандидатов по описаниям`;
  return 'сборка выдачи';
}

/** Кнопка «Ход поиска» под поисковиком: трасса сама не открывается, только по ней. */
export function PipelineToggle({
  isOpen,
  isLoading,
  progress,
  startedAt,
  response,
  onToggle,
}: PipelineToggleProps) {
  const now = useNow(isLoading && startedAt !== null, 1000);
  const elapsed = startedAt !== null ? now - startedAt : null;

  let status = '';
  if (isLoading) {
    status = `${currentStageLabel(progress)}${elapsed !== null ? ` · ${Math.max(0, Math.floor(elapsed / 1000))} с` : ''}`;
  } else if (response) {
    status = `готово за ${formatMs(response.trace.timings_ms.total_ms ?? null)}`;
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
        <PanelRightIcon width={16} height={16} />
        <span className="pipeline-toggle-title">Ход поиска</span>
        {status && (
          <span className="pipeline-toggle-status" aria-live="polite">
            {isLoading && <span className="pipeline-toggle-dot" aria-hidden="true" />}
            {status}
          </span>
        )}
        <ChevronRightIcon width={16} height={16} className="pipeline-toggle-chevron" />
      </button>
    </div>
  );
}
