export function avatarBackground(accent: string): string {
  return `color-mix(in srgb, ${accent} 18%, var(--bg-surface-elevated))`;
}
