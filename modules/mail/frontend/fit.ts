/**
 * Emails at a size you can read. Senders set text in pixels, often 12px or less, and lay newsletters out 600px wide,
 * so on a phone the whole message used to be shrunk, text and all. Here a message's text follows Harbour's own text
 * size, and a layout wider than the reader is narrowed to fit. Words stay whole, so a column is never squeezed to a few
 * letters. Only what still doesn't fit, such as a table with many columns, is shrunk.
 */

/** Harbour's reading size, before the text size setting. */
export const BODY_SIZE = 15
/** The smallest that small print gets. */
const SMALL_PRINT = 12
/** Text this small is hidden on purpose, such as the preview line some newsletters start with. */
const HIDDEN = 5

/** A size from the message as shown: its main text lands on Harbour's reading size, headings stay bigger than it. */
export function readableSize(size: number, main: number, scale: number) {
  if (size <= HIDDEN) return size
  const target = BODY_SIZE * scale
  return Math.max(size * scale, Math.min((size * target) / main, target), SMALL_PRINT * scale)
}

/** The size most of the letters are set in. */
export function mainSize(texts: { size: number; letters: number }[]) {
  const letters = new Map<number, number>()
  for (const t of texts) if (t.size > HIDDEN) letters.set(t.size, (letters.get(t.size) ?? 0) + t.letters)
  let best = BODY_SIZE
  let most = 0
  for (const [size, n] of letters) if (n > most) [best, most] = [size, n]
  return best
}

/** Whether text holds a word, such as a web address, too long to sit beside anything else at this size. */
export function hasLongWord(text: string, size: number, room: number) {
  // Letters are about half as wide as they are tall.
  return text.split(/\s+/).some((word) => word.length * size * 0.5 > room / 2)
}

/** Returns a function that fits the message to its frame's present width. It can be called again at any time. */
export function fitter(doc: Document, scale: number) {
  const view = doc.defaultView!
  const body = doc.body
  let undo: [HTMLElement, string, string, string][] = []

  const set = (el: HTMLElement, prop: string, value: string) => {
    undo.push([el, prop, el.style.getPropertyValue(prop), el.style.getPropertyPriority(prop)])
    el.style.setProperty(prop, value, 'important')
  }
  const reset = () => {
    for (const [el, prop, value, priority] of undo.reverse()) {
      if (value) el.style.setProperty(prop, value, priority)
      else el.style.removeProperty(prop)
    }
    undo = []
  }
  const elements = () => [...body.querySelectorAll<HTMLElement>('*')].filter((el) => el instanceof view.HTMLElement)
  const width = () => doc.documentElement.scrollWidth

  /** Let boxes with a fixed width wider than the reader take the reader's width instead. */
  const narrow = (room: number) => {
    const wide = elements().filter((el) => el.offsetWidth > room)
    for (const el of wide) {
      set(el, 'min-width', '0')
      set(el, 'max-width', '100%')
      if (el.tagName === 'IMG') {
        // A percentage width, not just a limit, is what lets a table cell get narrower than its picture.
        set(el, 'width', '100%')
        set(el, 'height', 'auto')
      } else set(el, 'width', el.tagName === 'TABLE' ? '100%' : 'auto')
    }
  }

  /** Keep words whole. Senders often let them break anywhere, and a table then shrinks that column to a letter or two. */
  const wholeWords = () => {
    const broken = elements().filter((el) => {
      const s = view.getComputedStyle(el)
      return s.wordBreak === 'break-word' || s.wordBreak === 'break-all' || s.overflowWrap === 'anywhere'
    })
    for (const el of broken) {
      set(el, 'word-break', 'normal')
      // Still breaks a word longer than its line, but doesn't make the column any narrower.
      set(el, 'overflow-wrap', 'break-word')
    }
  }

  const keptWhole = (el: HTMLElement) => view.getComputedStyle(el).whiteSpace === 'nowrap'

  /** Let lines the sender kept in one piece wrap between words. */
  const wrap = (els: HTMLElement[]) => {
    const kept = els.filter(keptWhole)
    for (const el of kept) set(el, 'white-space', 'normal')
    return kept.length > 0
  }

  const linesIn = (el: HTMLElement) => {
    const words = doc.createRange()
    words.selectNodeContents(el)
    const size = parseFloat(view.getComputedStyle(el).fontSize)
    // A line's box is a little taller than its letters, and never twice as tall.
    return new Set([...words.getClientRects()].filter((r) => r.width > 0).map((r) => Math.round(r.top / size))).size
  }

  /** The cells whose unbroken lines leave the cell beside them so little room that its text runs to three lines or more. */
  const crowding = (texts: HTMLElement[]) => {
    const cells = new Set<HTMLElement>()
    for (const el of texts) {
      if (keptWhole(el) || linesIn(el) < 3) continue
      for (let cell = el.closest<HTMLElement>('td,th'); cell; cell = cell.parentElement!.closest<HTMLElement>('td,th'))
        for (const other of cell.parentElement!.children)
          if (other !== cell && (other as HTMLElement).offsetWidth > cell.offsetWidth) cells.add(other as HTMLElement)
    }
    return [...cells]
  }

  return (room: number) => {
    reset()
    body.style.zoom = ''
    // Read every size before changing any, since children inherit what their parents end up with.
    const texts = [body, ...elements()].flatMap((el) => {
      let letters = 0
      for (const n of el.childNodes) if (n.nodeType === 3) letters += n.nodeValue!.trim().length
      if (!letters) return []
      const s = view.getComputedStyle(el)
      const size = parseFloat(s.fontSize)
      return [{ el, letters, size, line: parseFloat(s.lineHeight) / size }]
    })
    const main = mainSize(texts)
    wholeWords()
    if (width() > room + 4) narrow(room)
    for (const { el, size, line } of texts) {
      const next = readableSize(size, main, scale)
      if (next === size) continue
      set(el, 'font-size', `${next}px`)
      // Line heights set in pixels would crowd bigger text.
      if (line) set(el, 'line-height', String(line))
    }
    // Letting one row wrap can narrow the whole table and crowd another row, so look again until nothing changes.
    const crowded = () => crowding(texts.map((t) => t.el)).flatMap((cell) => [cell, ...cell.querySelectorAll<HTMLElement>('*')])
    while (wrap(crowded()));
    if (width() > room + 4) wrap(elements())
    if (width() > room + 4)
      for (const { el, size } of texts)
        if (hasLongWord(el.textContent, readableSize(size, main, scale), room)) set(el, 'overflow-wrap', 'anywhere')
    const wide = width()
    if (wide > room + 4) body.style.zoom = String(room / wide)
  }
}
