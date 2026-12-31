import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import type { Capabilities } from '../api'
import type { Nav } from '../lib/nav'
import { addressIn, pageShown, quickTaps, type QuickAction } from '../lib/quickActions'
import { useLatest } from '../lib/useLatest'
import { modules, notebookId, useModules } from '../modules'

/** Acts on the phone's app shortcuts and home screen widgets. */
export function useQuickActions(run: (action: QuickAction) => void) {
  const latest = useLatest(run)
  useEffect(() => quickTaps.on((t) => latest.current(t.action)), [latest])
  // After a tap the app covers the page it was left on until the one asked for is up.
  const location = useLocation()
  useEffect(pageShown, [location])
}

const CORE_PLACES = ['home', 'tasks', 'shopping', 'ask', 'notebooks', 'contacts']

/** The address a tap leads to, or null when it isn't one: something to do, or a module that's turned off. */
export function addressOf(action: QuickAction, caps: Capabilities): string | null {
  if (!action.startsWith('go.')) return addressIn(action)
  const place = action.slice(3)
  if (CORE_PLACES.includes(place)) return `/${place}`
  const module = modules.find((m) => m.name === place)
  if (!module || (module.optional && caps.modules_off.includes(module.name))) return null
  const link = module.links?.[0]
  const notebook = notebookId(caps, link?.notebook)
  return notebook ? `/?${new URLSearchParams({ notebook })}` : (link?.to ?? null)
}

/** Opens where a widget's page button points: one of the core pages, or a module's sidebar link (its notebook, or else its page). */
export function useGoTo(nav: Nav, caps: Capabilities | undefined) {
  const navigate = useNavigate()
  const { modules: modulesOn } = useModules()
  return (place: string) => {
    if (CORE_PLACES.includes(place)) return navigate(`/${place}`)
    const module = modules.find((m) => m.name === place)
    // A widget can still have a shortcut to a module that's been turned off since.
    if (module?.optional && !modulesOn.includes(module)) {
      navigate('/home')
      return toast(`${module.optional.label} is turned off`, {
        description: 'You can turn it back on in Settings.',
        action: { label: 'Settings', onClick: () => navigate('/settings?tab=modules') },
      })
    }
    const link = module?.links?.[0]
    if (!link) return
    const notebook = notebookId(caps, link.notebook)
    if (notebook) nav.go({ view: 'all', notebook, tag: null, item: null, q: '', folder: null })
    else if (link.to) navigate(link.to)
  }
}
