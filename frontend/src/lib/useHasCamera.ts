import { useSyncExternalStore } from 'react'
import { canScan } from './scanner'

// Worked by touch first: a phone or tablet, whose camera can be pointed at a page. A computer with a touch screen isn't.
let made: MediaQueryList | undefined
const query = () => (made ??= window.matchMedia('(pointer: coarse)'))

const subscribe = (cb: () => void) => {
  query().addEventListener('change', cb)
  return () => query().removeEventListener('change', cb)
}

/** Whether adding a page is called “Scan” here, as on phones and tablets, or “Upload”, as on a computer. */
export function useHasCamera(): boolean {
  return useSyncExternalStore(subscribe, () => canScan || query().matches)
}
