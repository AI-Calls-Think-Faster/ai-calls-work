import './Skeletons.css';

export function Skeletons() {
  return (
    <section className="ivi-container" aria-label="Загрузка подборки" aria-busy="true">
      <div className="skeleton-shimmer skeleton-interp" />

      <div className="skeleton-top-grid">
        {[1, 2, 3].map((n) => (
          <div key={n} className="skeleton-shimmer skeleton-top-card" />
        ))}
      </div>

      <div className="skeleton-poster-grid">
        {[1, 2, 3, 4, 5, 6].map((n) => (
          <div key={n} className="skeleton-poster-card">
            <div className="skeleton-shimmer skeleton-poster-box" />
            <div className="skeleton-shimmer skeleton-line" style={{ width: '78%' }} />
            <div className="skeleton-shimmer skeleton-line" style={{ width: '52%' }} />
          </div>
        ))}
      </div>
    </section>
  );
}
