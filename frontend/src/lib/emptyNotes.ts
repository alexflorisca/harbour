import type { QueryClient } from '@tanstack/react-query'
import { api, type Item } from '../api'
import { getDraft } from './drafts'
import { forgetItem } from './recent'
import type { Template } from './template'
import { dropFromTidy } from './tidy'

/**
 * A note left with nothing in it is deleted, so pressing New note and then going elsewhere doesn't leave an
 * empty note behind. The same goes for a recipe or a receipt with nothing filled in. The server makes the final call; this only spares it a request for notes that clearly
 * have something in them.
 */

/** How many views (main page, side page) have each note open, so leaving one doesn't delete it from the other. */
const open = new Map<string, number>()

const CONTENT_TAGS = /<(img|video|audio|iframe|embed|object|hr|table)\b/i

function looksEmpty(item: Item, templates: Template[]) {
  if (item.kind !== 'note' || item.source !== 'manual' || item.trashed_at || item.pinned || item.icon) return false
  if (item.files?.length || item.reminders?.length || CONTENT_TAGS.test(item.body_html)) return false
  const title = item.title.trim()
  if (templates.some((t) => item.tags.includes(t.tag) && ['', `New ${t.tag}`].includes(title) && t.isBlank(item.body_html))) return true
  if (title) return false
  const text = new DOMParser().parseFromString(item.body_html, 'text/html').body.textContent ?? ''
  return !text.replace(/\u00a0/g, ' ').trim()
}

/** Call when a view opens a note; the returned function is called when it leaves. */
export function watchEmpty(qc: QueryClient, id: string, templates: Template[] = []) {
  open.set(id, (open.get(id) ?? 0) + 1)
  return () => {
    open.set(id, (open.get(id) ?? 1) - 1)
    // After this tick, so the editor's last save, sent as it closes, has been queued.
    setTimeout(() => void leave(qc, id, templates), 0)
  }
}

async function leave(qc: QueryClient, id: string, templates: Template[]) {
  // Let any save still on its way land first: the server checks the note as saved.
  for (let waited = 0; qc.isMutating({ mutationKey: ['save', id] }) > 0; waited += 250) {
    if (waited > 30_000) return
    await new Promise((r) => setTimeout(r, 250))
  }
  if ((open.get(id) ?? 0) > 0) return // opened again meanwhile
  if (getDraft(id)) return // text that hasn't reached the server yet
  if (qc.getMutationCache().find({ mutationKey: ['save', id], status: 'error' })) return // nor did something else written here
  const item = qc.getQueryData<Item>(['item', id])
  if (!item || !looksEmpty(item, templates)) return
  try {
    const { discarded } = await api.discardIfEmpty(id)
    if (!discarded) return
  } catch {
    return // offline or the server is down: an empty note left behind is harmless
  }
  forgetItem(id)
  dropFromTidy(qc, [id])
  qc.removeQueries({ queryKey: ['item', id] })
  qc.invalidateQueries({ queryKey: ['items'] })
  qc.invalidateQueries({ queryKey: ['stats'] })
  qc.invalidateQueries({ queryKey: ['notebooks'] })
  qc.invalidateQueries({ queryKey: ['tags'] })
}
