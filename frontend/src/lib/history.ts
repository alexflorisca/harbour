import { useEffect, useSyncExternalStore } from 'react'
import { useLocation, useNavigate, useNavigationType } from 'react-router-dom'

/** The addresses visited in this tab, by their place in the browser's history, so the back and forward buttons
 * can say where they lead. */
interface Trail {
  urls: string[]
  at: number
}

const KEY = 'recall.trail'
let trail: Trail = load()
const listeners = new Set<() => void>()

function load(): Trail {
  try {
    const t = JSON.parse(sessionStorage.getItem(KEY) ?? '')
    if (Array.isArray(t.urls) && typeof t.at === 'number') return t
  } catch {
    // Nothing saved yet.
  }
  return { urls: [], at: 0 }
}

function set(next: Trail) {
  trail = next
  sessionStorage.setItem(KEY, JSON.stringify(next))
  listeners.forEach((l) => l())
}

/** Keeps the trail in step with the address. Call once, high in the app. */
export function useTrackHistory() {
  const location = useLocation()
  const type = useNavigationType()
  useEffect(() => {
    // React Router numbers each history entry, which says where a back or forward step landed.
    const at = (window.history.state as { idx?: number } | null)?.idx ?? 0
    const url = location.pathname + location.search
    const urls = type === 'PUSH' ? trail.urls.slice(0, at) : [...trail.urls]
    urls[at] = url
    set({ urls, at })
  }, [location, type])
}

export function useHistorySteps() {
  const now = useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => trail,
  )
  const navigate = useNavigate()
  // A step back past the first page of this tab would leave the app.
  return {
    canBack: now.at > 0,
    canForward: now.at + 1 < now.urls.length,
    back: now.urls[now.at - 1] ?? null,
    forward: now.urls[now.at + 1] ?? null,
    goBack: () => navigate(-1),
    goForward: () => navigate(1),
  }
}
