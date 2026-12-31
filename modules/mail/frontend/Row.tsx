import clsx from 'clsx'
import { Archive, Clock, MailX, Paperclip, Star } from 'lucide-react'
import { useRef, type MouseEvent, type ReactNode } from 'react'
import Avatar from '@/components/Avatar'
import { DriveText } from '@/components/DriveText'
import { Swipe } from '@/components/Swipe'
import { smartDate } from '@/lib/format'
import { leaveRow, row as marked } from '@/lib/rows'
import { type Thread } from './api'
import { useArchive, useUnsubscribe } from './archive'
import { useLaterMenu } from './comeBack'
import { endsWords } from './days'

/** A conversation in the list. `when` is left to its heading where that says the day; `photo` makes room for faces. */
export function Row({
  t,
  when = smartDate(t.at),
  photo,
  canAct,
  onOpen,
}: {
  t: Thread
  when?: string
  photo?: boolean
  canAct: boolean
  onOpen: (id: string) => void
}) {
  const archive = useArchive()
  const unsubscribe = useUnsubscribe()
  const leave = () => unsubscribe(t)
  const canLeave = !!t.unsubscribe && !t.unsubscribed
  const row = useRef<HTMLDivElement>(null)
  const { menu, open } = useLaterMenu(t.id, t)
  const byKey = {
    l: (el: HTMLElement) => open(el),
    e: () => {
      if (!canAct) return
      leaveRow()
      void archive([t])
    },
  }
  return (
    <>
      <Swipe
        onTick={canAct ? () => archive([t]) : undefined}
        collapseOnTick
        snooze={[{ label: 'Later', onClick: () => row.current && open(row.current) }]}
        wrapperClassName="group"
      >
        <div ref={row} className="relative flex items-start gap-3 px-2 py-3">
          {photo && <Avatar photo={t.photo} className="mt-0.5 size-9" />}
          <button {...marked(byKey, t.id)} onClick={() => onOpen(t.id)} className="min-w-0 flex-1 text-left">
            <RowWords t={t} when={when} />
          </button>
          {canLeave && (
            <button
              onClick={leave}
              aria-label={`Unsubscribe from ${t.sender}`}
              title="Unsubscribe and archive their mail"
              className="pill self-center md:mr-1"
            >
              <span className="flex items-center gap-1">
                <MailX size={12} /> <span className="max-sm:sr-only">Unsubscribe</span>
              </span>
            </button>
          )}
          {t.unsubscribed && <span className="shrink-0 self-center text-xs text-faint">Unsubscribed</span>}
          {/* Beside Unsubscribe, never over it: a click meant for it would land on one of these. */}
          <div
            className={clsx(
              'reveals absolute top-1/2 hidden -translate-y-1/2 gap-0.5 rounded-full bg-panel p-0.5 opacity-0 shadow-card transition group-hover:opacity-100 group-has-[:focus-visible]:opacity-100 md:flex',
              canLeave ? 'right-32' : 'right-1',
            )}
          >
            <IconButton label="Reply later" onClick={(e) => open(e.currentTarget)} on={t.later}>
              <Clock size={15} />
            </IconButton>
            {canAct && (
              <IconButton label="Archive" onClick={() => archive([t])}>
                <Archive size={15} />
              </IconButton>
            )}
          </div>
        </div>
      </Swipe>
      {menu}
    </>
  )
}

/** What a row says: who wrote, when, the subject and how it starts. */
export function RowWords({ t, when = smartDate(t.at) }: { t: Thread; when?: string }) {
  return (
    <>
      <span className="flex items-baseline gap-2">
        <span className="flex min-w-0 flex-1 items-center gap-1.5">
          <span className={clsx('truncate text-[0.9375rem]', t.unread ? 'font-semibold' : 'text-ink/80')}>
            {t.senders.length > 1 ? t.senders.join(', ') : t.sender}
          </span>
          {t.count > 1 && <span className="shrink-0 text-xs text-muted tabular-nums">{t.count}</span>}
          {t.unread && <span role="img" aria-label="Unread" className="size-1.5 shrink-0 rounded-full bg-accent" />}
        </span>
        {t.starred && <Star size={12} aria-label="Starred" className="shrink-0 self-center fill-accent text-accent" />}
        {t.attachments && <Paperclip size={12} aria-label="Has attachments" className="shrink-0 self-center text-faint" />}
        <span className="shrink-0 text-xs text-faint">{when}</span>
      </span>
      {t.offer ? (
        <Offer t={t} />
      ) : (
        <>
          <span className={clsx('block truncate text-sm', t.unread ? 'text-ink' : 'text-muted')}>
            {t.answered && <span className="mr-1 text-xs text-muted">Replied ·</span>}
            {t.subject}
          </span>
          <span className="block truncate text-xs text-muted">
            {t.account && <span className="mr-1 text-faint">{t.account} ·</span>}
            <DriveText text={t.snippet} />
          </span>
        </>
      )}
    </>
  )
}

/** What a promotion offers and until when, in place of a subject and first words that only tease it. */
function Offer({ t }: { t: Thread }) {
  return (
    <>
      <span className={clsx('line-clamp-2 text-sm text-pretty', t.unread && !t.ended ? 'text-ink' : 'text-muted')}>{t.offer}</span>
      {(t.ends || t.account) && (
        <span className="block truncate text-xs text-muted">
          {t.account && (
            <span className="mr-1 text-faint">
              {t.account}
              {t.ends && ' ·'}
            </span>
          )}
          {t.ends && endsWords(t.ends)}
        </span>
      )}
    </>
  )
}

export function IconButton({
  label,
  onClick,
  on,
  children,
}: {
  label: string
  onClick: (e: MouseEvent<HTMLButtonElement>) => void
  on?: boolean
  children: ReactNode
}) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className={clsx(
        'press grid size-8 place-items-center rounded-full transition hover:bg-raised hover:text-ink',
        on ? 'text-accent' : 'text-muted',
      )}
    >
      {children}
    </button>
  )
}
