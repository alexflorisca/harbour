// Watches every box on the page for a name being typed after an @. Notes, which aren't in a box, say so themselves
// (components/editor/mentions.ts).

import type { Written } from './mentionPlace'
import { isTyping, leftOfPicked, nameAtEnd, typed } from './mentions'

type Box = HTMLInputElement | HTMLTextAreaElement

/** Kinds of box that hold an address, a number or a password rather than words. */
const NOT_WORDS = ['email', 'tel', 'url', 'numeric', 'decimal', 'none']

/** Boxes for words. One where a name would be out of place is inside something with `data-no-mentions`. */
function boxOf(target: EventTarget | null): Box | null {
  const box = target as Box | null
  const words = box instanceof HTMLTextAreaElement || (box instanceof HTMLInputElement && ['text', 'search'].includes(box.type))
  return words && !NOT_WORDS.includes(box.inputMode) && !box.closest('[data-no-mentions]') ? box : null
}

function read(box: Box) {
  const to = box.selectionStart
  const name = to !== null && to === box.selectionEnd && document.activeElement === box ? nameAtEnd(box.value.slice(0, to)) : null
  if (!name) return typed(box, null)
  const start = to! - name.length
  typed(box, {
    start,
    words: name.words,
    things: false,
    at: placeOf(box, start, to!),
    put: (choice) => {
      // A search looks for the name itself.
      const written = `${box.type === 'search' || box.enterKeyHint === 'search' ? '' : '@'}${choice.name}`
      const end = box.selectionStart ?? to!
      box.setRangeText(box.value[end] === ' ' ? written : `${written} `, start, end, 'end')
      box.dispatchEvent(new Event('input', { bubbles: true }))
    },
  })
}

const COPIED = [
  'fontFamily', 'fontSize', 'fontWeight', 'fontStyle', 'letterSpacing', 'lineHeight', 'textTransform', 'textIndent', 'tabSize',
  'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft', 'borderTopWidth', 'borderRightWidth', 'borderBottomWidth',
  'borderLeftWidth', 'wordBreak', 'overflowWrap',
] as const // prettier-ignore

/** Where on the screen a character of a box is, which the browser doesn't say: the same words laid out beside it do. */
function placeOf(box: Box, start: number, end: number): Written {
  const seen = box.getBoundingClientRect()
  const style = getComputedStyle(box)
  const copy = document.createElement('div')
  for (const name of COPIED) copy.style[name] = style[name]
  const lines = box instanceof HTMLTextAreaElement
  Object.assign(copy.style, {
    position: 'fixed', visibility: 'hidden', top: '0', left: '0', borderStyle: 'solid', boxSizing: 'border-box',
    width: lines ? `${box.offsetWidth}px` : 'max-content', whiteSpace: lines ? 'pre-wrap' : 'pre',
  }) // prettier-ignore
  const mark = document.createElement('span')
  const cursor = document.createElement('span')
  cursor.textContent = '\u200b'
  mark.textContent = '@'
  copy.append(box.value.slice(0, start), mark, box.value.slice(start + 1, end), cursor)
  document.body.append(copy)
  const right = seen.left + cursor.offsetLeft - box.scrollLeft
  // A name that has run on to another line counts from the cursor.
  const left = cursor.offsetTop > mark.offsetTop + mark.offsetHeight / 2 ? right : seen.left + mark.offsetLeft - box.scrollLeft
  const top = lines ? seen.top + cursor.offsetTop - box.scrollTop : seen.top
  const bottom = lines ? top + cursor.offsetHeight : seen.bottom
  copy.remove()
  return { left, right, top, bottom, followed: /^[^\n]*\S/.test(box.value.slice(end)) }
}

/** Starts watching; returns what stops it. */
export function inBoxes() {
  // What the box said before the change being made. A phone's keyboard sends no backspace key, only what changed.
  let was: { box: Box; text: string } | null = null
  const beforeInput = (e: Event) => {
    const box = boxOf(e.target)
    was = box && { box, text: box.value }
  }
  // Deleting any of a name deletes all of it, before the page hears of the change.
  const onChange = (e: Event) => {
    const box = boxOf(e.target)
    const before = was?.box === box ? was?.text : undefined
    was = null
    if (!box || before === undefined || (e as InputEvent).inputType?.startsWith('history')) return
    const left = leftOfPicked(before, box.value, box.selectionStart ?? 0)
    if (left) box.setRangeText('', ...left, 'end')
  }
  const onInput = (e: Event) => {
    const box = boxOf(e.target)
    if (box) read(box)
  }
  // Moving the cursor away from the name closes its list; moving it to one doesn't open it.
  const onMove = () => {
    const box = boxOf(document.activeElement)
    if (box && isTyping(box)) read(box)
  }
  const onLeave = (e: Event) => {
    if (e.target) typed(e.target, null)
  }
  document.addEventListener('beforeinput', beforeInput, true)
  document.addEventListener('input', onChange, true)
  document.addEventListener('input', onInput)
  document.addEventListener('selectionchange', onMove)
  document.addEventListener('focusout', onLeave)
  return () => {
    document.removeEventListener('beforeinput', beforeInput, true)
    document.removeEventListener('input', onChange, true)
    document.removeEventListener('input', onInput)
    document.removeEventListener('selectionchange', onMove)
    document.removeEventListener('focusout', onLeave)
  }
}
