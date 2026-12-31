/** The modules built into this app, and what they add, gathered for the places that show it. */

import { useQuery } from '@tanstack/react-query'
import { ListChecks, ShoppingCart, Users } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { api, type Capabilities, type ClipResult } from './api'
import { addOverKinds } from './lib/over'
import type { AppModule, NavLink, NotebookKey } from './module'

// Imported eagerly, so modules are part of the main bundle: the Android app loads the UI from the server, and a
// chunk fetched later can be gone after the next build.
const found = import.meta.glob<{ default: AppModule }>('../../modules/*/frontend/index.tsx', { eager: true })

export const modules: AppModule[] = Object.keys(found)
  .sort()
  .map((path) => found[path].default)

addOverKinds(modules.flatMap((m) => Object.keys(m.over ?? {})))

/** Modules that can be turned off in Settings. */
export const optionalModules = modules.filter((m) => m.optional)

/** The app's own pages that sit among the modules' in the sidebar's groups. */
export const CORE_LINKS: NavLink[] = [
  { icon: ListChecks, label: 'Tasks', to: '/tasks', position: 0, group: 'Daily', home: { row: 'Daily', position: 0 }, rail: true },
  { icon: Users, label: 'Contacts', to: '/contacts', position: 7, group: 'Daily', home: false },
  { icon: ShoppingCart, label: 'Shopping', to: '/shopping', position: 21, group: 'Life', home: false, rail: true },
]

/** What a set of modules adds, gathered by kind. */
function gather(from: AppModule[]) {
  return {
    modules: from,
    pages: from.flatMap((m) => m.pages ?? []),
    links: [...CORE_LINKS, ...from.flatMap((m) => m.links ?? [])].sort((a, b) => (a.position ?? 0) - (b.position ?? 0)),
    newKinds: from.flatMap((m) => m.newKinds ?? []),
    addLinks: from.flatMap((m) => m.addLinks ?? []),
    itemLayouts: from.flatMap((m) => m.itemLayouts ?? []),
    listHeaders: from.flatMap((m) => m.listHeaders ?? []),
    shoppingIn: from.find((m) => m.shoppingIn)?.shoppingIn,
  }
}

/** Every page any module has, on or off: for naming pages in history. */
export const pages = gather(modules).pages

const OFF_KEY = 'modules-off'

/** The modules turned on, and what they add. The last list of modules turned off is kept on the device, so that
 * a module that's off doesn't flash into view while settings load. */
export function useModules() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const fromServer = caps.data?.modules_off
  const key = fromServer ? fromServer.join(',') : (localStorage.getItem(OFF_KEY) ?? '')
  useEffect(() => {
    if (fromServer) localStorage.setItem(OFF_KEY, fromServer.join(','))
  }, [fromServer])
  return useMemo(() => {
    const off = key.split(',')
    return gather(modules.filter((m) => !m.optional || !off.includes(m.name)))
  }, [key])
}

/** The id of a notebook a module keeps, once the server has made it. */
export const notebookId = (caps: Capabilities | undefined, key: NotebookKey | undefined): string | null =>
  (key && caps?.[key]) || null

export function clipLabel(saved: ClipResult): string | null {
  for (const m of modules) {
    const label = m.clipLabel?.(saved)
    if (label) return label
  }
  return null
}
