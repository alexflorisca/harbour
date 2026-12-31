import { Capacitor } from '@capacitor/core'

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
