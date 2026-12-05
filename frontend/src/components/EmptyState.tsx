import { EXAMPLE_QUERIES } from '../config/exampleQueries';
import { SearchIcon } from './Icons';
import './EmptyState.css';

interface EmptyStateProps {
  emptyReason: string | null;
  onSelectExample: (query: string) => void;
}

export function EmptyState({ emptyReason, onSelectExample }: EmptyStateProps) {
  const suggestions = EXAMPLE_QUERIES.slice(0, 3);

  return (
    <section className="ivi-container" aria-label="Пустая выдача">
      <div className="state-card">
        <div className="state-icon-circle">
          <SearchIcon />
        </div>

        <h2 className="state-title">Ничего не нашли</h2>

        <p className="state-reason">
          {emptyReason ||
            'В каталоге Иви не нашлось позиций, которые строго подтверждают все заданные условия.'}
        </p>

        <p className="state-hint">
          Попробуйте смягчить ограничения или выберите один из готовых сценариев:
        </p>

        <div className="state-chips">
          {suggestions.map((item) => (
            <button
              key={item.id}
              type="button"
              className="state-chip-btn"
              onClick={() => onSelectExample(item.query)}
            >
              {item.icon} {item.label}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
