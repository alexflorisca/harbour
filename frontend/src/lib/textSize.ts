/** Text size is kept per device, since a phone and a desktop want different sizes. */

export const TEXT_SIZES = [
  { id: 'small', label: 'Small', scale: 0.9375 },
  { id: 'default', label: 'Default', scale: 1 },
  { id: 'large', label: 'Large', scale: 1.125 },
  { id: 'larger', label: 'Larger', scale: 1.25 },
  { id: 'largest', label: 'Largest', scale: 1.375 },
] as const

type TextSize = (typeof TEXT_SIZES)[number]['id']

export function getTextSize(): TextSize {
  const saved = localStorage.getItem('text-size')
  return TEXT_SIZES.some((s) => s.id === saved) ? (saved as TextSize) : 'default'
}

export function applyTextSize(size: TextSize) {
  localStorage.setItem('text-size', size)
  const scale = TEXT_SIZES.find((s) => s.id === size)?.scale ?? 1
  // Text and spacing are in rem, so the root font size scales them; icons are sized in pixels and follow --ui-scale.
  document.documentElement.style.fontSize = `${scale * 100}%`
  document.documentElement.style.setProperty('--ui-scale', String(scale))
}
