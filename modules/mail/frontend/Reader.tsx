import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import {
  Archive,
  Bell,
  CalendarPlus,
  ChevronDown,
  Clock,
  Download,
  ExternalLink,
  Forward,
  Inbox,
  ListPlus,
  MailOpen,
  Paperclip,
  Reply,
  ShieldAlert,
  Star,
  Tag,
  Trash2,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode, type Ref } from 'react'
import { toast } from 'sonner'
import Loading from '@/components/Loading'
import { RelatedMade } from '@/components/Related'
import { longDate, smartDate } from '@/lib/format'
import { api as app, serverUrl } from '@/api'
import { threadKey, useOpened } from './ahead'
import { api, BOX_LABEL, FOLDED, isFolded, type Box, type Conversation, type MailFile, type Message, type Thread } from './api'
import { KEY, useArchive, useMove, useUnsubscribe } from './archive'
import Answer from './Answer'
import { useComeBack, useLaterMenu, useNudgeMenu } from './comeBack'
import { whenWords } from './when'
import { MessageBody } from './Body'
import { Folders, Labels } from './Labels'
import MakeEvent from './MakeEvent'
import { makeTask } from './makeTask'
import { fileSize } from './size'
import MoreMenu from '@/components/item/MoreMenu'
import { ToolButton } from '@/components/item/parts'
import PopMenu, { PopMenuItem } from '@/components/PopMenu'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { isOnTop } from '@/lib/leaving'
import { leaveRow } from '@/lib/rows'
import { halfWritten } from './halfWritten'
import { letterFor, trashPressed } from '@/lib/shortcuts'
import { useKeydown } from '@/lib/useKeydown'
import { usePinchZoom } from '@/lib/usePinchZoom'
import { showError } from '@/lib/showError'
import { useModules } from '@/modules'
import { sayDone } from '@/lib/undo'

