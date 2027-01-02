import type { QueryClient } from '@tanstack/react-query'
import type { Item, ListItem, ListParams, ListResult } from '../api'

const sorts: Record<string, (a: ListItem, b: ListItem) => number> = {
  updated: (a, b) => b.updated_at.localeCompare(a.updated_at),
  created: (a, b) => b.created_at.localeCompare(a.created_at),
  oldest: (a, b) => a.created_at.localeCompare(b.created_at),
  title: (a, b) => a.title.localeCompare(b.title),
}

/** A note as a list shows it. */
export function rowOf(item: Item): ListItem {
  const file = item.files.find((f) => f.role === 'original')
  return {
    id: item.id,
    kind: item.kind,
    title: item.title,
    icon: item.icon,
    summary: item.summary,
    status: item.status,
    pinned: item.pinned,
    notebook_id: item.notebook_id,
    notebook_name: item.notebook_name,
    source: item.source,
    created_at: item.created_at,
    updated_at: item.updated_at,
    preview: item.preview ?? item.body_text.slice(0, 200),
    snippet: null,
    match: null,
    tags: item.tags,
    file: file ? { id: file.id, mime: file.mime, url: file.url } : null,
    drive: item.drive ? { id: item.drive.id, mime: item.drive.mime, can_edit: item.drive.can_edit } : null,
    email: item.email,
    receipt: item.receipt,
  }
}

/** Whether a list narrowed by `p` shows this row, as the server decides it. */
export function belongs(row: ListItem, p: ListParams): boolean {
  const local = row.source !== 'drive' && row.source !== 'gmail'
  if (p.trashed) return false
  if (p.notebook_id && row.notebook_id !== p.notebook_id) return false
  if (p.tag && !row.tags.some((t) => t.toLowerCase() === p.tag!.toLowerCase())) return false
  if (p.pinned && !row.pinned) return false
  if (p.kind && !p.kind.split(',').includes(row.kind)) return false
  if (p.source === 'local' ? !local : p.source ? row.source !== p.source : !local && !p.q && !p.notebook_id && !p.tag && !p.pinned)
    return false
  return true
}

export const inOrder = (rows: ListItem[], p: ListParams) =>
  [...rows].sort((a, b) => (p.q ? 0 : Number(b.pinned) - Number(a.pinned)) || (sorts[p.sort ?? 'updated'] ?? sorts.updated)(a, b))

/** A list made from what is on the device: the rows of lists already loaded, and the notes downloaded. A search
 * finds notes that have every word, in the title or the text. */
export function savedRows(qc: QueryClient, p: ListParams): ListResult {
  const rows = new Map<string, ListItem>()
  const words = (p.q ?? '').toLowerCase().split(/\s+/).filter(Boolean)
  const has = (...text: (string | undefined)[]) => {
    const all = text.join('\n').toLowerCase()
    return words.every((w) => all.includes(w))
  }
  for (const [key, list] of qc.getQueriesData<ListResult>({ queryKey: ['items'] })) {
    if (!Array.isArray(list?.items) || (key[1] as ListParams | undefined)?.trashed) continue
    for (const r of list.items) if (belongs(r, p) && has(r.title, r.preview)) rows.set(r.id, r)
  }
  for (const [key, item] of qc.getQueriesData<Item>({ queryKey: ['item'] })) {
    if (key.length !== 2 || !item) continue
    const row = rowOf(item)
    if (!item.trashed_at && belongs(row, p) && has(item.title, item.body_text, item.extracted_text)) rows.set(row.id, row)
    else rows.delete(item.id)
  }
  return { items: inOrder([...rows.values()], p), hit_markers: ['', ''], corrected: null }
}
