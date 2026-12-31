import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import HeaderPicker from '@/components/HeaderPicker'
import { EmptyState } from '@/components/EmptyState'
import Loading from '@/components/Loading'
import { api, type Inbox, type Place } from './api'
import { useHideArchiving } from './archive'
import { row } from '@/lib/rows'
import { RowWords } from './Row'

const PLACES: { key: Place; label: string }[] = [
  { key: 'all', label: 'All mail' },
  { key: 'starred', label: 'Starred' },
  { key: 'sent', label: 'Sent' },
  { key: 'spam', label: 'Spam' },
  { key: 'trash', label: 'Trash' },
]
const LABEL = 'label:'

/** What is being looked for: words, and where. `in` is a place, or a label as "label:<account>:<id>". */
export interface Looking {
  q: string
  in: string
}

/** The search box and, beside it, where in Gmail to look. */
export function FindBar({
  looking,
  account,
  onChange,
  onClose,
}: {
  looking: Looking
  account: string | null
  onChange: (l: Looking) => void
  onClose: () => void
}) {
  const [words, setWords] = useState(looking.q)
  const labels = useQuery({ queryKey: ['mail-labels', account], queryFn: () => api.labels(account), staleTime: 5 * 60_000 })
  const latest = useRef({ looking, onChange })
  useEffect(() => {
    latest.current = { looking, onChange }
  })
  useEffect(() => {
    const t = setTimeout(() => {
      const now = latest.current
      if (words.trim() !== now.looking.q) now.onChange({ ...now.looking, q: words.trim() })
    }, 350)
    return () => clearTimeout(t)
  }, [words])
  return (
    <div className="flex items-center gap-2">
      <div className="flex min-w-0 flex-1 items-center rounded-xl border border-line bg-bg transition focus-within:border-accent max-md:border-transparent max-md:bg-raised">
        <Search size={16} className="ml-3 shrink-0 text-faint" />
        <input
          autoFocus
          data-list-search
          type="search"
          enterKeyHint="search"
          value={words}
          onChange={(e) => setWords(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && (e.preventDefault(), onClose())}
          placeholder="Search email"
          aria-label="Search email"
          className="min-w-0 flex-1 bg-transparent px-2.5 py-2 text-base outline-none placeholder:text-faint md:text-sm [&::-webkit-search-cancel-button]:hidden"
        />
        <button
          onClick={onClose}
          aria-label="Close search"
          className="mr-1 grid size-8 shrink-0 place-items-center rounded-lg text-faint transition hover:bg-raised hover:text-ink"
        >
          <X size={16} />
        </button>
      </div>
      <HeaderPicker
        label="Where to look"
        current={looking.in}
        options={[
          ...PLACES,
          ...(labels.data?.labels ?? []).map((l) => ({ key: `${LABEL}${l.account_id}:${l.id}`, label: l.account ? `${l.name} (${l.account})` : l.name })),
        ]}
        onPick={(where) => onChange({ q: words.trim(), in: where })}
      />
    </div>
  )
}

/** Conversations from anywhere in Gmail, newest first. */
export function Results({ looking, account, onOpen }: { looking: Looking; account: string | null; onOpen: (id: string) => void }) {
  // Its own account is asked for a label's mail. No other has it.
  const [, owner, label] = looking.in.match(/^label:([^:]+):(.+)$/) ?? []
  const hide = useHideArchiving()
  const found = useInfiniteQuery({
    queryKey: ['mail-find', looking, account],
    queryFn: ({ pageParam }) =>
      api.find({ q: looking.q, place: label ? 'all' : (looking.in as Place), label, account: owner ?? account ?? undefined, after: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.next ?? undefined,
  })
  const unsearched = [...new Set(found.data?.pages.flatMap((p) => p.unsearched ?? []))]
  const threads = hide({ important: found.data?.pages.flatMap((p) => p.threads) } as Inbox).important ?? []
  if (!found.data) return <Loading query={found} what="what was found" />
  if (!threads.length && !found.hasNextPage)
    return (
      <EmptyState scene="letter" title={looking.q ? 'No email found' : 'Nothing here'}>
        {unsearched.length ? unsearched.join(' ') : looking.q ? 'Try fewer words, or a name. Searches such as from:sam and has:attachment work too.' : null}
      </EmptyState>
    )
  return (
    <>
      {unsearched.map((why) => (
        <p key={why} className="rounded-2xl bg-raised px-4 py-3 text-sm text-muted">
          {why}
        </p>
      ))}
      <ul className="divide-y divide-line/60">
        {threads.map((t) => (
          <li key={t.id}>
            <button {...row({}, t.id)} onClick={() => onOpen(t.id)} className="w-full px-2 py-3 text-left">
              <RowWords t={t} />
            </button>
          </li>
        ))}
      </ul>
      {found.hasNextPage && (
        <button {...row()} onClick={() => found.fetchNextPage()} disabled={found.isFetchingNextPage} className="btn-text mx-auto mt-2 block">
          {found.isFetchingNextPage ? 'Loading…' : 'Show more'}
        </button>
      )}
    </>
  )
}
