import { startTransition, useLayoutEffect, useState, type ReactNode } from 'react'
import { NavigationType, Router as BaseRouter, UNSAFE_createBrowserHistory as createBrowserHistory } from 'react-router-dom'
import { HOME, startMove } from '../lib/pageMotion'

const history = createBrowserHistory({ v5Compat: true })

/** Has the app open at an address rather than on Home, which is a step back from it. For before the app is drawn. Returns false
 * for an address outside it. */
export function openAt(to: string, state?: unknown): boolean {
  if (!/^\/(?!\/)/.test(to)) return false
  history.replace(HOME)
  if (to !== HOME) history.push(to, state)
  return true
}

/** Home is the starting screen: opening the app at its bare address lands there. Later visits to "/" (All items) don't.
 * For before the app is drawn, or that list would show for a moment first. */
export function startAtHome() {
  if (history.location.pathname === '/' && !history.location.search) history.replace(HOME)
}

/** React Router's BrowserRouter, which starts the motion to the next page (lib/pageMotion.ts) before drawing it. */
export function Router({ children }: { children: ReactNode }) {
  const [state, setState] = useState({ action: history.action, location: history.location })

  useLayoutEffect(() => {
    let last = history.location
    let callOff = () => {}
    // Safari's swipe back has already drawn the move.
    let drawn = false
    const onPop = (e: PopStateEvent) => (drawn = !!e.hasUAVisualTransition)
    window.addEventListener('popstate', onPop, true)
    const stop = history.listen(({ action, location }) => {
      const still =
        action === NavigationType.Replace ||
        (action === NavigationType.Pop && drawn) ||
        (action === NavigationType.Push && !!location.state?.still)
      const from = last
      drawn = false
      last = location
      callOff()
      callOff = startMove({ from, to: location, still }, () => startTransition(() => setState({ action, location })))
    })
    return () => {
      callOff()
      stop()
      window.removeEventListener('popstate', onPop, true)
    }
  }, [])

  return (
    <BaseRouter location={state.location} navigationType={state.action} navigator={history}>
      {children}
    </BaseRouter>
  )
}
