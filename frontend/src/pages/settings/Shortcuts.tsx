import { useQuery } from '@tanstack/react-query'
import { Keyboard, Plus, RotateCcw } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../../api'
import Keys from '../../components/Keys'
import { keys as named } from '../../lib/keys'
import { row } from '../../lib/rows'
import {
  ANYWHERE,
  browserKeeps,
  goAction,
  keysOf,
  LISTS,
  moduleActions,
  pressed,
  refuse,
  useChanges,
  useSaveShortcuts,
  type Action,
  type Changes,
} from '../../lib/shortcuts'
import { sayDone } from '../../lib/undo'
import { useModules } from '../../modules'
import { placesToGo } from '../../shell/places'
import { Card } from './parts'

const nothing = () => {}

/** Every shortcut that can be changed. Choosing its keys and pressing others changes them. */
export function ShortcutsCard() {
  const { modules } = useModules()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities }).data
  const changes = useChanges()
  const save = useSaveShortcuts()
  const places = placesToGo({ nav: { go: nothing }, caps, modules, goTo: nothing, openSettings: nothing })
  const groups: { title: string; actions: readonly Action[] }[] = [
    { title: 'Anywhere', actions: ANYWHERE },
    { title: 'Lists', actions: LISTS },
    ...modules.flatMap((m) => {
      const actions = m.shortcuts ? moduleActions(m.name, m.shortcuts.keys).actions : []
      return m.shortcuts && actions.length ? [{ title: m.shortcuts.title, actions }] : []
    }),
    { title: 'Go to, after G', actions: places.map(goAction) },
  ]
  const all = groups.flatMap((g) => g.actions)

  const change = (action: Action, keys: string[] | null) => {
    const next: Changes = { ...changes }
    if (!keys || (keys.length === action.usual.length && keys.every((k, i) => k === action.usual[i]))) delete next[action.id]
    else next[action.id] = keys
    save.mutate(next)
  }
  const resetAll = () => {
    save.mutate({})
    sayDone(
      'Usual shortcuts put back',
      () => save.mutateAsync(changes),
      () => {},
    )
  }

  return (
    <Card
      icon={<Keyboard size={18} />}
      title="Keyboard shortcuts"
      description="Choose a shortcut and press the keys you’d rather use. They’re the same on every computer you use Harbour on."
    >
      {groups.map(({ title, actions }) => (
        <section key={title}>
          <h3 className="mb-1 group-label">{title}</h3>
          <ul className="divide-y divide-line/60">
            {actions.map((a) => (
              <ShortcutRow key={a.id} action={a} all={all} changes={changes} onChange={(keys) => change(a, keys)} />
            ))}
          </ul>
        </section>
      ))}
      {Object.keys(changes).length > 0 && (
        <button onClick={resetAll} className="btn-text">
          Put back all the usual shortcuts
        </button>
      )}
    </Card>
  )
}

function ShortcutRow({
  action,
  all,
  changes,
  onChange,
}: {
  action: Action
  all: Action[]
  changes: Changes
  /** Null puts back the usual keys. */
  onChange: (keys: string[] | null) => void
}) {
  const now = keysOf(action, changes)
  // Which of its keys is being changed: a place in the list, or the one after the last to add another.
  const [at, setAt] = useState<number | null>(null)
  const line = useRef<HTMLLIElement>(null)
  const goes = action.id.startsWith('go.')

  /** Ends the choosing, with the focus on the keys that were chosen, so the arrows carry on from there. */
  const done = (keys?: string[]) => {
    if (keys) onChange(keys)
    const to = at ?? 0
    setAt(null)
    requestAnimationFrame(() => {
      const buttons = line.current?.querySelectorAll<HTMLElement>('button')
      buttons?.[Math.min(to, buttons.length - 1)]?.focus()
    })
  }
  const recorder = (i: number) => (
    <Recorder
      key="recorder"
      label={`Press keys for ${action.what}`}
      refuse={(chord) => refuse(chord, action, all, changes)}
      onKeys={(chord) => done([...now.slice(0, i), chord, ...now.slice(i + 1)].filter((k, n, list) => list.indexOf(k) === n))}
      onRemove={i < now.length ? () => done(now.filter((_, n) => n !== i)) : undefined}
      onCancel={(moved) => (moved ? setAt(null) : done())}
    />
  )

  return (
    <li ref={line} className="py-2">
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm">
        <span>{action.what}</span>
        <span className="flex flex-wrap items-center justify-end gap-1">
          {now.map((chord, i) =>
            at === i ? (
              recorder(i)
            ) : (
              <button
                key={chord}
                {...row()}
                onClick={() => setAt(i)}
                aria-label={`${action.what}: ${named(chord)}. Change`}
                className="press tap relative rounded-lg px-1.5 py-1 hover:bg-raised"
              >
                <Keys combo={chord} />
              </button>
            ),
          )}
          {at === now.length
            ? recorder(at)
            : (!goes || !now.length) && (
                <button
                  onClick={() => setAt(now.length)}
                  title={now.length ? 'Add another' : 'Add keys'}
                  aria-label={`Add keys for ${action.what}`}
                  className="press tap relative grid size-7 place-items-center rounded-full text-faint hover:bg-raised hover:text-ink"
                >
                  <Plus size={14} />
                </button>
              )}
          {changes[action.id] && (
            <button
              onClick={() => onChange(null)}
              title={`Back to ${action.usual.map(named).join(' or ')}`}
              aria-label={`Put back the usual keys for ${action.what}`}
              className="press tap relative grid size-7 place-items-center rounded-full text-faint hover:bg-raised hover:text-ink"
            >
              <RotateCcw size={14} />
            </button>
          )}
        </span>
      </div>
      {now.filter(browserKeeps).map((chord) => (
        <p key={chord} className="mt-0.5 text-xs text-muted">
          Your browser keeps {named(chord)} for itself. It works in Harbour’s own app
          {now.some((k) => !browserKeeps(k)) ? '; here, use the other.' : ', so add another to use here.'}
        </p>
      ))}
    </li>
  )
}

/** Waits for keys. It takes text, so no shortcut runs while it has the focus. */
function Recorder({
  label,
  refuse,
  onKeys,
  onRemove,
  onCancel,
}: {
  label: string
  refuse: (chord: string) => string | null
  onKeys: (chord: string) => void
  onRemove?: () => void
  /** `moved` when the focus has gone elsewhere already. */
  onCancel: (moved?: boolean) => void
}) {
  const [problem, setProblem] = useState<string | null>(null)
  return (
    <span className="flex flex-col items-end gap-1">
      <input
        autoFocus
        readOnly
        value=""
        placeholder="Press the keys"
        aria-label={label}
        className="field w-36 py-1 text-center text-sm"
        onBlur={() => onCancel(true)}
        onKeyDown={(e) => {
          if (e.key === 'Tab') return
          e.preventDefault()
          e.stopPropagation()
          if (e.key === 'Escape') return onCancel()
          const chord = pressed(e.nativeEvent)
          if (!chord && (e.key === 'Backspace' || e.key === 'Delete')) return onRemove?.()
          if (!chord || e.repeat) return
          const why = refuse(chord)
          if (why) setProblem(`${named(chord)}: ${why}`)
          else onKeys(chord)
        }}
      />
      <span role="status" className="text-xs text-muted">
        {problem ?? `Esc to cancel${onRemove ? `, ${named('⌫')} to remove` : ''}`}
      </span>
    </span>
  )
}
