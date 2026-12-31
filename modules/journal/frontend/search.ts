import { BookHeart } from 'lucide-react'
import type { SearchPlace } from '@/module'
import { api } from './api'
import { dayName } from './days'
import { isShown } from './shown'

// Few enough that the word found is still in sight on a phone, beside the date.
const AROUND = 14

/** The words around the first one found. */
export function around(text: string, q: string): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  const at = flat.toLowerCase().indexOf(q.toLowerCase().split(/\s+/)[0])
  const from = at > AROUND ? flat.indexOf(' ', at - AROUND) + 1 : 0
  return `${from ? '…' : ''}${flat.slice(from, from + 200)}`
}

/** Entries are found only from the journal's own page, and only while it's shown. */
export const search: SearchPlace = {
  id: 'journal',
  label: 'Journal',
  icon: BookHeart,
  private: true,
  on: (page) => page.pathname === '/journal' && isShown(),
  find: async (q, { limit }) => {
    if (!q) return []
    const { entries } = await api.entries(limit, q)
    const today = new Date().toLocaleDateString('sv')
    return entries.map((e) => ({ id: `entry:${e.id}`, title: around(e.text, q), note: dayName(e.day, today), to: `/journal?entry=${e.id}` }))
  },
}
