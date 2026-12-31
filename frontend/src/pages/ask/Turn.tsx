import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Check, Copy, FilePlus2, Loader2, Mail } from 'lucide-react'
import { Fragment, useEffect, useState, type ReactNode } from 'react'
import Markdown from 'react-markdown'
import { Link, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type AskPerson, type AskSource } from '../../api'
import { Actions } from '../../components/ActionReview'
import { DriveText } from '../../components/DriveText'
import { answerToHtml } from '../../lib/answerNote'
import { plural } from '../../lib/format'
import { phoneUrl, rehypePhones } from '../../lib/rehypePhones'
import { answerParts, type Part } from './answerParts'
import { Found, useOpenFound } from './Found'
import { useConversation, type Turn } from './useConversation'
import { copyText } from '../../lib/copy'

export function TurnView({ turn, local, noGmail }: { turn: Turn; local: boolean; noGmail: boolean }) {
  const { openSource } = useOpenFound()
  const link = linker(turn)

  return (
    <div className="space-y-3">
      <h2 className="text-xl leading-snug font-semibold tracking-tight">
        <DriveText text={turn.question} />
      </h2>
      {(turn.status === 'searching' || (turn.status === 'answering' && !turn.answer)) && <Progress turn={turn} local={local} />}
      {turn.toAdd && <ToAdd turn={turn} toAdd={turn.toAdd} />}
      {turn.answer && (
        <div className="prose prose-sm max-w-none text-[0.9375rem] leading-relaxed dark:prose-invert">
          {/* Sources can contain text written by anyone, so the answer may not load images or link off-site. */}
          <Markdown
            disallowedElements={['img']}
            rehypePlugins={[rehypePhones]}
            urlTransform={phoneUrl(sameOrigin)}
            components={{
              p: ({ children }) => <p>{link(children)}</p>,
              li: ({ children }) => <li>{link(children)}</li>,
              strong: ({ children }) => <strong>{link(children)}</strong>,
              em: ({ children }) => <em>{link(children)}</em>,
              a: ({ children, href, className }) =>
                href ? (
                  <a href={href} className={className}>
                    {children}
                  </a>
                ) : (
                  <span>{children}</span>
                ),
            }}
          >
            {turn.answer}
          </Markdown>
        </div>
      )}
      {turn.status === 'done' && !turn.toAdd && !turn.cited.length && noGmail && <NoGmail />}
      {turn.status === 'answering' && turn.answer && (
        <span className="inline-block h-4 w-1.5 animate-pulse rounded-sm bg-accent align-middle" aria-label="Still writing" />
      )}
      {turn.status === 'error' && <p className="text-sm text-danger">{turn.error}</p>}
      {(turn.status === 'done' || turn.status === 'error') && <Found turn={turn} />}
      {!!turn.kept?.length && turn.status !== 'searching' && (
        <p className="text-xs text-muted">
          Not sent to the AI, because they look private:{' '}
          {turn.kept.map((s, i) => (
            <Fragment key={`${s.source}:${s.id}`}>
              {i > 0 && ', '}
              <button onClick={() => openSource(s)} className="font-medium text-accent hover:underline">
                {s.title}
              </button>
            </Fragment>
          ))}
        </p>
      )}
      {turn.status === 'done' && turn.answer && <AnswerActions turn={turn} />}
    </div>
  )
}

/** Something asked to be added, to check and save here. */
function ToAdd({ turn, toAdd }: { turn: Turn; toAdd: NonNullable<Turn['toAdd']> }) {
  const { settle, answerInstead } = useConversation()
  if (turn.saved !== undefined)
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        {turn.saved && <Check size={15} className="shrink-0 text-accent" />} {turn.saved || 'Nothing was added'}
      </p>
    )
  return (
    <div>
      <div className="animate-enter rounded-2xl border border-line bg-bg p-4">
        <Actions
          initial={toAdd.actions}
          kinds={toAdd.kinds}
          notes={toAdd.notes}
          onSaved={(what) => settle(turn, what)}
          onCancel={() => settle(turn, '')}
        />
      </div>
      <button onClick={() => answerInstead(turn)} className="tap mt-2 rounded-lg px-1 text-xs text-muted hover:text-ink">
        Answer this as a question instead
      </button>
    </div>
  )
}

/** Keep an answer: as a note that links to what it cites, or as Markdown to paste elsewhere. */
function AnswerActions({ turn }: { turn: Turn }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [saving, setSaving] = useState(false)
  const save = async () => {
    setSaving(true)
    try {
      const note = await api.createNote({
        title: turn.question.slice(0, 300),
        body_html: answerToHtml(turn.answer, turn.sources, turn.cited),
      })
      qc.invalidateQueries({ queryKey: ['items'] })
      navigate(`/?item=${note.id}`)
    } catch (e) {
      toast.error('Couldn’t save the answer', { description: (e as Error).message })
      setSaving(false)
    }
  }
  const copy = async () => {
    if (await copyText(turn.answer)) toast.success('Copied')
  }
  const button = 'btn-text btn-small'
  return (
    <div className="-ml-3 flex items-center">
      <button onClick={save} disabled={saving} className={button}>
        <FilePlus2 size={12} /> Save as note
      </button>
      <button onClick={copy} className={button}>
        <Copy size={12} /> Copy
      </button>
    </div>
  )
}

