import type { NarrowingAnswer, NarrowingState } from '../api/types';
import { CloseIcon } from './Icons';
import './NarrowingBar.css';

interface NarrowingBarProps {
  state: NarrowingState;
  isLoading: boolean;
  onChange: (answers: NarrowingAnswer[]) => void;
}

/**
 * Принятые ответы сужения чипами: крестик снимает ответ, и поиск идёт заново без него.
 * «Не помню» чипа не даёт — подписи у него нет, но вопрос этот больше не задаётся.
 */
export function NarrowingBar({ state, isLoading, onChange }: NarrowingBarProps) {
  const chips = state.answers
    .map((answer, index) => ({ answer, index }))
    .filter(({ answer }) => answer.label);
  if (chips.length === 0) return null;

  return (
    <section className="ivi-container" aria-label="Ответы на уточняющие вопросы">
      <div className="narrowing-bar">
        <span className="narrowing-count">
          Из {state.pool} ближайших по описанию осталось {state.remaining}
        </span>
        <ul className="narrowing-chips">
          {chips.map(({ answer, index }) => (
            <li key={`${answer.feature}:${answer.value}`} className="narrowing-chip">
              <span>{answer.label}</span>
              <button
                type="button"
                className="narrowing-chip-remove"
                disabled={isLoading}
                aria-label={`Снять ответ «${answer.label}»`}
                onClick={() => onChange(state.answers.filter((_, i) => i !== index))}
              >
                <CloseIcon />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
