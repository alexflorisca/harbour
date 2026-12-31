import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { ApiError } from '@/api'
import { PhoneLinks } from '@/components/TextLinks'
import { eventPage } from '@/lib/events'
import { openInside } from '@/lib/openLink'
import { api, type Answer, type EmailInvitation } from './api'
import { invitationKey, isOver, useChanges } from './changes'
import Going from './Going'
import { googleAsks, shortAddress, whenWords } from './words'

const SAID = { yes: 'You said yes', maybe: 'You said maybe', no: 'You said no' }

/** An invitation above the email it came in: when it is now, and Yes, Maybe or No. The email's own buttons, which lead
 * to Google Calendar's site, answer it here too. */
export default function Invitation({
  id,
  calendar,
  account,
  children,
}: {
  id: string
  calendar: string
  account: string
  children: (onLink: (href: string) => boolean) => ReactNode
}) {
  const changes = useChanges()
  const { data: d } = useQuery({
    queryKey: invitationKey(id),
    queryFn: () => api.invitation(calendar, account),
    staleTime: 30_000,
    retry: (count, err) => !(err instanceof ApiError) && count < 2,
  })
  const [note, setNote] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [now] = useState(() => new Date())
  const e = d?.event
  // A series is over only when its last one is, which isn't known here.
  const open = d?.state === 'open' && !!e && !!d.my_answer && (!!e.repeats || !isOver(e, now))

  const answer = async (a: Answer, fromEmail = false) => {
    if (sending) return
    setSending(true)
    const done = await changes.answerInvitation(id, calendar, account, a, note?.trim() || undefined)
    setSending(false)
    if (!done) return
    setNote(null)
    // Tapped further down, where the buttons that light up may be out of sight.
    if (fromEmail) toast.success(SAID[a])
  }
  const onLink = (href: string) => {
    const asked = googleAsks(href)
    if (asked === 'open' && e?.id) openInside(eventPage(e))
    else if (asked && asked !== 'open' && open) void answer(asked, true)
    else return false
    return true
  }

  return (
    <>
      {d && (
        <section aria-label="Invitation" className="mt-3 animate-fade rounded-xl bg-raised/50 p-4 ring-1 ring-line/60">
          {e ? (
            <When d={d} event={e} now={now} />
          ) : (
            <p className="text-sm text-muted">
              To answer this here,{' '}
              <Link
                to="/settings?tab=connections"
                className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              >
                connect this account’s calendar
              </Link>
              .
            </p>
          )}
          {open && d.my_answer && (
            <>
              <Going answer={d.my_answer} onAnswer={(a) => void answer(a)} className="mt-3" />
              {d.email_only && <p className="mt-2 text-xs text-muted">Whoever invited you is told. To keep the event yourself, choose Add event in this email’s menu.</p>}
              {note !== null && (
                <div className="mt-3">
                  <textarea
                    autoFocus
                    value={note}
                    onChange={(ev) => setNote(ev.target.value)}
                    maxLength={1000}
                    rows={2}
                    aria-label="Note"
                    placeholder="Such as a time that suits you better"
                    className="field field-sizing-content min-h-20 resize-none bg-panel"
                  />
                  {d.my_answer === 'none' && <p className="mt-1 text-xs text-muted">It’s sent with your answer.</p>}
                </div>
              )}
              {note === null && d.my_note && <p className="mt-2 text-sm break-words text-muted">“{d.my_note}”</p>}
            </>
          )}
          <div className="mt-3 flex items-center gap-4 text-sm font-medium empty:hidden">
            {open &&
              (note === null ? (
                <button onClick={() => setNote(d.my_note ?? '')} className="press text-accent">
                  {d.my_note ? 'Change the note' : 'Add a note'}
                </button>
              ) : (
                <>
                  {d.my_answer !== 'none' && (
                    <button
                      onClick={() => void answer(d.my_answer as Answer)}
                      disabled={sending || !note.trim()}
                      className="press text-accent disabled:opacity-50"
                    >
                      Send note
                    </button>
                  )}
                  <button onClick={() => setNote(null)} className="press text-muted">
                    Cancel
                  </button>
                </>
              ))}
            {e?.id && (
              <Link to={eventPage(e)} className="press text-accent">
                Open in calendar
              </Link>
            )}
          </div>
        </section>
      )}
      {children(onLink)}
    </>
  )
}

function When({ d, event: e, now }: { d: EmailInvitation; event: NonNullable<EmailInvitation['event']>; now: Date }) {
  const { main, detail } = whenWords(e, now)
  const word =
    d.state === 'cancelled'
      ? 'This event was cancelled.'
      : d.state === 'gone'
        ? 'This event isn’t in your calendar any more.'
        : d.moved
          ? 'This is the new time. It has moved since this email.'
          : null
  const off = d.state !== 'open'
  return (
    <>
      {word && <p className="mb-1.5 text-sm font-medium">{word}</p>}
      <p className={off ? 'text-sm text-muted line-through' : 'text-[0.9375rem] font-medium tabular-nums'}>{main}</p>
      <p className="mt-0.5 text-sm text-muted">
        {detail}
        {e.repeats && ' · Repeats'}
      </p>
      {e.location && (
        <p className="mt-0.5 text-sm break-words text-muted">
          <PhoneLinks text={shortAddress(e.location)} />
        </p>
      )}
    </>
  )
}