export function NoGmail() {
  return (
    <p className="flex w-fit items-center gap-2 rounded-lg bg-raised px-3 py-2 text-xs text-muted">
      <Mail size={13} className="shrink-0 text-faint" />
      <span>
        Your email isn’t connected, so it wasn’t searched.{' '}
        <Link
          to="/settings?tab=connections"
          className="font-medium text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
        >
          Connect it
        </Link>
      </span>
    </p>
  )
}

/** What is happening while the answer hasn't started: searching, then reading what was found, with the time so far. */
function Progress({ turn, local }: { turn: Turn; local: boolean }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  const seconds = Math.max(0, Math.round((now - turn.startedAt) / 1000))
  const found = turn.status === 'answering'
  const steps = turn.adding
    ? [{ label: 'Working out what to add', done: false }]
    : [
        ...(turn.planning ? [{ label: 'Working out what to look for', done: false }] : []),
        ...(turn.steps ?? []).map((label) => ({ label, done: found })),
        ...(turn.planning
          ? []
          : [
              {
                label: found ? `Found ${plural(turn.sources.length, 'item')}` : 'Searching your notes, emails, calendar and tasks',
                done: found,
              },
            ]),
        ...(found ? [{ label: local ? 'Writing an answer on this computer' : 'Writing an answer', done: false }] : []),
      ]
  return (
    <div className="rounded-2xl border border-line bg-bg p-4">
      <ul className="space-y-2 text-sm">
        {steps.map((step, i) => (
          <li key={i} className={clsx('flex items-center gap-2', step.done ? 'text-muted' : 'text-ink')}>
            {step.done ? <Check size={15} className="text-accent" /> : <Loader2 size={15} className="animate-spin text-accent" />}
            {step.label}
            {!step.done && seconds >= 2 && <span className="text-xs text-faint tabular-nums">{seconds}s</span>}
          </li>
        ))}
      </ul>
      {found && local && seconds >= 4 && (
        <p className="mt-2 text-xs text-faint">The local model can take up to half a minute, longer the first time it loads.</p>
      )}
      <div className="mt-4 space-y-2" aria-hidden>
        {[92, 100, 76].map((w, i) => (
          <div key={i} className="h-3 animate-pulse rounded bg-raised" style={{ width: `${w}%` }} />
        ))}
      </div>
    </div>
  )
}

function sameOrigin(url: string): string {
  try {
    const u = new URL(url, window.location.origin)
    return u.origin === window.location.origin ? u.href : ''
  } catch {
    return ''
  }
}

type Linker = (children: ReactNode) => ReactNode

/** Makes what an answer's words name open it: "[2]" its source, a person their contact, an address an email to it. */
function linker(turn: Turn): Linker {
  const sources = new Map(turn.sources.map((s) => [s.n, s]))
  const known = (n: number) => sources.has(n)
  const show = (part: Part<AskPerson>, key?: number): ReactNode => {
    if (part.kind === 'text') return <DriveText key={key} text={part.text} />
    if (part.kind === 'person') return <PersonLink key={key} person={part.person} text={part.text} />
    if (part.kind === 'address')
      return (
        <a key={key} href={`mailto:${part.text}`} className={QUIET_LINK}>
          {part.text}
        </a>
      )
    return (
      <span key={key} className="whitespace-nowrap">
        {part.before && show(part.before)}
        {part.ns.map((n, i) => (
          <Mark key={i} source={sources.get(n)!} />
        ))}
        {part.after}
      </span>
    )
  }
  const walk: Linker = (node) => {
    if (Array.isArray(node)) return node.map((n, i) => <Fragment key={i}>{walk(n)}</Fragment>)
    return typeof node === 'string' ? answerParts(node, known, turn.people).map(show) : node
  }
  return walk
}

// Break anywhere: an address can be wider than a phone.
const QUIET_LINK =
  'font-[inherit] text-inherit underline decoration-accent/40 underline-offset-[3px] [overflow-wrap:anywhere] hover:decoration-accent'

function PersonLink({ person, text }: { person: AskPerson; text: string }) {
  const { openPerson } = useOpenFound()
  return (
    <button onClick={() => openPerson(person)} title={`Open ${person.name}`} className={`inline text-left ${QUIET_LINK}`}>
      {text}
    </button>
  )
}

function Mark({ source }: { source: AskSource }) {
  const { openSource } = useOpenFound()
  return (
    <button
      onClick={() => openSource(source)}
      title={source.title}
      className="ml-1 inline-grid size-[18px] translate-y-[-1px] place-items-center rounded-full bg-accent-soft align-middle text-[0.625rem] font-semibold text-accent no-underline hover:bg-accent hover:text-white"
    >
      {source.n}
    </button>
  )
}
