import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { EntityPage, Item, Notebook } from '../api'
import { useHistorySteps } from '../lib/history'
import { recentItems } from '../lib/recent'
import { takesText, useKeydown } from '../lib/useKeydown'
import { pages } from '../modules'
import { keys, MAC } from '../lib/keys'

const PAGES: Record<string, string> = {
  '/home': 'Home',
  '/tasks': 'Tasks',
  '/shopping': 'Shopping',
  '/settings': 'Settings',
  '/ask': 'Ask',
  '/contacts': 'Contacts',
  '/notebooks': 'Notebooks',
  '/duplicates': 'Duplicates',
  '/tidy': 'Organise',
  ...Object.fromEntries(pages.flatMap((p) => (p.name ? [[p.path, p.name]] : []))),
}

const VIEWS: Record<string, string> = { pinned: 'Pinned', notes: 'Notes', drive: 'Drive', trash: 'Trash' }

/** A page's name for the buttons' hover text, from what's already loaded. */
export function pageName(url: string, qc: QueryClient): string {
  const { pathname, searchParams: p } = new URL(url, window.location.origin)
  if (PAGES[pathname]) return PAGES[pathname]
  if (pathname.startsWith('/about/')) {
    const id = pathname.slice('/about/'.length)
    return qc.getQueryData<EntityPage>(['entity', id])?.name ?? 'About'
  }
  const item = p.get('item')
  if (item) {
    const title = qc.getQueryData<Item>(['item', item])?.title ?? recentItems().find((r) => r.id === item)?.title
    return title || 'Untitled'
  }
  if (p.get('q')) return `Search “${p.get('q')}”`
  const notebook = p.get('notebook')
  if (notebook) return qc.getQueryData<Notebook[]>(['notebooks'])?.find((n) => n.id === notebook)?.name ?? 'Notebook'
  if (p.get('tag')) return `#${p.get('tag')}`
  return VIEWS[p.get('view') ?? ''] ?? 'All notes'
}

/** Back and forward, with ⌥← and ⌥→, or ⌘← and ⌘→ (Ctrl on Windows and Linux). */
export default function HistoryButtons() {
  const qc = useQueryClient()
  const { canBack, canForward, back, forward, goBack, goForward } = useHistorySteps()

  useKeydown((e) => {
    // In text ⌥ and an arrow moves by word and ⌘ and an arrow to the line's end, so both are left alone while typing.
    const alt = e.altKey && !e.metaKey && !e.ctrlKey
    const mod = !e.altKey && (MAC ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey)
    if (!(alt || mod) || e.shiftKey || takesText(e.target)) return
    if (e.key === 'ArrowLeft' && canBack) goBack()
    else if (e.key === 'ArrowRight' && canForward) goForward()
    else return
    e.preventDefault()
  })

  const button = 'rounded-lg p-2.5 text-faint hover:bg-raised hover:text-ink disabled:opacity-30 disabled:hover:bg-transparent md:p-1'
  return (
    <div className="ml-auto flex items-center">
      <button
        onClick={goBack}
        disabled={!canBack}
        title={canBack ? `Back to ${back ? pageName(back, qc) : 'the last page'} (${keys('⌘←')} or ${keys('⌥←')})` : 'Back'}
        aria-label="Back"
        className={button}
      >
        <ChevronLeft size={17} />
      </button>
      <button
        onClick={goForward}
        disabled={!canForward}
        title={canForward && forward ? `Forward to ${pageName(forward, qc)} (${keys('⌘→')} or ${keys('⌥→')})` : 'Forward'}
        aria-label="Forward"
        className={button}
      >
        <ChevronRight size={17} />
      </button>
    </div>
  )
}
