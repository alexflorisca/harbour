import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { CalendarDays, ChevronDown, Flag, Hash, Loader2, Pencil, Repeat, UserRound } from 'lucide-react'
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import Choose from './Choose'
import { api, type MeantPerson, type NoteRef, type SpokenKind, type VoiceAction } from '../api'
import { whenLabel, repeatLabel } from '../lib/tasks'

/** The sheet (a dialog on wider screens) that spoken commands and scanned lists are checked in. */
export { default as Sheet } from './Sheet'
import Sheet from './Sheet'
import { CloseButton } from './SheetHeader'
import { plural } from '../lib/format'
import { alongParts } from '../lib/parts'
import { topmost } from '../lib/rows'
import { useKeydown } from '../lib/useKeydown'

const kindOf = (a: VoiceAction) => (a.type === 'module' ? a.kind : a.type)

/** The same words kept as something else. */
function as({ kind, label }: SpokenKind, text: string): VoiceAction {
  if (kind === 'task') return { type: 'task', text, due: null, time: null, repeat: null, list: null, priority: 0 }
  if (kind === 'note') return { type: 'note', text }
  return { type: 'module', kind, label, text }
}

/** What something said or written can be changed to when it was taken for the wrong thing. */
interface Choices {
  kinds?: SpokenKind[]
  /** Notes to add to, besides those an action offers itself. */
  notes?: NoteRef[]
}

/** Check what was found in something said or written, edit or untick it, then save. */
export default function ActionReview({
  label,
  source,
  note,
  onClose,
  onSaved = onClose,
  ...rest
}: {
  label: string
  /** What they were found in: the words heard, or the page read. */
  source: ReactNode
  /** Something to know about how they were read. */
  note?: string
  initial: VoiceAction[]
  onClose: () => void
  onSaved?: () => void
} & Choices) {
  return (
    // Closing would lose what was said or scanned, so a slip of the finger can't.
    <Sheet label={label} onClose={onClose} swipeToClose={false}>
      <div className="flex items-start gap-2" onKeyDown={alongParts}>
        <div className="min-w-0 flex-1 text-sm text-muted italic">{source}</div>
        <CloseButton onClick={onClose} />
      </div>
      <p className="mt-3 text-xs text-muted">Edit any wording, untick what you don’t want, then save.</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
      <Actions {...rest} ownSheet onSaved={onSaved} onCancel={onClose} />
    </Sheet>
  )
}

