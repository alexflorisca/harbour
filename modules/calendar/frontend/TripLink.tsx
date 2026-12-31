import { format, parseISO } from 'date-fns'
import { ChevronRight, Luggage } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Trip } from './api'
import { nights, tripPage } from './tripWords'
import { row } from '@/lib/rows'

/** A trip in the list of what's coming, on the day it starts or while it's under way. Opens its page. */
export default function TripLink({ trip: t, day }: { trip: Trip; day: string }) {
  return (
    <Link
      {...row()}
      to={tripPage(t)}
      className="press my-0.5 -ml-1 flex items-center gap-2 rounded-xl bg-accent-soft px-3 py-2 transition hover:brightness-105"
    >
      <Luggage size={15} className="shrink-0 text-accent" />
      <span className="truncate text-sm font-medium">{t.title}</span>
      <span className="shrink-0 text-xs text-muted">
        {t.first === day ? nights(t) : t.last === day ? 'last day' : `until ${format(parseISO(t.last), 'EEE d MMM')}`}
      </span>
      <ChevronRight size={14} className="ml-auto shrink-0 text-faint" />
    </Link>
  )
}
