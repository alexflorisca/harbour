// Links to things Harbour shows itself, such as an email or an address to write to, open in Harbour rather than in the
// app they come from.

type Opener = (href: string, over?: boolean) => boolean

let opener: Opener = () => false

/** Set by the app's shell: opens a link inside Harbour, or says it can't. */
export function setOpener(open: Opener) {
  opener = open
  return () => {
    if (opener === open) opener = () => false
  }
}

/** Opens a link inside Harbour if it leads to something Harbour can show over the page; false when it doesn't. A note, a
 * trip and anything else with a page of its own does only over something that is being looked at, or with `over`. */
export const openInside = (href: string, over = false) => opener(href, over)

/** Opens a link inside Harbour if it can be, else in the browser or the app it belongs to. */
export function openLink(href: string) {
  if (openInside(href)) return
  // A call opens the phone's dialler over the page; a new tab for it would be left behind, empty.
  if (/^tel:/i.test(href)) window.open(href, '_self')
  else window.open(href, '_blank', 'noopener,noreferrer')
}

/** The link a plain click or tap is on, or null for one that asks for a new tab or only edits the text of a link. */
export function linkClicked(e: MouseEvent): string | null {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return null
  const a = (e.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href]')
  return !a || a.isContentEditable || a.hasAttribute('download') ? null : a.href
}
