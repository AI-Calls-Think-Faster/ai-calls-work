import type { ItemDiff } from '../utils/diff';
import './DeltaBadge.css';

interface DeltaBadgeProps {
  diff: ItemDiff | undefined;
}

export function DeltaBadge({ diff }: DeltaBadgeProps) {
  if (!diff || diff.status === 'same') {
    return null;
  }

  return (
    <div className="delta-badges">
      {diff.status === 'up' && (
        <span className="delta-badge delta-badge--up">
          ↑ Поднялся с #{diff.fromRank} на #{diff.toRank}
        </span>
      )}

      {diff.status === 'new' && (
        <span className="delta-badge delta-badge--new">
          + Появился благодаря источнику
        </span>
      )}

      {diff.status === 'down' && (
        <span className="delta-badge delta-badge--down">
          ↓ Сместился с #{diff.fromRank} на #{diff.toRank}
        </span>
      )}

      {(diff.status === 'explained' ||
        (diff.status === 'up' && diff.addedEnrichmentEvidence > 0)) && (
        <span className="delta-badge delta-badge--explained">
          ✦ Получил объяснение
        </span>
      )}
    </div>
  );
}
