export function formatYears(years: number[]): string {
  if (!years || years.length === 0) {
    return 'год неизвестен';
  }

  const unique = Array.from(
    new Set(years.filter((y) => Number.isInteger(y) && y > 0)),
  ).sort((a, b) => a - b);

  if (unique.length === 0) {
    return 'год неизвестен';
  }

  const parts: string[] = [];
  let start = unique[0];
  let prev = unique[0];

  for (let i = 1; i < unique.length; i += 1) {
    const current = unique[i];
    if (current === prev + 1) {
      prev = current;
      continue;
    }
    parts.push(start === prev ? `${start}` : `${start}–${prev}`);
    start = current;
    prev = current;
  }

  parts.push(start === prev ? `${start}` : `${start}–${prev}`);
  return parts.join(', ');
}
