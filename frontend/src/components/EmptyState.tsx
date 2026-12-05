import { SearchIcon } from './Icons';
import './EmptyState.css';

interface EmptyStateProps {
  emptyReason: string | null;
}

export function EmptyState({ emptyReason }: EmptyStateProps) {
  return (
    <section className="ivi-container" aria-label="Пустая выдача">
      <div className="state-card">
        <div className="state-icon-circle">
          <SearchIcon />
        </div>

        <h2 className="state-title">Ничего не нашли</h2>

        <p className="state-reason">
          {emptyReason ||
            'В каталоге Иви не нашлось позиций, которые подтверждают все заданные условия.'}
        </p>

        <p className="state-hint">
          Попробуйте смягчить ограничения или переформулировать запрос.
        </p>
      </div>
    </section>
  );
}
