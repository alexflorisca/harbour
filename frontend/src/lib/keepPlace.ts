/**
 * Going back to a page shows it where it was left, not at its top. The pages scroll in boxes of their own, so the
 * browser can't do this. How far each box was scrolled is kept with the step in the history it belongs to.
 */

/** Where a box is in the page: which child of which child. The same page is built the same way again. */
function pathOf(box: Element, page: Element): string | null {
  const steps: number[] = []
  let el: Element = box
  while (el !== page) {
    const parent = el.parentElement
    if (!parent) return null
    steps.unshift(Array.prototype.indexOf.call(parent.children, el))
    el = parent
  }
  return steps.join('/')
}

function boxAt(path: string, page: Element): Element | undefined {
  let el: Element | undefined = page
  if (path) for (const step of path.split('/')) el = el?.children[Number(step)]
  return el
}

/** A page's lists can take a moment to be long enough again. */
const GIVE_UP_MS = 2500
/** Reached, it's held for a moment, as a page may still be putting itself at its usual place. */
const HOLD_MS = 200
const KEEP = 60

export class Places {
  private left = new Map<string, Map<string, number>>()
  private scrolled = new Set<string>()
  private stop = () => {}

  /** A box in the page was scrolled. */
  note(box: EventTarget | null, page: Element) {
    if (!(box instanceof HTMLElement) || !page.contains(box) || box.scrollHeight <= box.clientHeight) return
    const path = pathOf(box, page)
    if (path !== null) this.scrolled.add(path)
  }

  /** The page is about to be left. `key` is the step in the history it was at. */
  leave(key: string, page: Element) {
    this.stop()
    const tops = new Map<string, number>()
    for (const path of this.scrolled) {
      const top = boxAt(path, page)?.scrollTop
      if (top) tops.set(path, top)
      else this.scrolled.delete(path)
    }
    this.left.delete(key)
    this.left.set(key, tops)
    if (this.left.size > KEEP) this.left.delete(this.left.keys().next().value!)
  }

  /** The page is back. Anything the person does meanwhile ends it. */
  back(key: string, page: Element) {
    this.stop()
    const tops = this.left.get(key)
    if (!tops?.size) return
    const started = performance.now()
    let reached = 0
    let frame = 0
    const step = () => {
      let there = true
      for (const [path, top] of tops) {
        const box = boxAt(path, page)
        if (!box) {
          there = false
          continue
        }
        if (Math.abs(box.scrollTop - top) > 1) box.scrollTop = top
        if (Math.abs(box.scrollTop - top) > 1) there = false
      }
      const now = performance.now()
      if (!there) reached = 0
      else reached ||= now
      if ((reached && now - reached > HOLD_MS) || now - started > GIVE_UP_MS) return this.stop()
      frame = requestAnimationFrame(step)
    }
    const stop = () => this.stop()
    const ends = ['pointerdown', 'wheel', 'touchstart', 'keydown'] as const
    this.stop = () => {
      cancelAnimationFrame(frame)
      for (const e of ends) window.removeEventListener(e, stop, true)
      this.stop = () => {}
    }
    for (const e of ends) window.addEventListener(e, stop, { capture: true, passive: true })
    step()
  }
}
