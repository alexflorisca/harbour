import { ExternalLink } from 'lucide-react'
import { openLink } from '../../lib/openLink'

export interface TappedLink {
  href: string
  /** Where to show it, inside the editor's own box. */
  top: number
  left: number
}

const WIDTH = 288

/** The link under a tap, placed below the line of it that was tapped. */
export function tappedLink(link: HTMLAnchorElement, href: string, event: MouseEvent, box: HTMLElement): TappedLink {
  const lines = [...link.getClientRects()]
  const line = lines.find((r) => event.clientY >= r.top && event.clientY <= r.bottom) ?? link.getBoundingClientRect()
  const within = box.getBoundingClientRect()
  return {
    href,
    top: line.bottom - within.top + 4,
    left: Math.max(0, Math.min(line.left - within.left, within.width - WIDTH)),
  }
}

function nameOf(href: string) {
  try {
    const url = new URL(href)
    return /^https?:$/.test(url.protocol) ? url.host.replace(/^www\./, '') : decodeURIComponent(url.pathname)
  } catch {
    return href
  }
}

/** Offers to open the link the cursor was put in. The cursor stays there, so the link's words can still be edited. */
export default function LinkBubble({ link, onDone }: { link: TappedLink; onDone: () => void }) {
  return (
    <button
      type="button"
      title={link.href}
      style={{ top: link.top, left: link.left, maxWidth: WIDTH }}
      // Pressing it mustn't take the cursor, and the phone's keyboard with it, out of the note.
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => {
        onDone()
        openLink(link.href)
      }}
      className="popover absolute z-20 flex animate-pop items-center gap-2 px-3 py-2.5 text-sm text-ink hover:bg-raised md:py-1.5"
    >
      <ExternalLink size={14} className="shrink-0 text-muted" />
      <span className="truncate">Open {nameOf(link.href)}</span>
    </button>
  )
}
