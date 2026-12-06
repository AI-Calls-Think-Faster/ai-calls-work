/** Надпись на кнопке «это то, что я искал» в плашке тайтла — меняется, как приветствие над поиском. */
export const CTA_PHRASES: string[] = [
  'Вот оно!',
  'Бинго!',
  'Оно самое — смотреть',
  'Хочу это',
  'Беру!',
  'Да, это оно',
  'Нашлось — включаем',
  'То, что искал',
];

export function pickNextCta(current?: string): string {
  const candidates = current ? CTA_PHRASES.filter((phrase) => phrase !== current) : CTA_PHRASES;
  const pool = candidates.length > 0 ? candidates : CTA_PHRASES;
  return pool[Math.floor(Math.random() * pool.length)];
}
