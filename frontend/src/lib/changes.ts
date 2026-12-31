/** Tells the app's other open windows that the library changed, so their lists show it straight away rather than
 * when they're next focused. The clipper's window saves pages while the main window may stay in view beside it, and
 * the Chrome extension sends the same message into open Harbour tabs. */
const CHANNEL = 'harbour-changes'

export function announceChange() {
  try {
    const ch = new BroadcastChannel(CHANNEL)
    ch.postMessage('items')
    ch.close()
  } catch {
    // Without BroadcastChannel the other windows still refresh when focused.
  }
}

export function onChange(handle: () => void): () => void {
  if (typeof BroadcastChannel === 'undefined') return () => {}
  const ch = new BroadcastChannel(CHANNEL)
  ch.onmessage = () => handle()
  return () => ch.close()
}
