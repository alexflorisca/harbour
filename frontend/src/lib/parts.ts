import type { KeyboardEvent } from 'react'
import { isArrow, toward } from './rows'

const PARTS = 'button:not(:disabled), input:not(:disabled), textarea:not(:disabled), a[href]'

const isText = (el: HTMLElement): el is HTMLInputElement | HTMLTextAreaElement => el.matches('textarea, input:not([type="checkbox"])')

/** Whether an arrow would move the cursor within the words rather than out of the box. */
function movesCursor(box: HTMLInputElement | HTMLTextAreaElement, key: string) {
  const { selectionStart: from, selectionEnd: to, value } = box
  const atStart = from === 0 && to === 0
  const atEnd = from === value.length && to === value.length
  if (key === 'ArrowLeft') return !atStart
  if (key === 'ArrowRight') return !atEnd
  const style = getComputedStyle(box)
  const lines = (box.scrollHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)) / parseFloat(style.lineHeight)
  return box.matches('textarea') && lines > 1.5 && !(key === 'ArrowUp' ? atStart : atEnd)
}

/** Down or up from a part: the next line, so none is passed by for one further on that lines up better, and in it
 * whichever has its middle nearest. */
function nextLine(from: HTMLElement, parts: HTMLElement[], key: 'ArrowDown' | 'ArrowUp') {
  const down = key === 'ArrowDown'
  const at = from.getBoundingClientRect()
  const past = parts
    .map((el) => ({ el, r: el.getBoundingClientRect() }))
    .filter(({ r }) => (down ? r.top >= at.bottom - 4 : r.bottom <= at.top + 4))
  const edge = down ? Math.min(...past.map(({ r }) => r.bottom)) : Math.max(...past.map(({ r }) => r.top))
  const away = (r: DOMRect) => Math.abs(r.left + r.right - at.left - at.right)
  const line = past.filter(({ r }) => (down ? r.top < edge : r.bottom > edge))
  return line.sort((a, b) => away(a.r) - away(b.r))[0]?.el ?? null
}

/**
 * For a small form: the arrows go between all its parts (boxes, ticks, choices, buttons) as they look, besides Tab. In a box
 * of text they move the cursor first, and leave from its ends. Goes on what holds the parts; in a sheet, all of the sheet's
 * parts take part. One marked `data-first` is where ↓ comes to in its line, whichever is nearest.
 */
export function alongParts(e: KeyboardEvent<HTMLElement>) {
  const from = e.target as HTMLElement
  if (!isArrow(e.key) || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey || e.nativeEvent.isComposing) return
  // What a menu opened from here holds is drawn elsewhere, though React says its keys were pressed here.
  if (!e.currentTarget.contains(from) || !from.matches(PARTS) || (isText(from) && movesCursor(from, e.key))) return
  const place = e.currentTarget.closest('[role="dialog"]') ?? e.currentTarget
  const parts = [...place.querySelectorAll<HTMLElement>(PARTS)].filter((el) => el.getClientRects().length > 0)
  // A box can be several lines tall, so its tick isn't level with it.
  const line = from.closest('li')
  const beside =
    e.key === 'ArrowRight' && from.matches('[type="checkbox"]')
      ? parts.find((p) => line?.contains(p) && isText(p))
      : e.key === 'ArrowLeft' && isText(from)
        ? parts.find((p) => line?.contains(p) && p.matches('[type="checkbox"]'))
        : null
  let next = beside ?? (e.key === 'ArrowDown' || e.key === 'ArrowUp' ? nextLine(from, parts, e.key) : toward(e.key, from, parts))
  if (next && e.key === 'ArrowDown') {
    const level = next.parentElement
    next = parts.find((p) => p.dataset.first !== undefined && p.parentElement === level) ?? next
  }
  // Even with nowhere to go, the page behind shouldn't move.
  e.preventDefault()
  if (!next) return
  next.focus()
  next.scrollIntoView({ block: 'nearest' })
}
