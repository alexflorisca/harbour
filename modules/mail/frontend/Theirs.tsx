import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { MinusCircle, Paperclip } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { openOver } from '@/lib/over'
import { useBeside } from '@/components/Beside'
import { DriveText } from '@/components/DriveText'
import Loading from '@/components/Loading'
import { smartDate } from '@/lib/format'
import { api } from './api'
import { KEY } from './archive'
import { row } from '@/lib/rows'

/** Every conversation with one person, newest first, from all of Gmail rather than only the inbox. Each opens over them.
 * With `few`, only the latest few, without a word when there are none. `without` are conversations already shown elsewhere. */
export function Theirs({
  name,
  emails,
  few,
  between,
  without = [],
}: {
  name: string
  emails: string[]
  few?: number
  between?: number
  without?: string[]
}) {
  const navigate = useNavigate()
  const beside = useBeside()
  const granted = useQuery({
    queryKey: KEY,
    queryFn: api.inbox,
    select: (v) => v.granted,
  }).data
  const most = few && few + without.length
  const theirs = useInfiniteQuery({
    queryKey: ['mail', 'with-person', emails, most, between, beside?.about],
    queryFn: ({ pageParam }) =>
      api.withPerson(emails, pageParam, {
        few: most,
        between,
        beside: beside?.about,
      }),
    initialPageParam: 0,
    getNextPageParam: (page) => page.next,
    enabled: granted !== false,
  })
  if (granted === false) return null
  const threads = (theirs.data?.pages.flatMap((p) => p.threads) ?? [])
    .filter((t) => !without.includes(t.id) && !beside?.isGone(`mail:${t.id}`))
    .slice(0, few)
  if (few && !threads.length) return null
  const open = (id: string) => openOver(navigate, { kind: 'mail', id })
  return (
    <section>
      <h3 className="group-label mt-5 mb-1">{without.length ? 'More emails' : 'Emails'}</h3>
      <Loading query={theirs} what={`${name}’s email`} />
      {theirs.isSuccess && !threads.length && (
        <p className="py-3 text-sm text-muted">None yet. Mail with them shows up here once Harbour has read it in from Gmail.</p>
      )}
      <ul className="divide-y divide-line/60">
        {threads.map((t) => (
          <li key={t.id} data-beside={beside ? '' : undefined}>
            <button
              {...row()}
              onClick={() => (beside?.choosing ? beside.take(`mail:${t.id}`) : open(t.id))}
              aria-label={beside?.choosing ? `Take away ${t.subject}` : undefined}
              className="flex w-full items-start gap-2 py-2.5 text-left"
            >
              {beside?.choosing && <MinusCircle size={16} className="mt-1 shrink-0 text-accent" />}
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2">
                  <span className={clsx('min-w-0 flex-1 truncate text-[0.9375rem]', t.unread ? 'font-semibold' : 'text-ink/80')}>
                    {t.subject}
                    {t.count > 1 && <span className="ml-1 text-xs font-normal text-muted tabular-nums">{t.count}</span>}
                  </span>
                  {t.attachments && <Paperclip size={12} aria-label="Has attachments" className="shrink-0 self-center text-faint" />}
                  {t.unread && <span role="img" aria-label="Unread" className="size-1.5 shrink-0 self-center rounded-full bg-accent" />}
                  <span className="shrink-0 text-xs text-faint">{smartDate(t.at)}</span>
                </span>
                <span className="block truncate text-xs text-muted">
                  {t.answered && <span className="mr-1">Replied ·</span>}
                  <DriveText text={t.snippet} />
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {theirs.hasNextPage && !few && (
        <button {...row()} onClick={() => theirs.fetchNextPage()} disabled={theirs.isFetchingNextPage} className="btn-text mx-auto mt-2 block">
          {theirs.isFetchingNextPage ? 'Loading…' : 'Show more'}
        </button>
      )}
    </section>
  )
}
