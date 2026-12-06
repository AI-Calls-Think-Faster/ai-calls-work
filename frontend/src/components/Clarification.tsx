import { useEffect, useState, type FormEvent } from 'react';
import type {
  Clarification as ClarificationData,
  ClarificationOption,
  NarrowingAnswer,
  NarrowingState,
} from '../api/types';
import './Clarification.css';

interface ClarificationProps {
  clarification: ClarificationData;
  originalQuery: string;
  isLoading: boolean;
  /** Принятые ответы сужения: вариант с `narrowing` добавляется к ним, текст запроса прежний. */
  narrowing?: NarrowingState | null;
  onSelectClarification: (nextQuery: string, optionId: string, narrowing?: NarrowingAnswer[]) => void;
}

export function Clarification({
  clarification,
  originalQuery,
  isLoading,
  narrowing,
  onSelectClarification,
}: ClarificationProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [freeText, setFreeText] = useState('');

  useEffect(() => {
    setSelectedId(null);
    setFreeText('');
  }, [clarification.question]);

  const handleOption = (option: ClarificationOption) => {
    setSelectedId(option.id);
    if (option.narrowing) {
      onSelectClarification(originalQuery, option.id, [...(narrowing?.answers ?? []), option.narrowing]);
      return;
    }
    const nextQuery =
      option.refined_query ?? `${originalQuery}. ${option.label}`;
    onSelectClarification(nextQuery, option.id);
  };

  const handleFreeSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = freeText.trim();
    if (!trimmed) return;
    setSelectedId('free-text');
    onSelectClarification(`${originalQuery} — ${trimmed}`, 'free-text');
  };

  return (
    <section className="ivi-container" aria-label="Уточняющий вопрос">
      <div className="clarify-card">
        <div className="clarify-question-row">
          <h3 className="clarify-question">{clarification.question}</h3>
        </div>

        <div className="clarify-options">
          {clarification.options.map((opt) => (
            <button
              key={opt.id}
              type="button"
              disabled={isLoading}
              className={`clarify-option-btn ${selectedId === opt.id ? 'clarify-option-btn--selected' : ''}`}
              onClick={() => handleOption(opt)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {clarification.allow_free_text && (
          <form className="clarify-free-form" onSubmit={handleFreeSubmit}>
            <input
              type="text"
              className="clarify-free-input"
              value={freeText}
              onChange={(e) => setFreeText(e.target.value)}
              placeholder="Свой вариант ответа..."
              aria-label="Свой ответ для уточнения"
            />
            <button
              type="submit"
              className="clarify-free-submit"
              disabled={isLoading || !freeText.trim()}
            >
              Уточнить
            </button>
          </form>
        )}
      </div>
    </section>
  );
}
