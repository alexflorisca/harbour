import { useEffect, useState } from 'react'
import { takesText } from './useKeydown'

/**
 * Gives the focus back to the row or button that had it when a sheet opened, so the keys carry on from there once it
 * closes. Not to a box for typing, which would bring a phone's keyboard up, nor away from anything focused since.
 */
export function useGiveBack(panel: HTMLElement | null) {
  const [before] = useState(() => document.activeElement as HTMLElement | null)
  useEffect(
    () => () => {
      const now = document.activeElement
      if (!before?.isConnected || takesText(before) || (now && now !== document.body && !panel?.contains(now))) return
      before.focus({ preventScroll: true })
    },
    [panel, before],
  )
}
