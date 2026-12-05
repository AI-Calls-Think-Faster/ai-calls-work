import './Skeletons.css';

export function Skeletons() {
  return (
    <section className="ivi-container skeleton-results" aria-label="Загрузка подборки" aria-busy="true">
      <div className="skeleton-shimmer skeleton-result-title" />
      <div className="skeleton-stage" aria-hidden="true">
        <div className="skeleton-shimmer skeleton-best-match" />
        <div className="skeleton-shimmer skeleton-match" />
        <div className="skeleton-shimmer skeleton-match" />
      </div>
    </section>
  );
}
