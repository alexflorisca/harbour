import type { Capabilities } from '../api'
import type { Nav } from '../lib/nav'
import type { AppModule } from '../module'

/** Somewhere G and a letter goes. */
export interface Place {
  key: string
  label: string
  run: () => void
}

interface Going {
  nav: Pick<Nav, 'go'>
  caps: Capabilities | undefined
  modules: AppModule[]
  /** Opens a core page or a module by name. */
  goTo: (place: string) => void
  openSettings: () => void
}

/** Where G and a letter can go, in the sidebar's usual order: only what's turned on. */
export function placesToGo({ nav, caps, modules, goTo, openSettings }: Going): Place[] {
  const list = (view: 'all' | 'notes' | 'drive') => () =>
    nav.go({ view, notebook: null, tag: null, item: null, q: '', folder: null })
  const links = modules
    .flatMap((m) => {
      const link = m.links?.[0]
      return link?.key ? [{ key: link.key, label: link.label, run: () => goTo(m.name), position: link.position ?? 0 }] : []
    })
    .sort((a, b) => a.position - b.position)
  return [
    { key: 'h', label: 'Home', run: () => goTo('home') },
    ...(caps?.ask ? [{ key: 'a', label: 'Ask', run: () => goTo('ask') }] : []),
    { key: 't', label: 'Tasks', run: () => goTo('tasks') },
    { key: 'y', label: 'Shopping', run: () => goTo('shopping') },
    ...links,
    { key: 'l', label: 'All items', run: list('all') },
    { key: 'n', label: 'Notes', run: list('notes') },
    { key: 'b', label: 'Notebooks', run: () => goTo('notebooks') },
    ...(caps?.gdrive_connected ? [{ key: 'd', label: 'Google Drive', run: list('drive') }] : []),
    { key: 'o', label: 'Contacts', run: () => goTo('contacts') },
    { key: 's', label: 'Settings', run: openSettings },
  ]
}