/** One conversation: read it, answer it, keep it for later, or archive it. */
export default function Reader({
  id,
  thread,
  canAct,
  onStep,
  onClose,
}: {
  id: string
  thread: Thread | null
  canAct: boolean
  /** Opens the email after or before this one in the list it was opened from. */
  onStep?: (by: 1 | -1) => void
  onClose: () => void
}) {
  const qc = useQueryClient()
  const archive = useArchive()
  const unsubscribe = useUnsubscribe()
  const { modules } = useModules()
  const Invitation = modules.find((m) => m.Invitation)?.Invitation
  const canAddEvent = modules.some((m) => m.NewEvent)
  const convo = useQuery({
    queryKey: threadKey(id),
    queryFn: () => api.thread(id),
  })
  useOpened(id)
  const c = convo.data
  // Under 'tasks' so it's read again when one is added or ticked off.
  const made = useQuery({
    queryKey: ['tasks', 'from-email', id],
    queryFn: () => app.madeFromEmail(id),
    refetchOnMount: 'always',
  })
  // The message being answered or sent on, if any.
  const [answering, setAnswering] = useState<{
    id: string
    kind: 'reply' | 'forward'
  } | null>(() => halfWritten.get(id) ?? null)
  // Kept here so words aren't lost when the answer moves to another message. Not state: each letter typed would draw
  // every message again.
  const words = useRef(halfWritten.get(id)?.text ?? '')
  const [shown, setShown] = useState<Set<string>>(new Set())
  const marked = useRef(false)
  const [labelling, setLabelling] = useState(false)
  const [makingEvent, setMakingEvent] = useState(false)
  const [scroller, setScroller] = useState<HTMLElement | null>(null)
  const [content, setContent] = useState<HTMLElement | null>(null)
  // Not while answering: the answer is written in the conversation, at full size.
  usePinchZoom(scroller, content, !answering)

  // Opening an unread conversation marks it read in Gmail too.
  useEffect(() => {
    if (!c || marked.current || !canAct || !c.messages.some((m) => m.unread)) return
    marked.current = true
    api.markRead(id).then(
      () => {
        qc.setQueryData<Conversation>(
          threadKey(id),
          (was) => was && { ...was, messages: was.messages.map((m) => ({ ...m, unread: false })) },
        )
        // The lists it's in. Reading the open email itself again would only take Gmail's time.
        void qc.invalidateQueries({ queryKey: KEY, predicate: (q) => q.queryKey[1] !== 'thread' })
        void qc.invalidateQueries({ queryKey: ['mail-find'] })
      },
      () => undefined,
    )
  }, [c, canAct, id, qc])

  const move = useMove()
  const isLater = thread?.later ?? !!c?.later
  const until = thread ? thread.until : c?.until
  /** Shows a change to the conversation at once, and takes it back if Gmail refuses. */
  const change = async (to: Partial<Conversation>, from: Partial<Conversation>, save: () => Promise<void>) => {
    const show = (s: Partial<Conversation>) => qc.setQueryData<Conversation>(threadKey(id), (was) => was && { ...was, ...s })
    // One already on its way would show it as it was.
    void qc.cancelQueries({ queryKey: threadKey(id) })
    show(to)
    try {
      await save()
      show(to)
      // Read again, as what was stopped above may have had something new.
      qc.invalidateQueries({ queryKey: threadKey(id) })
      qc.invalidateQueries({ queryKey: KEY, exact: true })
      qc.invalidateQueries({ queryKey: ['mail-find'] })
      return true
    } catch (e) {
      show(from)
      showError(e)
      return false
    }
  }
  const star = (on: boolean) => change({ starred: on }, { starred: !on }, () => api.star(id, on))
  const toInbox = async () => {
    if (!c) return
    const from = { in_inbox: c.in_inbox, trashed: c.trashed, spam: c.spam }
    if (await change({ in_inbox: true, trashed: false, spam: false }, from, () => api.move(id, 'inbox'))) toast('Moved to the inbox')
  }
  // Answered some other way, or never needed one.
  const noReply = async () => {
    if (await change({ waiting: false }, { waiting: true }, () => api.sayWaiting(id, false)))
      qc.invalidateQueries({ queryKey: ['mail', 'waiting'] })
  }
  const unread = async () => {
    onClose()
    try {
      await api.markRead(id, false)
      qc.invalidateQueries({ queryKey: KEY })
      qc.invalidateQueries({ queryKey: ['mail-find'] })
    } catch (e) {
      showError(e)
    }
  }
  const away = (to: 'trash' | 'spam') => {
    leaveRow(id)
    onClose()
    void move(id, to)
  }

  const leave = () => {
    if (!c?.mailing) return
    onClose()
    void unsubscribe({ id, ...c.mailing })
  }

  const laterMenu = useLaterMenu(id, { later: isLater, until }, onClose)
  const comeBack = useComeBack()
  const nudgeMenu = useNudgeMenu({
    now: c?.nudge?.at,
    onPick: (at) => void comeBack.nudge(id, at, c?.nudge),
    onClear: () => void comeBack.putAway(id),
  })
  const sort = async (box: Box) => {
    if (!thread) return
    try {
      await api.setBox(thread.address, box)
      // Nobody waits for an answer to a newsletter, an offer or a receipt, and reading the email again takes a moment.
      if (isFolded(box)) qc.setQueryData<Conversation>(['mail', 'thread', id], (was) => was && { ...was, waiting: false })
      const shown = () => void qc.invalidateQueries({ queryKey: KEY })
      sayDone(`Mail from ${thread.sender} goes to ${BOX_LABEL[box]} from now on`, () => api.setBox(thread.address, thread.box), shown)
      shown()
    } catch (e) {
      showError(e)
    }
  }
  const inInbox = !!(thread || c?.in_inbox)
  const messages = c?.messages ?? []
  // The last two messages are open; earlier ones fold to a line until tapped.
  const isOpen = (m: Message, i: number) => i >= messages.length - 2 || shown.has(m.id) || m.id === answering?.id
  const newest = messages.at(-1)
  // Reply answers the latest message from someone else, or your own when nobody has written back.
  const latest = messages.findLast((m) => !m.mine) ?? newest
  // Yours was the last word, so what there is to wait for is an answer.
  const waiting = canAct && !!(c?.nudge || (newest?.mine && !isLater))
  const comes = c?.nudge
    ? c.nudge.due
      ? 'No reply yet'
      : `Comes back ${whenWords(c.nudge.at)} if nobody replies`
    : until && `Comes back ${whenWords(until)}`

  const putAway = () => {
    leaveRow(id)
    onClose()
    archive([thread ?? ({ id } as Thread)])
  }
  // Where the menu opens by, slid to or tapped.
  const later = useRef<HTMLButtonElement>(null)
  const openLater = () => later.current && (waiting ? nudgeMenu : laterMenu).open(later.current)

  const reply = canAct && latest ? () => setAnswering({ id: latest.id, kind: 'reply' }) : undefined
  const forward = canAct && newest ? () => setAnswering({ id: newest.id, kind: 'forward' }) : undefined
  // The letters Gmail uses, where it has one. Listed in the shortcuts menu by index.tsx, and changed in Settings.
  const byKey: Record<string, (() => void) | false | undefined> = {
    r: reply,
    f: forward,
    e: canAct && inInbox && putAway,
    l: (waiting || inInbox) && openLater,
    s: canAct && !!c && (() => void star(!c.starred)),
    u: canAct && !!c && (() => void unread()),
    j: onStep && (() => onStep(1)),
    k: onStep && (() => onStep(-1)),
  }
  const sheet = scroller?.closest<HTMLElement>('[role="dialog"]')
  useKeydown((e) => {
    // Not while an answer is being written, or with a menu or another sheet over the email.
    if (answering || !sheet || !isOnTop(sheet) || document.querySelector('[role="menu"]')) return
    const trash = trashPressed(e)
    const letter = e.repeat ? null : (letterFor(e, 'mail', 'rfelsu') ?? letterFor(e, 'lists', 'jk'))
    const run = trash ? canAct && !!c && !c.trashed && (() => away('trash')) : !!letter && byKey[letter]
    if (!run) return
    e.preventDefault()
    run()
  })

  return (
    <Sheet
      label={c?.subject ?? thread?.subject ?? 'Email'}
      onClose={() => {
        // An answer is put away first, and kept.
        if (answering) setAnswering(null)
        else if (!labelling && !makingEvent) onClose()
      }}
      size="lg"
      swipeToClose={!answering}
      // As in the list: right archives, left keeps it for later.
      sideways={{
        right: canAct && inInbox ? { icon: <Archive size={20} />, label: 'Archive', run: putAway } : undefined,
        left:
          waiting || inInbox
            ? {
                icon: waiting ? <Bell size={20} /> : <Clock size={20} />,
                label: waiting ? 'Remind me' : 'Later',
                run: openLater,
                stays: true,
              }
            : undefined,
      }}
    >
      <SheetHeader
        title={c?.subject ?? thread?.subject ?? ''}
        actions={
          c &&
          canAct && (
            <ToolButton
              icon={<Star size={15} className={clsx('transition duration-300 ease-spring', c.starred && 'fill-accent text-accent')} />}
              label={c.starred ? 'Remove the star' : 'Star'}
              onClick={() => star(!c.starred)}
            />
          )
        }
        onClose={onClose}
      />
      {/* The arrows scroll what is being read (`data-reads`), rather than go to what was made from it. */}
      <div ref={setScroller} data-reads className="-mx-5 mt-2 min-h-0 flex-1 touch-pan-x touch-pan-y overflow-auto overscroll-contain px-5">
        <div>
          <div ref={setContent}>
            <Loading query={convo} what="this conversation" rows={2} lines={3} />
            <ol className="divide-y divide-line/60">
              {messages.map((m, i) =>
                isOpen(m, i) ? (
                  <li key={m.id} className="relative py-3">
                    {m.id === answering?.id && <span aria-hidden className="absolute inset-y-3 -left-3 w-[3px] rounded-full bg-accent" />}
                    <p className="flex items-center gap-2 text-sm">
                      <span className="min-w-0 flex-1 truncate font-medium">{m.mine ? 'You' : m.from}</span>
                      <time dateTime={m.at} title={longDate(m.at)} className="shrink-0 text-xs text-faint">
                        {smartDate(m.at)}
                      </time>
                      {canAct && messages.length > 1 && (
                        <span className="-my-1 -mr-1.5 flex shrink-0">
                          <MessageButton
                            label={`Reply to ${m.mine ? 'your email' : m.from}`}
                            onClick={() => setAnswering({ id: m.id, kind: 'reply' })}
                          >
                            <Reply size={15} />
                          </MessageButton>
                          <MessageButton
                            label={`Forward ${m.mine ? 'your email' : `${m.from}’s email`}`}
                            onClick={() => setAnswering({ id: m.id, kind: 'forward' })}
                          >
                            <Forward size={15} />
                          </MessageButton>
                        </span>
                      )}
                    </p>
                    {/* At the top, as a promotion can be many screens long. */}
                    <div className="mb-2.5 flex items-center justify-between gap-3 text-xs text-muted">
                      <p className="min-w-0 truncate">{m.to && `to ${m.to}`}</p>
                      {m.id === latest?.id &&
                        c?.mailing &&
                        (c.mailing.left ? (
                          <span className="shrink-0 text-faint">Unsubscribed</span>
                        ) : (
                          <FootButton onClick={leave}>Unsubscribe</FootButton>
                        ))}
                    </div>
                    {Invitation && m.calendar ? (
                      <Invitation id={m.id} calendar={m.calendar} account={c?.account_id === 'main' ? '' : (c?.account_id ?? '')}>
                        {(onLink) => <MessageBody html={m.html} designed={m.designed} text={m.text} onLink={onLink} />}
                      </Invitation>
                    ) : (
                      <MessageBody html={m.html} designed={m.designed} text={m.text} />
                    )}
                    {m.files.length > 0 && <Files files={m.files} />}
                    {m.id === answering?.id && (
                      <Answer
                        key={answering.kind}
                        thread={id}
                        message={m}
                        kind={answering.kind}
                        words={words}
                        onDone={() => setAnswering(null)}
                      />
                    )}
                  </li>
                ) : (
                  <li key={m.id}>
                    <button
                      onClick={() => setShown(new Set(shown).add(m.id))}
                      className="flex w-full items-baseline gap-2 py-2 text-left text-sm text-muted hover:text-ink"
                    >
                      <span className="shrink-0 font-medium">{m.mine ? 'You' : m.from}</span>
                      <span className="min-w-0 flex-1 truncate">{m.text.split('\n')[0]}</span>
                      <span className="shrink-0 text-xs text-faint">{smartDate(m.at)}</span>
                    </button>
                  </li>
                ),
              )}
            </ol>
            {made.data && <RelatedMade made={made.data} />}
            {thread && (
              <Foot>
                <SenderPlace sender={thread.sender} box={thread.box} onPick={sort} />
              </Foot>
            )}
          </div>
        </div>
      </div>

      {!answering && c?.waiting && (
        <Foot>
          <span className="flex min-w-0 items-center gap-2 font-medium text-ink">
            <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-accent" />
            <span className="truncate">Needs a reply</span>
          </span>
          {/* Says what it does: worded as a state, it was read as the email's own. */}
          <FootButton quiet onClick={noReply}>
            Dismiss
          </FootButton>
        </Foot>
      )}
      {!answering && comes && <Foot>{comes}</Foot>}
      {/* One row: what most emails need. The rest is in the menu at its end. */}
      {!answering && (canAct || inInbox || c) && (
        <div className="@container mt-2 border-t border-line/60 pt-3">
          <div className="flex flex-wrap items-center gap-1.5 @max-[20rem]:gap-1">
            {canAct && latest && (
              <button onClick={reply} className="btn-primary px-3 md:px-4 @max-[20rem]:px-2.5">
                <Reply size={14} className="@max-[20rem]:hidden" /> Reply
              </button>
            )}
            {waiting ? (
              <Action ref={later} onClick={openLater} icon={<Bell size={14} />} label="Remind me" />
            ) : (
              // Only the inbox has a Reply later.
              inInbox && <Action ref={later} onClick={openLater} icon={<Clock size={14} />} label="Reply later" />
            )}
            {canAct && inInbox && <Action onClick={putAway} icon={<Archive size={14} />} label="Archive" />}
            {c && (
              <MoreMenu
                soft
                actions={[
                  {
                    icon: <ListPlus size={15} />,
                    label: 'Create task',
                    onClick: () => void makeTask(qc, id),
                  },
                  canAddEvent && {
                    icon: <CalendarPlus size={15} />,
                    label: 'Add event',
                    onClick: () => setMakingEvent(true),
                  },
                  canAct &&
                    newest && {
                      icon: <Forward size={15} />,
                      label: 'Forward',
                      onClick: () => forward?.(),
                    },
                  canAct && {
                    icon: <MailOpen size={15} />,
                    label: 'Mark as unread',
                    apart: true,
                    onClick: unread,
                  },
                  canAct && {
                    icon: <Tag size={15} />,
                    label: c.folders ? 'Move to folder' : 'Labels',
                    onClick: () => setLabelling(true),
                  },
                  canAct &&
                    !c.in_inbox && {
                      icon: <Inbox size={15} />,
                      label: c.spam ? 'Not spam' : 'Move to the inbox',
                      onClick: toInbox,
                    },
                  canAct &&
                    !c.spam &&
                    !c.trashed && {
                      icon: <ShieldAlert size={15} />,
                      label: 'Report spam',
                      onClick: () => away('spam'),
                    },
                  canAct &&
                    !c.trashed && {
                      icon: <Trash2 size={15} />,
                      label: 'Move to trash',
                      onClick: () => away('trash'),
                    },
                  // Only Gmail has an address for a conversation that opens there.
                  c.link.startsWith('https:') && {
                    icon: <ExternalLink size={15} />,
                    label: 'Open in Gmail',
                    apart: true,
                    onClick: () => window.open(c.link, '_blank', 'noopener,noreferrer'),
                  },
                ]}
              />
            )}
          </div>
        </div>
      )}
      {laterMenu.menu}
      {nudgeMenu.menu}
      {makingEvent && c && <MakeEvent c={c} onClose={() => setMakingEvent(false)} />}
      {labelling && c && !c.folders && <Labels c={c} onClose={() => setLabelling(false)} />}
      {labelling && c?.folders && <Folders c={c} onClose={() => setLabelling(false)} />}
    </Sheet>
  )
}

function MessageButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className="press grid size-8 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink"
    >
      {children}
    </button>
  )
}

/** On a narrow screen, or with large text, the icon goes so the row still fits. */
function Action({ ref, onClick, icon, label }: { ref?: Ref<HTMLButtonElement>; onClick: () => void; icon: ReactNode; label: string }) {
  return (
    <button ref={ref} onClick={onClick} className="btn-soft px-3 whitespace-nowrap md:px-4 @max-[20rem]:px-2.5">
      <span className="@max-[20rem]:hidden">{icon}</span> {label}
    </button>
  )
}

/** A quiet line under the email: something about it, and at the end what can be done about that. */
function Foot({ children }: { children: ReactNode }) {
  return <div className="mt-1 flex min-h-8 items-center justify-between gap-3 text-xs text-muted">{children}</div>
}

/** `quiet` when what the line says matters more than the button. */
function FootButton({ onClick, quiet, children }: { onClick: () => void; quiet?: boolean; children: ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`press shrink-0 py-2 font-medium transition ${quiet ? 'text-muted hover:text-ink' : 'text-ink hover:text-accent'}`}
    >
      {children}
    </button>
  )
}

/** Which list the sender's mail goes to, and a menu to change it. */
function SenderPlace({ sender, box, onPick }: { sender: string; box: Box; onPick: (box: Box) => void }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const close = useCallback(() => setAnchor(null), [])
  // First-time writers are in the main list too.
  const place = box === 'new' ? 'important' : box
  return (
    <>
      <button
        onClick={(e) => setAnchor(e.currentTarget)}
        aria-haspopup="menu"
        aria-expanded={!!anchor}
        className="press flex min-w-0 items-center gap-1 py-2 transition hover:text-ink"
      >
        <span className="truncate">
          Goes to <span className="font-medium text-ink">{BOX_LABEL[place]}</span>
        </span>
        <ChevronDown size={13} className="shrink-0" />
      </button>
      {anchor && (
        <PopMenu label={`Mail from ${sender} goes to`} heading anchor={anchor} onClose={close}>
          {(['important', ...FOLDED] as Box[]).map((b) => (
            <PopMenuItem
              key={b}
              checked={b === place}
              onClick={() => {
                close()
                if (b !== place) onPick(b)
              }}
            >
              {BOX_LABEL[b]}
            </PopMenuItem>
          ))}
        </PopMenu>
      )}
    </>
  )
}

