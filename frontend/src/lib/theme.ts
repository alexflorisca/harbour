import { Capacitor, registerPlugin, SystemBars, SystemBarsStyle } from '@capacitor/core'

/** The Android app's own part in opening without a flash (OpeningPlugin.java). */
interface OpeningPlugin {
  look(options: { theme: Theme; background: string }): Promise<void>
  drawn(): Promise<void>
}
const opening = registerPlugin<OpeningPlugin>('Opening')
const opens = Capacitor.isPluginAvailable('Opening')

/** Tells the app that the first page is there, so its logo can go. */
export const firstPageDrawn = () => opens && void opening.drawn().catch(() => {})

/** Tells the app what background to open on next time. */
function rememberLook() {
  if (!opens) return
  const background = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()
  void opening.look({ theme: getTheme(), background }).catch(() => {})
}

export type Theme = 'light' | 'dark' | 'system'

/** Colour palettes; each has a light and a dark version in index.css. `swatch` is for the picker. */
export const PALETTES = [
  { id: 'violet', label: 'Violet', swatch: '#6d5dfc' },
  { id: 'ocean', label: 'Ocean', swatch: '#2563eb' },
  { id: 'forest', label: 'Forest', swatch: '#15803d' },
  { id: 'sunset', label: 'Sunset', swatch: '#e8590c' },
  { id: 'rose', label: 'Rose', swatch: '#db2777' },
] as const
export type Palette = (typeof PALETTES)[number]['id']

const media = window.matchMedia('(prefers-color-scheme: dark)')

export function getTheme(): Theme {
  return (localStorage.getItem('theme') as Theme) || 'system'
}

export function applyTheme(theme: Theme) {
  localStorage.setItem('theme', theme)
  const dark = theme === 'dark' || (theme === 'system' && media.matches)
  document.documentElement.classList.toggle('dark', dark)
  window.dispatchEvent(new Event('themechange'))
  rememberLook()
  // The phone's own clock and icons sit over the page, so they follow the app's theme rather than the phone's.
  if (Capacitor.isNativePlatform() && Capacitor.isPluginAvailable('SystemBars'))
    void SystemBars.setStyle({ style: dark ? SystemBarsStyle.Dark : SystemBarsStyle.Light }).catch(() => {})
}

export function getPalette(): Palette {
  const saved = localStorage.getItem('palette')
  return PALETTES.some((p) => p.id === saved) ? (saved as Palette) : 'violet'
}

export function applyPalette(palette: Palette) {
  localStorage.setItem('palette', palette)
  document.documentElement.dataset.palette = palette
  rememberLook()
}

media.addEventListener('change', () => {
  if (getTheme() === 'system') applyTheme('system')
})

/** Runs a theme or palette change as a cross-fade where the browser can, so colours settle instead of snapping. */
export function crossFade(change: () => void) {
  if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) change()
  else document.startViewTransition(change)
}
