export const GREETING_PHRASES: string[] = [
  'Что ищем сегодня?',
  'Какое кино под настроение?',
  'Опиши сцену или закинь кадр — найдём',
  'Что посмотрим этим вечером?',
  'Подберём фильм по сюжету или настроению',
  'Забыл название? Вставь кадр или ссылку',
  'Какой сюжет хочется прожить сегодня?',
  'Ищем кино по смыслу, а не по тегам',
];

export function pickNextGreeting(current?: string): string {
  const candidates = current
    ? GREETING_PHRASES.filter((phrase) => phrase !== current)
    : GREETING_PHRASES;
  const pool = candidates.length > 0 ? candidates : GREETING_PHRASES;
  return pool[Math.floor(Math.random() * pool.length)];
}
