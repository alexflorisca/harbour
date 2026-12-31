import { Capacitor } from '@capacitor/core'
import { takesText } from './useKeydown'

/** An iPhone or iPad, in the app or Safari. An iPad's Safari says it's a Mac, so there only the app is known. */
const ios = Capacitor.getPlatform() === 'ios' || /iPhone|iPad/.test(navigator.userAgent)

/** Whether a PDF can be shown in a frame. An iPhone says it can, but shows only the first page, which doesn't scroll. */
export const hasPdfViewer = navigator.pdfViewerEnabled && !ios

/** Stops iOS zooming in on any box with small text as it is typed in, which leaves the page zoomed. Pinching still zooms in
 * Safari, which doesn't let a page forbid that. Other browsers would, so they aren't told. */
export function keepSizeWhileTyping() {
  const viewport = document.querySelector<HTMLMetaElement>('meta[name="viewport"]')
  if (ios && viewport) viewport.content += ', maximum-scale=1'
}

/** Opens a date or time box's own picker, from a tap. On iOS `showPicker` does nothing, and focusing the box opens it. */
export function openPicker(input: HTMLInputElement) {
  if (!ios) return input.showPicker()
  input.blur()
  input.focus()
}

/** Room left under the line being typed on. */
const UNDER_CARET = 24

/** Brings what is being typed in into sight when the page gets shorter, as it does in the app when the keyboard comes up.
 * Safari keeps its page's height and does this itself. */
export function keepCaretInSight() {
  if (!ios || !Capacitor.isNativePlatform()) return
  let last = window.innerHeight
  window.addEventListener('resize', () => {
    const shorter = window.innerHeight < last
    last = window.innerHeight
    if (shorter) showCaret()
  })
}

function showCaret() {
  const el = document.activeElement as HTMLElement | null
  if (!el || !takesText(el)) return
  const selection = window.getSelection()
  if (!el.isContentEditable || !selection?.rangeCount) return el.scrollIntoView({ block: 'nearest' })
  const { focusNode } = selection
  const line = focusNode instanceof HTMLElement ? focusNode : focusNode?.parentElement
  // An empty line has no box of its own for the caret.
  const caret = [...selection.getRangeAt(0).getClientRects()].at(-1) ?? line?.getBoundingClientRect()
  let scroller = el.parentElement
  while (scroller && !/auto|scroll/.test(getComputedStyle(scroller).overflowY)) scroller = scroller.parentElement
  if (!caret || !scroller) return
  const hidden = caret.bottom + UNDER_CARET - Math.min(scroller.getBoundingClientRect().bottom, window.innerHeight)
  if (hidden > 0) scroller.scrollBy({ top: hidden })
}
