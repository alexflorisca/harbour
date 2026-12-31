import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Luggage, Plus } from 'lucide-react'
import clsx from 'clsx'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import Card from '@/components/Card'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import BackLink from '@/components/BackLink'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import { useAddHere } from '@/lib/addHere'
import { row } from '@/lib/rows'
import { useScrolledHairline } from '@/lib/scrolled'
import { api, type Trip } from './api'
import { iso } from './dates'
import { tripsKey } from './offline'
import TripForm from './TripForm'
import TripPage from './TripPage'
import { tripDays, tripPage, tripWait } from './tripWords'

/** Every trip, or, with one in the address, that trip's page. */
export default function Trips() {
  const [params] = useSearchParams()
  const id = params.get('trip')
  return id ? <TripPage key={id} id={id} /> : <TripList />
}

function TripList() {
  const { hairline, onScroll } = useScrolledHairline()
  const [adding, setAdding] = useState(false)
  const [past, setPast] = useState(false)
  const trips = useQuery({ queryKey: tripsKey, queryFn: api.trips })
  const now = new Date()
  const today = iso(now)
  const coming = (trips.data ?? []).filter((t) => t.last >= today)
  const over = (trips.data ?? []).filter((t) => t.last < today).reverse()
  const floating = useAddHere('Trip', () => setAdding(true))

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader
        title="Trips"
        icon={Luggage}
        ground="bg"
        hairline={hairline}
        actions={!floating && <HeaderButton icon={Plus} label="New trip" onClick={() => setAdding(true)} />}
      />
      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <div className="pb-2">
            <BackLink to="/calendar">Calendar</BackLink>
          </div>
          <Loading query={trips} what="your trips" />
          {trips.data && !coming.length && (
            <EmptyState
              scene="luggage"
              title="No trips coming up"
              className={over.length ? 'py-10' : undefined}
              action={
                <button onClick={() => setAdding(true)} className="btn-primary">
                  <Plus size={15} /> New trip
                </button>
              }
            >
              When a flight, train or hotel for a night away is booked in your email or calendar, its trip shows here.
            </EmptyState>
          )}
          {coming.length > 0 && <Rows trips={coming} now={now} />}
          {over.length > 0 && (
            <>
              <button
                onClick={() => setPast(!past)}
                aria-expanded={past}
                className="press mt-4 mb-2 flex items-center gap-1 py-1.5 text-sm text-muted hover:text-ink"
              >
                Past trips
                <ChevronDown size={14} className={clsx('transition-transform duration-300 ease-spring', past && 'rotate-180')} />
              </button>
              {past && <Rows trips={over} now={now} />}
            </>
          )}
        </div>
      </div>
      {adding && <TripForm onClose={() => setAdding(false)} />}
    </main>
  )
}

function Rows({ trips, now }: { trips: Trip[]; now: Date }) {
  return (
    <Card>
      <ul className="divide-y divide-line/60">
        {trips.map((t) => (
          <li key={t.id}>
            <Link {...row()} to={tripPage(t)} className="press group flex items-center gap-3 py-3">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[0.9375rem] font-medium">{t.title}</span>
                <span className="block text-xs text-muted">{tripDays(t, now)}</span>
              </span>
              <span className="shrink-0 text-sm text-muted">{tripWait(t, now)}</span>
              <ChevronRight size={15} className="shrink-0 text-faint transition group-hover:text-muted" />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
