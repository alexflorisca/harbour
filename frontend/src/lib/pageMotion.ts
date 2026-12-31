/**
 * The motion between one page and the next. It starts at once and only ever changes `transform` and `opacity`, which
 * the browser animates by itself, so it stays smooth while the page it brings in is still being built.
 */

export interface Address {
  pathname: string
  search: string
}

/** "open" grows a page out of its tile on Home, "close" settles it back in, and "across" is every other move. */
export type Motion = 'open' | 'close' | 'across'

export const HOME = '/home'
const itemOf = (a: Address) => new URLSearchParams(a.search).get('item')

/** How to move between two addresses, or null when they are the same page and only what it shows has changed. */
export function motionFor(from: Address, to: Address, phone: boolean): Motion | null {
  if (from.pathname !== to.pathname) return from.pathname === HOME ? 'open' : to.pathname === HOME ? 'close' : 'across'
  // Notes and an open note share an address; on a phone each fills the screen, so going between them is a move.
  return phone && from.pathname === '/' && !itemOf(from) !== !itemOf(to) ? 'across' : null
}

// The curve everything that moves into place uses (--ease-sheet).
const SHEET = 'cubic-bezier(0.32, 0.72, 0, 1)'

/** Where a page of its full size has to sit to cover its tile on Home, or null when no tile leads to it or it's off screen. */
function onTile(layer: HTMLElement, place: Address): string | null {
  const tile = document.querySelector(`[data-place="${CSS.escape(place.pathname + place.search)}"]`)?.getBoundingClientRect()
  if (!tile?.width || tile.bottom < 0 || tile.top > window.innerHeight) return null
  // The layer may be part way through a move, so its place comes from the parent, which never moves.
  const full = layer.parentElement!.getBoundingClientRect()
  const x = tile.left + tile.width / 2 - (full.left + full.width / 2)
  const y = tile.top + tile.height / 2 - (full.top + full.height / 2)
  return `translate(${x}px, ${y}px) scale(${tile.width / full.width})`
}

/** Grows the layer out of its tile, or raises it into place where there is none. */
export function open(layer: HTMLElement, to: Address) {
  const from = onTile(layer, to)
  layer.animate({ opacity: [0, 1] }, { duration: from ? 120 : 240, easing: 'ease-out' })
  return layer.animate({ transform: [from ?? 'translateY(12px)', 'none'] }, { duration: from ? 420 : 360, easing: SHEET })
}

/** Settles the layer back into its tile, or lets it fade where there is none. */
export function close(layer: HTMLElement, from: Address) {
  const to = onTile(layer, from)
  // Held at the end until the page is taken away, or it would show again for a moment.
  layer.animate({ opacity: [1, 0] }, { duration: to ? 220 : 200, delay: to ? 100 : 0, easing: 'ease-in', fill: 'forwards' })
  return layer.animate({ transform: ['none', to ?? 'scale(0.98)'] }, { duration: to ? 360 : 200, easing: SHEET, fill: 'forwards' })
}

/** Fades the page being left, while the next one is built. */
export const leave = (layer: HTMLElement) => layer.animate({ opacity: [1, 0] }, { duration: 100, easing: 'ease-out', fill: 'forwards' })

/** Raises the next page into place. */
export function arrive(layer: HTMLElement) {
  layer.animate({ opacity: [0, 1] }, { duration: 200, easing: 'ease-out' })
  return layer.animate({ transform: ['translateY(12px)', 'none'] }, { duration: 360, easing: SHEET })
}

export const stop = (layer: HTMLElement) => layer.getAnimations().forEach((a) => a.cancel())

/** Given as the state of a move, it changes the page without motion: for one that doesn't come from the page shown. */
export const STILL = { still: true }

interface Move {
  from: Address
  to: Address
  /** Being sent on from an address, or a swipe back the browser drew itself: the page changes without motion. */
  still: boolean
}

const movers = new Set<(move: Move) => boolean>()

/** Hears of each move as it is asked for, before any of the app is drawn for the new address. `start` returns true
 * once it has set something in motion. */
export function onMove(start: (move: Move) => boolean): () => void {
  movers.add(start)
  return () => movers.delete(start)
}

/** Starts a move, then runs `show`, which puts up the new page. Building it can hold the app up for a moment, so it
 * waits until the motion is under way. Returns a way to call it off. */
export function startMove(move: Move, show: () => void): () => void {
  const moving = [...movers].map((start) => start(move)).some(Boolean)
  if (!moving) {
    show()
    return () => {}
  }
  let timer: number | undefined
  const frame = requestAnimationFrame(() => (timer = window.setTimeout(show)))
  return () => {
    cancelAnimationFrame(frame)
    clearTimeout(timer)
  }
}
