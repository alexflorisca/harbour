import { onlineManager } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'

/**
 * Whether Harbour can be reached: the device may be offline, or online with the server down, restarting, or the
 * tailnet off. Either way the queries are told they're offline, so pages keep showing what they have and wait,
 * rather than failing, and carry on once Harbour answers.
 */
export type Reach = 'ok' | 'offline' | 'unreachable'

let online = typeof navigator === 'undefined' || navigator.onLine !== false
let unreachable = false
/** Losing touch for a moment is ordinary: a phone just picked up takes a few seconds to get its connection (and its VPN)
 * back. Pages wait at once, but nobody is told until it has lasted this long with the app in front of them. */
export const PATIENCE_MS = 10_000
let lasting = false
let patience: ReturnType<typeof setTimeout> | undefined
let tellQueries: ((online: boolean) => void) | undefined
const listeners = new Set<() => void>()

export const reach = (): Reach => (!online ? 'offline' : unreachable ? 'unreachable' : 'ok')

const tell = () => listeners.forEach((l) => l())

/** Starts counting again how long Harbour has been out of reach, while someone is looking. */
function count() {
  clearTimeout(patience)
  lasting = false
  if (reach() === 'ok' || (typeof document !== 'undefined' && document.visibilityState === 'hidden')) return
  patience = setTimeout(() => {
    lasting = true
    tell()
  }, PATIENCE_MS)
}

function changed(change: () => void) {
  const before = reach()
  change()
  if (reach() === before) return
  // Going from offline to unreachable is still the same wait.
  if (before === 'ok' || reach() === 'ok') count()
  tellQueries?.(reach() === 'ok')
  tell()
}

/** Noted by every request: whether it got any answer at all. */
export const noteReached = (answered: boolean) => changed(() => (unreachable = !answered))

/** Called once, when the app starts. */
export function watchReach() {
  onlineManager.setEventListener((setOnline) => {
    tellQueries = setOnline
    const on = () => changed(() => (online = true))
    const off = () => changed(() => (online = false))
    const looked = () => {
      count()
      tell()
    }
    window.addEventListener('online', on)
    window.addEventListener('offline', off)
    document.addEventListener('visibilitychange', looked)
    return () => {
      window.removeEventListener('online', on)
      window.removeEventListener('offline', off)
      document.removeEventListener('visibilitychange', looked)
    }
  })
  onlineManager.setOnline(reach() === 'ok')
  count()
}

export function onReachChange(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

export const useReach = (): Reach => useSyncExternalStore(onReachChange, reach)

/** The same, but 'ok' until it has lasted: for anything that tells someone about it. */
export const useLostTouch = (): Reach => useSyncExternalStore(onReachChange, () => (lasting ? reach() : 'ok'), () => 'ok')
