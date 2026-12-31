import { useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { ListParams } from '../api'
import { readOver } from './over'
import { useSplitNavigate } from './split'

export type View = 'all' | 'pinned' | 'notes' | 'drive' | 'trash'

interface NavState {
  view: View
  notebook: string | null
  tag: string | null
  q: string
  item: string | null
  /** The Drive folder being browsed, when view is 'drive'. */
  folder: string | null
  /** Unset means the default: best match for a search, last edited otherwise. */
  sort: Sort | null
  /** The open item fills the screen, with the sidebar and list out of the way. Set when something is just made. */
  focus: boolean
}

export type Sort = 'updated' | 'created' | 'oldest' | 'title'

// Notes covers everything you added yourself: typed notes, uploaded files and voice memos.
const KIND_FOR_VIEW: Partial<Record<View, string>> = { notes: 'note,document,audio' }

export type Nav = ReturnType<typeof useNav>

/** Navigation lives in the URL so every view can be bookmarked and the back button works. */
export function useNav() {
  const [params] = useSearchParams()
  // A click marked to open side by side (Shift, or the right-click menu) opens the side page instead.
  const navigate = useSplitNavigate()
  const state: NavState = {
    // Old links to the Documents and Voice memos views land on Notes, which now holds them.
    view: ['documents', 'audio'].includes(params.get('view') ?? '') ? 'notes' : (params.get('view') as View) || 'all',
    notebook: params.get('notebook'),
    tag: params.get('tag'),
    q: params.get('q') ?? '',
    item: params.get('item'),
    folder: params.get('folder'),
    sort: params.get('sort') as Sort | null,
    focus: params.get('focus') === '1',
  }

  // Always targets the main page: setSearchParams would keep the current path, trapping you on /settings.
  const go = useCallback(
    (next: Partial<NavState>, opts: { replace?: boolean } = {}) => {
      // What is open over the page stays with the page.
      const sp = readOver(params).own
      // Focus belongs to the item it was set for, so any other move leaves it.
      sp.delete('focus')
      for (const [k, v] of Object.entries(next)) {
        if (k === 'focus') {
          if (v) sp.set('focus', '1')
        } else if (v === null || v === undefined || v === '' || (k === 'view' && v === 'all')) sp.delete(k)
        else sp.set(k, String(v))
      }
      const search = sp.toString()
      navigate({ pathname: '/', search: search ? `?${search}` : '' }, { replace: opts.replace })
    },
    [params, navigate],
  )

  const listParams: ListParams = {
    q: state.q || undefined,
    kind: KIND_FOR_VIEW[state.view],
    notebook_id: state.notebook ?? undefined,
    tag: state.tag ?? undefined,
    trashed: state.view === 'trash' || undefined,
    pinned: state.view === 'pinned' || undefined,
    source: state.view === 'drive' ? 'drive' : state.view === 'notes' ? 'local' : undefined,
    sort: state.sort ?? undefined,
  }

  return { ...state, go, listParams }
}