/** A message's files: pictures as small previews, everything else by name. Each opens (or downloads) from Gmail. */
function Files({ files }: { files: MailFile[] }) {
  const pictures = files.filter((f) => /^image\/(png|jpe?g|gif|webp|avif|heic)$/.test(f.mime))
  const others = files.filter((f) => !pictures.includes(f))
  return (
    <div className="mt-3 space-y-2">
      {pictures.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {pictures.map((f) => (
            <li key={f.part_id}>
              <a
                href={serverUrl(f.url)}
                target="_blank"
                rel="noreferrer"
                title={f.name}
                className="press block overflow-hidden rounded-lg ring-1 ring-line/60"
              >
                <img src={serverUrl(f.url)} alt={f.name} loading="lazy" className="h-24 w-auto max-w-40 object-cover" />
              </a>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {others.map((f) => (
            <li key={f.part_id} className="inline-flex max-w-full items-center overflow-hidden rounded-full bg-raised text-xs">
              <a
                href={serverUrl(f.url)}
                target="_blank"
                rel="noreferrer"
                className="press inline-flex min-w-0 items-center gap-1 py-1 pr-1.5 pl-2.5 text-ink hover:text-accent"
              >
                <Paperclip size={12} className="shrink-0" /> <span className="truncate">{f.name}</span>
                {f.size > 0 && <span className="shrink-0 text-faint">{fileSize(f.size)}</span>}
              </a>
              <a
                href={serverUrl(`${f.url}?download=true`)}
                aria-label={`Download ${f.name}`}
                title="Download"
                className="press grid h-full place-items-center py-1 pr-2.5 pl-1 text-muted hover:text-accent"
              >
                <Download size={12} />
              </a>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
