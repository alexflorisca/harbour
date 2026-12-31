import { useQuery } from '@tanstack/react-query'
import { BookHeart, Eye, EyeOff } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import Tabs from '@/components/Tabs'
import { useAddHere } from '@/lib/addHere'
import { useAsked } from '@/lib/search'
import { useScrolledHairline } from '@/lib/scrolled'
import { useToday } from '@/lib/today'
import { useLatest } from '@/lib/useLatest'
import { api, ENTRIES } from './api'
import { Composer } from './Composer'
import { byDay, dayName } from './days'
import { EntryCard } from './EntryCard'
import { PatternsView } from './Patterns'
import { useShown } from './shown'

/** Entries shown at first, and how many more each time. */
export const FIRST = 50
/** The most the server lists at once. */
const EVERY = 10_000

/**
 * A private journal. What was written is hidden at first, then stays shown or hidden as it was last left. While it's
 * hidden, a new entry can be written or spoken without showing the others.
 */
export default function JournalPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const today = useToday()
  const [shown, setShown] = useShown()
  const scroller = useRef<HTMLDivElement>(null)
  const [tab, setTab] = useState<'entries' | 'patterns'>('entries')
  const [limit, setLimit] = useState(FIRST)
  const list = useQuery({
    queryKey: [...ENTRIES, limit],
    queryFn: () => api.entries(limit),
    placeholderData: (before) => before,
  })
  const entries = list.data?.entries ?? []

  const [params, setParams] = useSearchParams()
  const starting = params.has('write')
  // Goes up each time a new entry is asked for, by the + or from another page.
  const [writing, setWriting] = useState(0)
  const write = () => {
    setTab('entries')
    setWriting((n) => n + 1)
    scroller.current?.scrollTo({ top: 0 })
  }
  const latest = useLatest(write)
  useAddHere('Entry', write)
  // Asked for by search, which finds entries older than those listed.
  const [asked, setAsked] = useState<string | null>(null)
  useAsked('entry', !!list.data, (id) => {
    setTab('entries')
    setAsked(id)
    if (!entries.some((e) => e.id === id)) setLimit(EVERY)
  })
  const here = !!asked && shown && entries.some((e) => e.id === asked)
  useEffect(() => {
    if (!here) return
    document.querySelector(`[data-entry="${asked}"]`)?.scrollIntoView({ block: 'center' })
    setAsked(null)
  }, [here, asked])
  useEffect(() => {
    if (!starting) return
    setParams((p) => (p.delete('write'), p), { replace: true })
    latest.current()
  }, [starting, setParams, latest])

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader
        title="Journal"
        icon={BookHeart}
        ground="bg"
        hairline={hairline}
        actions={
          entries.length > 0 && (
            <HeaderButton
              icon={shown ? Eye : EyeOff}
              onClick={() => setShown(!shown)}
              aria-pressed={shown}
              title={shown ? 'Hide journal' : 'Show journal'}
            />
          )
        }
      />

      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          {shown && entries.length > 0 && (
            <div className="mb-4 animate-fade">
              <Tabs
                label="Journal"
                current={tab}
                tabs={[
                  { key: 'entries', label: 'Entries', go: () => setTab('entries') },
                  { key: 'patterns', label: 'Patterns', go: () => setTab('patterns') },
                ]}
              />
            </div>
          )}

          {(!shown || tab === 'entries') && <Composer writing={writing} shown={shown} today={today} />}
          <Loading query={list} what="your journal" />

          {list.data && !entries.length && (
            <EmptyState scene="page" title="Nothing written yet">
              Type or say whatever is on your mind. Entries stay hidden until you show them, and are only ever searched from this page.
            </EmptyState>
          )}

          {!shown && entries.length > 0 && (
            <EmptyState
              scene="diary"
              title="Your journal is hidden"
              action={
                <button onClick={() => setShown(true)} className="btn-primary">
                  <Eye size={15} /> Show journal
                </button>
              }
            >
              It stays hidden until you show it.
            </EmptyState>
          )}

          {shown && tab === 'entries' && (
            <>
              {byDay(entries).map((d) => (
                <section key={d.day}>
                  <h2 className="group-label mt-5 mb-1.5 px-1">{dayName(d.day, today)}</h2>
                  <div className="space-y-3">
                    {d.entries.map((e) => (
                      <EntryCard key={e.id} entry={e} today={today} />
                    ))}
                  </div>
                </section>
              ))}
              {list.data?.more && (
                <button onClick={() => setLimit(limit + FIRST)} disabled={list.isPlaceholderData} className="btn-text mx-auto mt-6 block">
                  Show earlier entries
                </button>
              )}
            </>
          )}

          {shown && tab === 'patterns' && entries.length > 0 && <PatternsView today={today} />}
        </div>
      </div>
    </main>
  )
}
