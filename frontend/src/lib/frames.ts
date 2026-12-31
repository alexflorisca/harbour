type Listeners = { [K in keyof HTMLElementEventMap]?: (e: HTMLElementEventMap[K]) => void }

/**
 * Listens on `root` and inside the same-origin frames in it, now and as they load. A frame (an email's body) keeps
 * its events to itself, so a gesture on the page around it would otherwise stop at its edge. The listeners may call
 * preventDefault. Returns what stops listening.
 */
export function listenThroughFrames(root: HTMLElement, listeners: Listeners) {
  const targets = new Set<HTMLElement | Document>()
  const listen = (target: HTMLElement | Document) => {
    targets.add(target)
    for (const [type, fn] of Object.entries(listeners)) target.addEventListener(type, fn as EventListener, { passive: false })
  }
  const listenInFrame = (frame: HTMLIFrameElement) => {
    // Null for a frame from another site, which can't be listened to.
    if (frame.contentDocument) listen(frame.contentDocument)
  }
  // `load` doesn't bubble, but it can be caught on the way down.
  const onLoad = (e: Event) => {
    if (e.target instanceof HTMLIFrameElement) listenInFrame(e.target)
  }
  listen(root)
  root.querySelectorAll('iframe').forEach(listenInFrame)
  root.addEventListener('load', onLoad, true)
  return () => {
    root.removeEventListener('load', onLoad, true)
    targets.forEach((target) => {
      for (const [type, fn] of Object.entries(listeners)) target.removeEventListener(type, fn as EventListener)
    })
  }
}
