import type { CatalogTable } from '../api/types';

export interface KeyedItem {
  table: CatalogTable;
  id: number;
}

export function itemKey(item: KeyedItem): string {
  return `${item.table}-${item.id}`;
}
