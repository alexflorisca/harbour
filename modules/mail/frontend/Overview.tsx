import { Archive, Sparkles } from 'lucide-react'
import { Fragment } from 'react'
import { Link } from 'react-router-dom'
import { type Inbox, type Summary, type Thread } from './api'
import { envelopes, isClear, listed, wrote } from './days'
import { Letterbox } from './Letterbox'

/**
 * The page's opening words: what's unread from the last day, the button that clears what's been
 * dealt with, and the letterbox, unless that stands `behind` the whole page.
 */
export function Overview({ v, onClear, behind }: { v: Inbox; onClear: () => void; behind?: boolean }) {
  const d = v.dealt_with
  const clearable = (d?.threads ?? 0) + (d?.older ?? 0)
  const clear = isClear(v)
  const letters = envelopes(v) > 0
  // Before anything has been read in there's nothing to say yet.
  if (!clear && !letters && !clearable && !v.pending) return null
  return (
    <section className="animate-enter px-1">
      {v.pending ? <p className="mb-1 text-xs text-muted">Reading in {v.pending} more emails…</p> : null}
      {clear && (
        <p className={LINE}>
          {!letters && 'Inbox clear. '}
          <span className="text-muted">Nothing from the last month.</span>
        </p>
      )}
      {listed(v) > 0 && v.summary && <Words s={v.summary} threads={wrote(v)} />}
      {clearable > 0 && v.can_act && (
        <button
          onClick={onClear}
          className="press mt-3 inline-flex items-center gap-1.5 rounded-full bg-panel px-3.5 py-1.5 text-sm font-medium text-muted shadow-card transition hover:text-ink"
        >
          <Archive size={14} /> {d?.threads ? `Review ${d.threads} to archive` : 'Archive older read mail'}
        </button>
      )}
      {(clear || letters) && !behind && <Letterbox v={v} />}
    </section>
  )
}

const ended = (text: string) => (/[.?!…]$/.test(text) ? text : `${text}.`)
const LINE = 'text-lg font-medium text-pretty'

const and = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`)

/** One or two things to know are a sentence or two; more are a list, easier to scan. */
function Words({ s: { points, rest, by }, threads }: { s: Summary; threads: Thread[] }) {
  if (!points.length) return <p className={LINE}>{rest ? ended(rest) : 'You’re up to date.'}</p>
  const link = ({ text, thread_id }: Summary['points'][number]) => (
    <Link to={`?${new URLSearchParams({ open: thread_id })}`} className="text-ink transition hover:text-accent">
      {text}
    </Link>
  )
  // Without the AI a point is only who wrote and their subject, which the list below says: who is enough here.
  const who = [...new Set(points.map((p) => threads.find((t) => t.id === p.thread_id)?.sender).filter((name) => name !== undefined))]
  if (by === 'harbour' && who.length)
    return (
      <p className={LINE}>
        {and(who)} wrote. {rest && <span className="text-muted">{ended(rest)}</span>}
      </p>
    )
  const sparkle = by === 'claude' && <Sparkles size={13} aria-label="Summarised by AI" className="mb-0.5 ml-1.5 inline text-faint" />
  if (points.length <= 2)
    return (
      <p className={LINE}>
        {points.map((p) => (
          <Fragment key={p.thread_id}>{link({ ...p, text: ended(p.text) })} </Fragment>
        ))}
        {rest && <span className="text-muted">{ended(rest)}</span>}
        {sparkle}
      </p>
    )
  return (
    <>
      <ul className="space-y-1.5 text-[0.9375rem]">
        {points.map((p) => (
          <li key={p.thread_id} className="flex gap-2.5">
            <span aria-hidden className="mt-[0.6rem] size-1 shrink-0 rounded-full bg-accent" />
            {link(p)}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-sm text-muted">
        {rest && ended(rest)}
        {sparkle}
      </p>
    </>
  )
}
