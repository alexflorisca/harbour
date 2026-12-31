/** The small menu that's open, for Android's back button to close before anything else. */
let shut: (() => void) | null = null

/** Remembers how to close a menu while it's open. Call what it returns once it has gone. */
export function menuOpened(close: () => void): () => void {
  shut = close
  return () => {
    if (shut === close) shut = null
  }
}

/** Closes the open menu, or returns false when there is none. */
export function closeMenu(): boolean {
  const close = shut
  close?.()
  return !!close
}
