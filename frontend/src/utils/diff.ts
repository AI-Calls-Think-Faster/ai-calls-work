import type { ResultItem } from '../api/types';
import { itemKey } from './keys';

export type DiffStatus = 'new' | 'up' | 'down' | 'explained' | 'same';

export interface ItemDiff {
  status: DiffStatus;
  fromRank?: number;
  toRank?: number;
  addedEnrichmentEvidence: number;
}

function countEnrichmentEvidence(item: ResultItem): number {
  let count = 0;
  for (const reason of item.reasons) {
    for (const ev of reason.evidence) {
      if (ev.source === 'enrichment') {
        count += 1;
      }
    }
  }
  return count;
}

export function diffResults(
  before: ResultItem[],
  after: ResultItem[],
): Map<string, ItemDiff> {
  const beforeMap = new Map<string, ResultItem>();
  for (const item of before) {
    beforeMap.set(itemKey(item), item);
  }

  const result = new Map<string, ItemDiff>();

  for (const item of after) {
    const key = itemKey(item);
    const prev = beforeMap.get(key);
    const afterEv = countEnrichmentEvidence(item);

    if (!prev) {
      result.set(key, {
        status: 'new',
        toRank: item.rank,
        addedEnrichmentEvidence: afterEv,
      });
      continue;
    }

    const prevEv = countEnrichmentEvidence(prev);
    const addedEv = Math.max(0, afterEv - prevEv);

    if (item.rank < prev.rank) {
      result.set(key, {
        status: 'up',
        fromRank: prev.rank,
        toRank: item.rank,
        addedEnrichmentEvidence: addedEv,
      });
    } else if (item.rank > prev.rank) {
      result.set(key, {
        status: 'down',
        fromRank: prev.rank,
        toRank: item.rank,
        addedEnrichmentEvidence: addedEv,
      });
    } else if (addedEv > 0) {
      result.set(key, {
        status: 'explained',
        fromRank: prev.rank,
        toRank: item.rank,
        addedEnrichmentEvidence: addedEv,
      });
    } else {
      result.set(key, {
        status: 'same',
        fromRank: prev.rank,
        toRank: item.rank,
        addedEnrichmentEvidence: 0,
      });
    }
  }

  return result;
}
