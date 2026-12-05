import { useState } from 'react';
import type { InputAnalysis, Modality } from '../api/types';
import { MODALITIES } from '../config/modalities';
import { formatMs } from '../utils/format';
import { ChevronDownIcon } from './Icons';
import './InputPipeline.css';

interface InputPipelineProps {
  analysis: InputAnalysis | null;
  loadingModality: Modality | null;
}

export function InputPipeline({ analysis, loadingModality }: InputPipelineProps) {
  const [showJson, setShowJson] = useState(false);

  if (loadingModality) {
    const config = MODALITIES[loadingModality];
    return (
      <section className="ivi-container" aria-label="Обработка ввода">
        <div className="pipeline-card">
          <div className="pipeline-top">
            <div className="pipeline-title-group">
              <span className="pipeline-label">Обработка ввода</span>
              <span className="pipeline-modality-pill">{config.label}</span>
            </div>
          </div>
          <div className="pipeline-steps">
            {config.expectedSteps.map((step) => (
              <div key={step.kind} className="pipeline-step">
                <div className="pipeline-step-head">
                  <span className="pipeline-step-name">
                    <span className="pipeline-step-kind">{step.kind}</span>
                    {step.label}
                  </span>
                </div>
                <div
                  className="skeleton-shimmer"
                  style={{ height: 12, borderRadius: 6, width: '80%' }}
                />
              </div>
            ))}
          </div>
        </div>
      </section>
    );
  }

  if (!analysis) {
    return null;
  }

  const isTextOnly = analysis.modality === 'text';
  const config = MODALITIES[analysis.modality];

  return (
    <section className="ivi-container" aria-label="Как обработан ввод">
      <div className="pipeline-card">
        <div className="pipeline-top">
          <div className="pipeline-title-group">
            <span className="pipeline-label">Как обработан ввод</span>
            <span className="pipeline-modality-pill">{config.label}</span>
            {isTextOnly && analysis.steps[0] && (
              <span className="pipeline-step-output">
                Текст → JSON-вектор ({formatMs(analysis.steps[0].ms)})
              </span>
            )}
          </div>

          <button
            type="button"
            className="pipeline-toggle-btn"
            onClick={() => setShowJson((prev) => !prev)}
            aria-expanded={showJson}
          >
            <span>{showJson ? 'Скрыть JSON' : 'JSON-запрос'}</span>
            <ChevronDownIcon
              width={14}
              height={14}
              style={{
                transform: showJson ? 'rotate(180deg)' : 'rotate(0deg)',
                transition: 'transform 0.15s ease',
              }}
            />
          </button>
        </div>

        {!isTextOnly && (
          <div className="pipeline-steps">
            {analysis.steps.map((step) => (
              <div key={`${step.kind}-${step.label}`} className="pipeline-step">
                <div className="pipeline-step-head">
                  <span className="pipeline-step-name">
                    <span className="pipeline-step-kind">{step.kind}</span>
                    {step.label}
                  </span>
                  <span className="pipeline-step-ms">{formatMs(step.ms)}</span>
                </div>
                <p className="pipeline-step-output">{step.output}</p>
              </div>
            ))}
          </div>
        )}

        {showJson && (
          <pre className="pipeline-json-pre">
            {JSON.stringify(analysis.structured_query, null, 2)}
          </pre>
        )}
      </div>
    </section>
  );
}
