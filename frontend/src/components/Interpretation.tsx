import type { Condition, Interpretation as InterpretationData } from '../api/types';
import { InfoIcon } from './Icons';
import './Interpretation.css';

interface InterpretationProps {
  interpretation: InterpretationData;
}

function ConditionChip({ condition }: { condition: Condition }) {
  const variantClass = `interp-chip--${condition.kind}`;
  return (
    <span
      className={`interp-chip ${variantClass}`}
      title={condition.source_phrase ? `Из фразы: «${condition.source_phrase}»` : undefined}
    >
      <span>{condition.label}:</span>
      <strong>{condition.value}</strong>
    </span>
  );
}

export function Interpretation({ interpretation }: InterpretationProps) {
  const hasFilters = interpretation.hard_filters.length > 0;
  const hasSemantic = interpretation.semantic_conditions.length > 0;
  const hasExcluded = interpretation.excluded.length > 0;
  const hasPreferences = interpretation.preferences.length > 0;
  const hasAssumptions = interpretation.assumptions.length > 0;

  if (!hasFilters && !hasSemantic && !hasExcluded && !hasPreferences && !hasAssumptions) {
    return null;
  }

  return (
    <section className="ivi-container" aria-label="Как агент понял запрос">
      <div className="interp-card">
        <div className="interp-header">
          <h2 className="interp-title">Как агент понял запрос</h2>
        </div>

        <div className="interp-groups">
          {hasFilters && (
            <div className="interp-row">
              <span className="interp-row-label">Обязательные условия</span>
              <div className="interp-chips">
                {interpretation.hard_filters.map((cond) => (
                  <ConditionChip key={cond.id} condition={cond} />
                ))}
              </div>
            </div>
          )}

          {hasSemantic && (
            <div className="interp-row">
              <span className="interp-row-label">Смысловые условия</span>
              <div className="interp-chips">
                {interpretation.semantic_conditions.map((cond) => (
                  <ConditionChip key={cond.id} condition={cond} />
                ))}
              </div>
            </div>
          )}

          {hasExcluded && (
            <div className="interp-row">
              <span className="interp-row-label">Исключения</span>
              <div className="interp-chips">
                {interpretation.excluded.map((cond) => (
                  <ConditionChip key={cond.id} condition={cond} />
                ))}
              </div>
            </div>
          )}

          {hasPreferences && (
            <div className="interp-row">
              <span className="interp-row-label">Предпочтения</span>
              <div className="interp-chips">
                {interpretation.preferences.map((cond) => (
                  <ConditionChip key={cond.id} condition={cond} />
                ))}
              </div>
            </div>
          )}
        </div>

        {hasAssumptions && (
          <div className="interp-assumptions">
            {interpretation.assumptions.map((text, idx) => (
              <div key={`${idx}-${text.slice(0, 16)}`} className="interp-assumption">
                <InfoIcon />
                <span>
                  <strong>Толкование:</strong> {text}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
