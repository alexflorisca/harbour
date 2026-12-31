const EASE = 'cubic-bezier(0.32, 0.72, 0, 1)'
const LEAVES_MS = 280

let host: HTMLElement | null = null

/**
 * Where sheets are drawn: a place that sees one off when React takes it down, so a sheet closes as gently as it opened
 * however it was closed (a button, Esc, saving, going to another page). The sheet itself leaves rather than a copy, as
 * an email in a frame can't be copied. A sheet is a scrim with its panel as the first child.
 */
export function sheetHost(): HTMLElement {
  if (!host) {
    host = document.createElement('div')
    const remove = host.removeChild.bind(host)
    host.removeChild = <T extends Node>(scrim: T): T => (scrim instanceof HTMLElement && seeOff(scrim) ? scrim : remove(scrim))
    // What is open over the page is drawn as each has loaded, which needn't be the order it was opened in.
    host.appendChild = <T extends Node>(scrim: T): T => host!.insertBefore(scrim, above(scrim))
  }
  if (!host.isConnected) document.body.append(host)
  return host
}

const depth = (scrim: Node) => (scrim instanceof HTMLElement && scrim.dataset.depth ? Number(scrim.dataset.depth) : null)

/** The first sheet opened from this one that is there already. Null for a sheet with no `data-depth`: it goes on top. */
function above(scrim: Node): Node | null {
  const mine = depth(scrim)
  return (mine !== null && [...sheetHost().children].find((s) => (depth(s) ?? 0) > mine)) || null
}

/** Whether nothing that takes the whole screen is over this sheet: another sheet, a question, a picker. */
export function isOnTop(panel: HTMLElement): boolean {
  const last = [...sheetHost().children].findLast((s) => s instanceof HTMLElement && !s.inert)
  if (last !== panel.parentElement) return false
  return ![...document.querySelectorAll('[role="alertdialog"], [role="dialog"][aria-modal="true"]')].some((d) => !sheetHost().contains(d))
}

/** Moves a sheet out of sight and then removes it. False when there is nothing to see. */
function seeOff(scrim: HTMLElement): boolean {
  const panel = scrim.firstElementChild
  if (!panel?.animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false
  // A finger has already slid it off the screen.
  const { top, bottom, left, right } = panel.getBoundingClientRect()
  if (top >= window.innerHeight - 1 || left >= window.innerWidth - 1 || right <= 1) return false
  // Only a picture of itself from here on: not to be tapped, focused or read out.
  scrim.inert = true
  scrim.ariaHidden = 'true'
  scrim.style.pointerEvents = 'none'
  const timing = { duration: LEAVES_MS, easing: EASE, fill: 'forwards' } as const
  const fromBottom = bottom >= window.innerHeight - 1
  panel.animate(fromBottom ? { translate: '0 100%' } : { opacity: 0, scale: 0.97 }, timing)
  const fade = scrim.animate({ backgroundColor: 'transparent', backdropFilter: 'blur(0)' }, timing)
  fade.onfinish = fade.oncancel = () => scrim.remove()
  return true
}
