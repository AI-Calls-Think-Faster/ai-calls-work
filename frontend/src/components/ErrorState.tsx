import type { ApiError } from '../api/client';
import { AlertIcon } from './Icons';
import './ErrorState.css';

interface ErrorStateProps {
  error: ApiError;
  onRetry: () => void;
}

export function ErrorState({ error, onRetry }: ErrorStateProps) {
  let heading = 'Ошибка при обращении к серверу';
  if (error.kind === 'network') {
    heading = 'Нет соединения с API';
  } else if (error.kind === 'not_ready') {
    heading = 'Функция ещё не подключена на сервере';
  } else if (error.status === 503) {
    heading = 'Сервис временно недоступен или прогревается';
  } else if (error.status === 429) {
    heading = 'Слишком много запросов';
  } else if (error.status === 401) {
    heading = 'Требуется повторный вход в профиль';
  } else if (error.status === 403) {
    heading = 'Запрос отклонён защитой сервера';
  } else if (error.kind === 'server') {
    heading = error.status
      ? `Ошибка сервера (HTTP ${error.status})`
      : 'Ошибка при обращении к серверу';
  }

  return (
    <section className="ivi-container" aria-label="Ошибка поиска">
      <div className="error-card" role="alert">
        <div className="error-head">
          <div className="error-icon-box">
            <AlertIcon />
          </div>
          <div>
            <h2 className="error-title">{heading}</h2>
            {error.status !== undefined && (
              <span className="error-code">HTTP {error.status}</span>
            )}
          </div>
        </div>

        <p className="error-message">{error.message}</p>

        {error.detail !== undefined && (
          <details className="error-details">
            <summary>Технические подробности</summary>
            <pre>
              {typeof error.detail === 'string'
                ? error.detail
                : JSON.stringify(error.detail, null, 2)}
            </pre>
          </details>
        )}

        <div className="error-actions">
          <button type="button" className="error-retry-btn" onClick={onRetry}>
            Повторить запрос
          </button>
        </div>
      </div>
    </section>
  );
}
