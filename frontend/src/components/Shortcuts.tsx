import { Fragment } from 'react'
import { keys as named } from '../lib/keys'
import { useKeydown } from '../lib/useKeydown'
import type { Shortcut } from '../module'
import { useModules } from '../modules'
import type { Place } from '../shell/places'
import SheetHeader from './SheetHeader'
import Sheet from './Sheet'

const ANYWHERE: Shortcut[] = [
  ['⌘K', 'Search everything'],
  ['N', 'Add to this page'],
  ['⌥N', 'New note'],
  ['⌥T', 'New task'],
  ['⌥A', 'Add with AI'],
  ['⌥R', 'Speak'],
  ['⌘← ⌘→', 'Back and forward'],
  ['@', 'Name a person, note or file'],
  ['⌘? or ?', 'These shortcuts'],
]

const LISTS: Shortcut[] = [
  ['J K or ↓ ↑', 'Next and previous'],
  ['← →', 'Along a grid or tabs'],
  ['↵', 'Open'],
  ['X', 'Tick off a task or habit'],
  ['Esc', 'Close, or clear the selection'],
]

const NOTES: Shortcut[] = [
  ['/', 'Search this list'],
  ['⌘click', 'Select several'],
  ['⌘⌫', 'Move to trash'],
  ['⌘B ⌘I', 'Bold and italic'],
  ['⌘G ⇧⌘G', 'Next and previous match'],
]

/** The keyboard shortcuts, opened with ⌘? or "?". Esc, "?", the X or a click outside closes it. */
export default function Shortcuts({ places, onClose }: { places: Place[]; onClose: () => void }) {
  const { modules } = useModules()
  // ⌘? is handled where it opens, so it toggles.
  useKeydown((e) => e.key === '?' && !e.metaKey && !e.ctrlKey && onClose())
  const groups: { title: string; keys: Shortcut[] }[] = [
    { title: 'Go to', keys: places.map((p) => [`G then ${p.key.toUpperCase()}`, p.label]) },
    { title: 'Lists', keys: LISTS },
    { title: 'Anywhere', keys: ANYWHERE },
    { title: 'Notes', keys: NOTES },
    ...modules.flatMap((m) => m.shortcuts ?? []),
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
                  <div key={combo} className="flex items-baseline justify-between gap-4 py-1 text-sm">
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
      </div>
    </Sheet>
  )
}

/** "G then T" as two keys with a word between. */
function Keys({ combo }: { combo: string }) {
  return combo.split(' ').map((part, i) => (
    <Fragment key={i}>
      {i > 0 && ' '}
      {part === 'then' || part === 'or' ? (
        <span className="text-xs text-faint">{part}</span>
      ) : (
        <kbd className="inline-block min-w-5 rounded bg-raised px-1.5 py-0.5 text-center font-sans text-xs text-ink">{named(part)}</kbd>
      )}
    </Fragment>
  ))
}