/** The actions themselves, to edit, untick and save. `onSaved` is told what was saved, as in "1 task, 1 note". */
export function Actions({
  initial,
  kinds = [],
  notes = [],
  ownSheet,
  onSaved,
  onCancel,
}: {
  initial: VoiceAction[]
  /** They have a sheet to themselves, so Enter saves as soon as it opens. */
  ownSheet?: boolean
  onSaved: (what: string) => void
  onCancel: () => void
} & Choices) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [actions, setActions] = useState(() => initial.map((a) => ({ ...a, keep: true })))
  const [saving, setSaving] = useState(false)

  const save = async () => {
    const chosen = actions.filter((a) => a.keep && a.text.trim()).map(({ keep: _, ...a }) => a)
    if (!chosen.length || saving) return
    setSaving(true)
    try {
      const made = await api.voiceApply(chosen)
      const others = made.others ?? []
      // A module's own pages show what it saved.
      if (others.length) qc.invalidateQueries()
      qc.invalidateQueries({ queryKey: ['tasks'] })
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      const added = made.added ?? []
      for (const { id } of added) qc.invalidateQueries({ queryKey: ['item', id] })
      const failed = made.failed ?? []
      // Only the ones that didn't save stay on screen, so saving again can't add the others twice.
      if (failed.length) {
        toast.error(`Couldn’t save ${failed.length === 1 ? 'one item' : `${failed.length} items`}`, {
          description: 'They’re still here to try again.',
        })
        setActions((all) => all.filter((a) => a.keep && failed.includes(a.text.trim())))
      }
      const parts = [
        made.tasks.length && plural(made.tasks.length, 'task'),
        made.notes.length && plural(made.notes.length, 'note'),
        ...[...new Set(others.map((o) => o.label))].map((l) => l.toLowerCase()),
      ].filter(Boolean)
      const into = [...new Set(added.map((n) => n.title || 'Untitled'))].map((t) => `“${t}”`).join(' and ')
      const what = [parts.length && `Saved: ${parts.join(', ')}`, into && `Added to ${into}`].filter(Boolean).join('. ')
      if (what) toast.success(what)
      if (!failed.length) onSaved(what)
      // Some have more to do, such as an email to read over and send. With several, they wait where they are kept.
      const opens = others.flatMap((o) => o.open ?? [])
      if (!failed.length && opens.length === 1) navigate(opens[0])
    } catch (e) {
      toast.error('Couldn’t save', { description: (e as Error).message })
    } finally {
      setSaving(false)
    }
  }

  const kept = actions.filter((a) => a.keep).length
  const saveButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (ownSheet) saveButton.current?.focus({ preventScroll: true })
  }, [ownSheet])

  /** Enter saves from anywhere but a button, which it presses. ⇧Enter is a new line, and so is Enter on a touch keyboard. */
  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    alongParts(e)
    if (e.key !== 'Enter' || e.defaultPrevented || e.shiftKey || e.nativeEvent.isComposing) return
    const on = e.target as HTMLElement
    // Still held from sending the words: nothing is saved before it has been seen.
    if (e.repeat) return e.preventDefault()
    if (on.matches('button, a') || (on.matches('textarea') && window.matchMedia('(pointer: coarse)').matches)) return
    e.preventDefault()
    void save()
  }
  // After a tap on nothing in particular, no part has the focus.
  useKeydown((e) => {
    if (e.key !== 'Enter' || e.repeat || e.defaultPrevented || e.target !== document.body) return
    if (!saveButton.current || document.querySelector('[role="menu"]') || !topmost()?.contains(saveButton.current)) return
    e.preventDefault()
    void save()
  }, ownSheet)
  const update = (i: number, change: Partial<VoiceAction & { keep: boolean }>) =>
    setActions((all) => all.map((a, j) => (j === i ? ({ ...a, ...change } as typeof a) : a)))

  return (
    <div className="contents" onKeyDown={onKeyDown}>
      <ul className="-mx-2 mt-2 min-h-0 flex-1 space-y-1 overflow-y-auto">
        {actions.map((a, i) => (
          <li key={i} className="flex items-start gap-3 rounded-xl px-2 py-1.5">
            <input
              type="checkbox"
              checked={a.keep}
              onChange={(e) => update(i, { keep: e.target.checked })}
              className="mt-2.5 size-4 shrink-0"
              aria-label={`Keep “${a.text}”`}
            />
            <div className={clsx('min-w-0 flex-1', !a.keep && 'opacity-50')}>
              <label className="flex items-center gap-2 rounded-lg border border-line bg-raised/50 px-2.5 py-1.5 focus-within:border-accent hover:border-faint">
                {a.type === 'task' ? (
                  <input
                    value={a.text}
                    onChange={(e) => update(i, { text: e.target.value })}
                    aria-label="Edit"
                    className="min-w-0 flex-1 bg-transparent text-[0.9375rem] outline-none md:text-sm"
                  />
                ) : (
                  <textarea
                    value={a.text}
                    onChange={(e) => update(i, { text: e.target.value })}
                    aria-label="Edit"
                    rows={1}
                    className="field-sizing-content block max-h-60 min-w-0 flex-1 resize-none bg-transparent text-[0.9375rem] outline-none md:text-sm"
                  />
                )}
                <Pencil size={13} className="shrink-0 text-faint" aria-hidden />
              </label>
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted">
                <Kind
                  action={a}
                  kinds={kinds}
                  onChange={(k) => setActions((all) => all.map((b, j) => (j === i ? { ...as(k, a.text), keep: a.keep } : b)))}
                />
                {a.type === 'module' && a.detail && <span>{a.detail}</span>}
                {a.type === 'module' && a.calendars && (
                  <Choice
                    label="Calendar"
                    shown={a.calendars.find((c) => c.id === a.account)?.name}
                    value={a.account ?? ''}
                    options={a.calendars.map((c) => ({ value: c.id, label: c.name }))}
                    onChange={(account) => update(i, { account })}
                  />
                )}
                {a.type === 'note' && <Into action={a} recent={notes} onChange={(into) => update(i, { into })} />}
                {a.people?.map((p) => (
                  <Who
                    key={p.said}
                    person={p}
                    onChange={(name) =>
                      update(i, {
                        text: a.text.replace(p.name, name),
                        people: a.people!.map((q) => (q === p ? { ...p, name } : q)),
                      })
                    }
                  />
                ))}
                {a.type === 'task' && (
                  <>
                    {a.due && (
                      <span className="flex items-center gap-1">
                        <CalendarDays size={11} /> {whenLabel(a)}
                      </span>
                    )}
                    {a.repeat && (
                      <span className="flex items-center gap-1">
                        <Repeat size={11} /> {repeatLabel(a.repeat)}
                      </span>
                    )}
                    {a.list && (
                      <span className="flex items-center gap-1">
                        <Hash size={11} /> {a.list}
                      </span>
                    )}
                    {!!a.priority && (
                      <span className="flex items-center gap-1">
                        <Flag size={11} /> Priority {a.priority}
                      </span>
                    )}
                  </>
                )}
              </div>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex items-center justify-end gap-2">
        <button onClick={onCancel} className="rounded-full px-4 py-2 text-sm text-muted hover:text-ink">
          Cancel
        </button>
        <button
          ref={saveButton}
          data-first
          onClick={save}
          disabled={!kept || saving}
          className="inline-flex items-center gap-2 rounded-full btn-accent bg-accent px-5 py-2 text-sm font-medium text-white transition disabled:opacity-40"
        >
          {saving && <Loader2 size={14} className="animate-spin" />}
          Save {kept > 1 ? `${kept} items` : ''}
        </button>
      </div>
    </div>
  )
}

/** What an action will be saved as. Tapping it offers the others, when it is something that could be any of them. */
function Kind({ action, kinds, onChange }: { action: VoiceAction; kinds: SpokenKind[]; onChange: (kind: SpokenKind) => void }) {
  const kind = kindOf(action)
  const label = action.type === 'module' ? action.label : action.type === 'note' ? 'Note' : 'Task'
  if (!kinds.some((k) => k.kind === kind)) return <span>{label}</span>
  return (
    <Choice
      label="Save as"
      shown={label}
      value={kind}
      options={kinds.map((k) => ({ value: k.kind, label: k.label }))}
      onChange={(value) => onChange(kinds.find((k) => k.kind === value)!)}
    />
  )
}

/** The note that words will be added to, or that they start a new one. */
function Into({
  action,
  recent,
  onChange,
}: {
  action: Extract<VoiceAction, { type: 'note' }>
  recent: NoteRef[]
  onChange: (into: NoteRef | null) => void
}) {
  const { into, options = [] } = action
  // Looking for a note and not finding it is worth saying, until another is chosen.
  const [chosen, setChosen] = useState(false)
  const all = [...new Map([...(into ? [into] : []), ...options, ...recent].map((n) => [n.id, n])).values()]
  const shown = into ? `Add to “${into.title || 'Untitled'}”` : chosen ? 'New note' : (action.detail ?? 'New note')
  if (!all.length) return <span>{shown}</span>
  return (
    <Choice
      label="Add to"
      shown={shown}
      value={into?.id ?? ''}
      options={[{ value: '', label: 'New note' }, ...all.map((n) => ({ value: n.id, label: n.title || 'Untitled' }))]}
      onChange={(id) => {
        setChosen(true)
        onChange(all.find((n) => n.id === id) ?? null)
      }}
    />
  )
}

/** Who someone called by first name was taken to be. */
function Who({ person: { said, name, options }, onChange }: { person: MeantPerson; onChange: (name: string) => void }) {
  return (
    <Choice
      label={`Who “${said}” is`}
      shown={
        <>
          <UserRound size={11} className="shrink-0" /> {name === said ? `Which ${said}?` : name}
        </>
      }
      value={name}
      options={[...options.map((o) => ({ value: o, label: o })), { value: said, label: `Just “${said}”` }]}
      onChange={onChange}
    />
  )
}

/** A small label that opens a list of what it could be instead. */
function Choice({
  label,
  shown,
  value,
  options,
  onChange,
}: {
  label: string
  shown: ReactNode
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
}) {
  return (
    <Choose
      label={label}
      value={value}
      options={options}
      onChange={onChange}
      heading
      className="tap relative flex min-w-0 items-center gap-0.5 font-medium text-accent"
    >
      <span className="flex min-w-0 items-center gap-1 truncate">{shown}</span> <ChevronDown size={11} className="shrink-0" />
    </Choose>
  )
}
