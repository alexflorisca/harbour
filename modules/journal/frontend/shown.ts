import { useState } from 'react'

const KEY = 'harbour.journal.shown'

/** Whether the journal was last left shown on this device. */
export function isShown() {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

/** Whether the journal is shown: as it was last left on this device, and hidden until it's first shown. */
export function useShown(): [boolean, (shown: boolean) => void] {
  const [shown, setShown] = useState(isShown)
  return [
    shown,
    (next) => {
      setShown(next)
      try {
        if (next) localStorage.setItem(KEY, '1')
        else localStorage.removeItem(KEY)
      } catch {
        /* private mode: the choice lasts until the page is left */
      }
    },
  ]
}
