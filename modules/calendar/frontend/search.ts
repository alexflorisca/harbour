import { CalendarDays, Luggage } from 'lucide-react'
import { recordDate } from '@/lib/records'
import { loaded, says } from '@/lib/search'
import type { SearchPlace } from '@/module'
import { api, type Trip } from './api'
import { iso } from './dates'
import { tripsKey } from './offline'
import { tripDays, tripPage, tripWait } from './tripWords'

const events: SearchPlace = {
  id: 'calendar',
  label: 'Calendar',
  icon: CalendarDays,
  on: (page) => page.pathname === '/calendar',
  find: async (q, { limit }) =>
    q ? (await api.search(q, limit)).map((e) => ({ id: `event:${e.id}`, title: e.title, note: recordDate(e.date), to: e.link })) : [],
}

const trips: SearchPlace = {
  id: 'trips',
  label: 'Trips',
  icon: Luggage,
  on: (page) => page.pathname === '/trips',
  find: async (q, { qc, limit }) => {
    const now = new Date()
    const all = await loaded(qc, tripsKey, api.trips)
    const over = (t: Trip) => t.last < iso(now)
    // As on the page: the next one first, then the latest of those over.
    return [...all.filter((t) => !over(t)), ...all.filter(over).reverse()]
      .filter((t) => says(q, t.title, tripDays(t, now)))
      .slice(0, limit)
      .map((t) => ({ id: `trip:${t.id}`, title: t.title, detail: tripDays(t, now), note: tripWait(t, now), to: tripPage(t) }))
  },
}

export const search = [events, trips]
