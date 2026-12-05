import type { InputAnalysis, Modality } from '../api/types';
import { MODALITIES } from '../config/modalities';
import { formatMs } from '../utils/format';
import './InputPipeline.css';

interface InputPipelineProps {
  analysis: InputAnalysis | null;
  loadingModality: Modality | null;
}

const STEP_KIND_LABELS: Record<string, string> = {
  link: 'Видео',
  whisper: 'Речь',
  vision: 'Кадры',
  llm: 'Сцена',
};

export function InputPipeline({ analysis, loadingModality }: InputPipelineProps) {
  if (loadingModality) {
    if (loadingModality === 'text') {
      return null;
    }

    const config = MODALITIES[loadingModality];
    return (
      <section className="ivi-container" aria-label="Обработка фрагмента">
        <div className="pipeline-card">
          <div className="pipeline-top">
            <div className="pipeline-title-group">
              <span className="pipeline-label">Обработка фрагмента</span>
              <span className="pipeline-modality-pill">{config.label}</span>
            </div>
          </div>
          <div className="pipeline-steps">
            {config.expectedSteps.map((step) => (
              <div key={step.kind} className="pipeline-step">
                <div className="pipeline-step-head">
                  <span className="pipeline-step-name">
                    <span className="pipeline-step-kind">
                      {STEP_KIND_LABELS[step.kind] ?? step.kind}
                    </span>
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

  if (!analysis || analysis.modality === 'text' || analysis.steps.length === 0) {
    return null;
  }

  const config = MODALITIES[analysis.modality];

  return (
    <section className="ivi-container" aria-label="Как обработан фрагмент">
      <div className="pipeline-card">
        <div className="pipeline-top">
          <div className="pipeline-title-group">
            <span className="pipeline-label">Как обработан фрагмент</span>
            <span className="pipeline-modality-pill">{config.label}</span>
          </div>
        </div>

        <div className="pipeline-steps">
          {analysis.steps.map((step) => (
            <div key={`${step.kind}-${step.label}`} className="pipeline-step">
              <div className="pipeline-step-head">
                <span className="pipeline-step-name">
                  <span className="pipeline-step-kind">
                    {STEP_KIND_LABELS[step.kind] ?? step.kind}
                  </span>
                  {step.label}
                </span>
                {step.ms !== null && (
                  <span className="pipeline-step-ms">{formatMs(step.ms)}</span>
                )}
              </div>
              <p className="pipeline-step-output">{step.output}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
