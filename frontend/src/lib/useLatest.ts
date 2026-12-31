import { useEffect, useRef } from 'react'

/** The newest value, for a listener set up once that must not act on what it was set up with. */
export function useLatest<T>(value: T) {
  const latest = useRef(value)
  useEffect(() => {
    latest.current = value
  })
  return latest
}
