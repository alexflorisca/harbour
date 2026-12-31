import { useSyncExternalStore } from 'react'

// Matches Tailwind's md breakpoint: below it the app shows one pane at a time.
// Made when first asked, so tests without a window can import what uses this.
let made: MediaQueryList | undefined
const query = () => (made ??= window.matchMedia('(max-width: 767px)'))

const subscribe = (cb: () => void) => {
  query().addEventListener('change', cb)
  return () => query().removeEventListener('change', cb)
}

export function useIsMobile(): boolean {
  return useSyncExternalStore(subscribe, () => query().matches)
}
