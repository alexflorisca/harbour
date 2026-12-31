import { Link } from 'react-router-dom'
import { ANYWHERE, goAction, keysOf, LISTS, moduleActions, pressed, useChanges, working, type Action } from '../lib/shortcuts'
import { useKeydown } from '../lib/useKeydown'
import type { Shortcut } from '../module'
import { useModules } from '../modules'
import type { Place } from '../shell/places'
import Keys from './Keys'
import SheetHeader from './SheetHeader'
import Sheet from './Sheet'

// Keys that are the same in every app, so they can't be changed.
const ALWAYS: Shortcut[] = [
  ['⌘← ⌘→', 'Back and forward'],
  ['@', 'Name a person, note or file'],
]
const IN_LISTS: Shortcut[] = [
  ['← →', 'Along a grid or tabs'],
  ['↵', 'Open'],
  ['Esc', 'Close, or clear the selection'],
]
const SEARCH: Shortcut[] = [
  ['↓', 'To the first result'],
  ['← →', 'Change what’s searched'],
  ['←', 'From what you opened, back to the search'],
]
const NOTES: Shortcut[] = [
  ['⌘click', 'Select several'],
  ['⌘⌫', 'Move to trash'],
  ['⌘B ⌘I', 'Bold and italic'],
  ['⌘G ⇧⌘G', 'Next and previous match'],
]

const SHORTCUTS = ANYWHERE.find((a) => a.id === 'app.shortcuts')!

/** The keyboard shortcuts, opened with ⌘? or "?". Esc, "?", the X or a click outside closes it. */
export default function Shortcuts({ places, onClose }: { places: Place[]; onClose: () => void }) {
  const { modules } = useModules()
  const changes = useChanges()
  // Held with ⌘ it's handled where it opens, so it toggles.
  useKeydown((e) => {
    const chord = pressed(e)
    if (chord && !chord.includes('⌘') && keysOf(SHORTCUTS).includes(chord)) onClose()
  })
  const now = (actions: readonly Action[]): Shortcut[] =>
    actions.flatMap((a) => {
      const keys = [...working(a, changes), ...(a.also ? [a.also] : [])]
      return keys.length ? [[keys.join(' or '), a.what]] : []
    })
  const groups: { title: string; keys: Shortcut[] }[] = [
    { title: 'Go to', keys: now(places.map(goAction)).map(([key, what]) => [`G then ${key}`, what]) },
    { title: 'Lists', keys: [...now(LISTS), ...IN_LISTS] },
    { title: 'Anywhere', keys: [...now(ANYWHERE), ...ALWAYS] },
    { title: 'Search', keys: SEARCH },
    { title: 'Notes', keys: NOTES },
    ...modules.flatMap((m) => {
      if (!m.shortcuts) return []
      const { actions, fixed } = moduleActions(m.name, m.shortcuts.keys)
      return [{ title: m.shortcuts.title, keys: [...now(actions), ...fixed] }]
    }),
  ]
  return (
    <Sheet label="Keyboard shortcuts" size="wide" onClose={onClose}>
      <SheetHeader title="Keyboard shortcuts" onClose={onClose} className="mb-3" />
      <div className="-mx-5 min-h-0 overflow-auto px-5">
        <div className="gap-10 md:columns-2 lg:columns-3">
          {groups.map(({ title, keys }) => (
            <section key={title} className="mb-5 break-inside-avoid">
              <h3 className="mb-1.5 group-label">{title}</h3>
              <dl>
                {keys.map(([combo, what]) => (
                  <div key={what} className="flex items-baseline justify-between gap-4 py-1 text-sm">
                    <dt className="text-muted">{what}</dt>
                    <dd className="shrink-0">
                      <Keys combo={combo} />
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
        <Link to="/settings?tab=keyboard" onClick={onClose} className="btn-text inline-block">
          Change shortcuts
        </Link>
      </div>
    </Sheet>
  )
}
