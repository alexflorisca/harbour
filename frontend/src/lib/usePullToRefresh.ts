import { useEffect, useRef, useState } from 'react'

/** How far the indicator must be pulled, in pixels, for letting go to refresh. */
export const PULL_THRESHOLD = 64
const MAX_PULL = 110
// The indicator moves at half the finger's speed, so the pull feels like it has some resistance.
const RESISTANCE = 0.5

/**
 * Pull down from the top of a scroll container to refresh. Touch only: a mouse never fires these events.
 * `pull` is how far the indicator is pulled down; `dragging` is whether a finger is still on it.
 */
export function usePullToRefresh<T extends HTMLElement>(onRefresh: () => Promise<unknown>) {
  const ref = useRef<T>(null)
  const [pull, setPull] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const refresh = useRef(onRefresh)
  useEffect(() => {
    refresh.current = onRefresh
  })

  useEffect(() => {
    const el = ref.current
    if (!el) return
    let startY: number | null = null
    let distance = 0
    let busy = false

    const reset = () => {
      startY = null
      distance = 0
      setDragging(false)
      setPull(0)
    }
    const onStart = (e: TouchEvent) => {
      if (busy || el.scrollTop > 0 || e.touches.length > 1) return
      // Something being dragged into place, such as a button on Home, isn't a pull.
      if ((e.target as Element).closest('[data-drags]')) return
      startY = e.touches[0].clientY
    }
    const onMove = (e: TouchEvent) => {
      if (startY === null) return
      const dy = e.touches[0].clientY - startY
      if (dy <= 0 || el.scrollTop > 0) {
        // Scrolling up into the list instead: let it scroll normally until the finger lifts.
        if (distance === 0) startY = null
        else reset()
        return
      }
      // Without this the WebView's own overscroll would scroll or bounce the page too.
      e.preventDefault()
      const next = Math.min(MAX_PULL, dy * RESISTANCE)
      distance = next
      setDragging(true)
      setPull(distance)
    }
    const onEnd = async () => {
      if (startY === null) return
      if (distance < PULL_THRESHOLD) return reset()
      startY = null
      busy = true
      setDragging(false)
      setRefreshing(true)
      setPull(PULL_THRESHOLD)
      try {
        await refresh.current()
      } finally {
        busy = false
        setRefreshing(false)
        reset()
      }
    }

    el.addEventListener('touchstart', onStart, { passive: true })
    el.addEventListener('touchmove', onMove, { passive: false })
    el.addEventListener('touchend', onEnd)
    el.addEventListener('touchcancel', reset)
    return () => {
      el.removeEventListener('touchstart', onStart)
      el.removeEventListener('touchmove', onMove)
      el.removeEventListener('touchend', onEnd)
      el.removeEventListener('touchcancel', reset)
    }
  }, [])

  return { ref, pull, dragging, refreshing }
}
