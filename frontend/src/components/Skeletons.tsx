import './Skeletons.css';

export function Skeletons() {
  return (
    <section className="ivi-container" aria-label="Загрузка подборки" aria-busy="true">
      <div className="skeleton-shimmer skeleton-result-title" />
      <div className="skeleton-shimmer skeleton-best-match" />
      <div className="more-grid" aria-hidden="true">
        <div className="skeleton-shimmer skeleton-match" />
        <div className="skeleton-shimmer skeleton-match" />
      </div>
    </section>
  );
}
