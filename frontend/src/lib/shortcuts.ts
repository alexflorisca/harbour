/**
 * The keys that do things, which anyone can change in Settings → Keyboard. A shortcut has an id, `<where>.<its usual
 * key>`, and its usual keys. What was changed is kept with the library, so every device follows it.
 *
 * Keys are written the Mac way: "⌘K", "⌥N", "⇧⌘G", "N". ⌘ is Ctrl on Windows and Linux.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useSyncExternalStore } from 'react'
import { api, type Capabilities } from '../api'
import type { Shortcut } from '../module'
import { desktop } from './desktop'
import { MAC } from './keys'
import { showError } from './showError'
import { takesText } from './useKeydown'

/** A shortcut that can be changed. */
export interface Action {
  id: string
  what: string
  /** Its usual keys. */
  usual: string[]
  /** A key that always does it as well. */
  also?: string
}

/** Work on every page. */
export const ANYWHERE = [
  { id: 'app.search', what: 'Search everything', usual: ['⌘K'] },
  { id: 'app.here', what: 'Add to this page', usual: ['N'] },
  { id: 'app.note', what: 'New note', usual: ['⌘N', '⌥N'] },
  { id: 'app.task', what: 'New task', usual: ['⌥T'] },
  { id: 'app.ai', what: 'Quick add', usual: ['⌥A'] },
  { id: 'app.speak', what: 'Quick add by speaking', usual: ['⌥R'] },
  { id: 'app.find', what: 'Search this list', usual: ['/'] },
  { id: 'app.shortcuts', what: 'Keyboard shortcuts', usual: ['⌘?', '?'] },
] as const satisfies readonly Action[]

export type AppAction = (typeof ANYWHERE)[number]['id']

export const LISTS: Action[] = [
  { id: 'lists.j', what: 'Next', usual: ['J'], also: '↓' },
  { id: 'lists.k', what: 'Previous', usual: ['K'], also: '↑' },
  { id: 'lists.x', what: 'Tick off a task or habit', usual: ['X'] },
  { id: 'lists.trash', what: 'Move what’s open to the trash', usual: ['⌘⌫'] },
]

/** Where G and a letter goes. Only the letter can change. */
export const goAction = (place: { key: string; label: string }): Action => ({
  id: `go.${place.key}`,
  what: place.label,
  usual: [place.key.toUpperCase()],
})

/** A module's shortcuts, by whether they can be changed: those that are a letter can. */
export function moduleActions(name: string, all: Shortcut[]) {
  const letter = ([keys]: Shortcut) => /^[A-Z]$/.test(keys)
  return {
    actions: all.filter(letter).map(([key, what]): Action => ({ id: `${name}.${key.toLowerCase()}`, what, usual: [key] })),
    fixed: all.filter((s) => !letter(s)),
  }
}

// ---------- what was changed ----------

/** The keys chosen for each shortcut that was changed, by id. None means it has no key. */
export type Changes = Record<string, string[]>

const KEPT = 'shortcuts'

function kept(): Changes {
  try {
    return JSON.parse(localStorage.getItem(KEPT) ?? '{}')
  } catch {
    return {}
  }
}

let changes: Changes = kept()
const listeners = new Set<() => void>()
const listen = (fn: () => void) => {
  listeners.add(fn)
  return () => void listeners.delete(fn)
}

export function setChanges(next: Changes) {
  if (JSON.stringify(next) === JSON.stringify(changes)) return
  changes = next
  localStorage.setItem(KEPT, JSON.stringify(next))
  listeners.forEach((fn) => fn())
}

export const useChanges = () => useSyncExternalStore(listen, () => changes)

/** Follows what was changed on any device. The last answer is kept on this one, so the keys are right from the start. */
export function useFollowShortcuts() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const loaded = !!caps.data
  const saved = caps.data?.shortcuts
  useEffect(() => {
    if (loaded) setChanges(saved ?? {})
  }, [loaded, saved])
}

/** Saves the changes, at once here and then for every device. */
export function useSaveShortcuts() {
  const qc = useQueryClient()
  const show = (shortcuts: Changes | null) => {
    setChanges(shortcuts ?? {})
    qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, shortcuts })
  }
  return useMutation({
    mutationFn: api.setShortcuts,
    onMutate: show,
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ['capabilities'] })
      showError(e)
    },
  })
}

/** The keys a shortcut has now. */
export const keysOf = ({ id, usual }: Pick<Action, 'id' | 'usual'>, now = changes): string[] => now[id] ?? usual

const appAction = (id: AppAction): Action => ANYWHERE.find((a) => a.id === id)!

// ---------- keys pressed ----------

const MODIFIERS = /^[⌥⇧⌘]*/

/** The keys pressed, written as shortcuts are, or null for ones that can't be a shortcut (Enter, an arrow, ⌘ alone). */
export function pressed(e: KeyboardEvent): string | null {
  // AltGr types letters. It comes with Ctrl on Windows and without Alt on Linux; on a Mac, Firefox calls ⌥ alone that.
  if (e.isComposing || (e.getModifierState?.('AltGraph') && (e.ctrlKey || !e.altKey))) return null
  // On a Mac ⌃ is another key than ⌘: ⌃N moves down a line.
  if (MAC && e.ctrlKey && !e.metaKey) return null
  const mod = e.metaKey || e.ctrlKey
  // With ⌥ a key gives another character (⌥N is ˜), and other alphabets have none of ours, so the key itself is read.
  const place = /^(?:Key|Digit)(.)$/.exec(e.code ?? '')?.[1]
  let key = /^F\d{1,2}$/.test(e.key) ? e.key : e.key?.length === 1 && e.key !== ' ' ? e.key.toUpperCase() : ''
  if (place && (e.altKey || (/[A-Z]/.test(place) && !/^[A-Z]$/.test(key)))) key = place
  // By itself it only ever deletes text.
  if (mod && (e.key === 'Backspace' || e.key === 'Delete')) key = '⌫'
  // With ⌘ held, ⇧/ may still say "/".
  if (key === '/' && e.shiftKey && mod) key = '?'
  if (!key) return null
  // A sign says for itself that ⇧ was held: "?" rather than "⇧?".
  const shift = e.shiftKey && (/^[A-Z]$/.test(key) || key.length > 1 || e.altKey) ? '⇧' : ''
  return `${e.altKey ? '⌥' : ''}${shift}${mod ? '⌘' : ''}${key}`
}

/** Whether keys pressed are typing when a text field has the focus: letters, and ⌥ and a letter (ñ, ń). */
export const types = (chord: string) => !chord.includes('⌘')

/** The shortcut for the whole app that was pressed. */
export function appPressed(e: KeyboardEvent): AppAction | null {
  const chord = pressed(e)
  if (!chord) return null
  const found = ANYWHERE.find((a) => keysOf(a).includes(chord))
  if (found) return found.id
  // Some browsers on a Mac keep ⌘? for their Help menu.
  return chord === '⌘/' && keysOf(appAction('app.shortcuts')).includes('⌘?') ? 'app.shortcuts' : null
}

/** Whether what's open is to go to the trash. While typing the same keys delete words. */
export function trashPressed(e: KeyboardEvent): boolean {
  const chord = takesText(e.target) || e.repeat ? null : pressed(e)
  return !!chord && keysOf(LISTS.find((a) => a.id === 'lists.trash')!).includes(chord)
}

/**
 * Which of these letters the key pressed stands for: `letterFor(e, 'mail', 'cel')` gives "e" for E, or for whatever
 * E was changed to. Null for anything else, and while typing.
 */
export function letterFor(e: KeyboardEvent, where: string, letters: Iterable<string>): string | null {
  const chord = takesText(e.target) ? null : pressed(e)
  if (!chord) return null
  for (const letter of letters) if (keysOf({ id: `${where}.${letter}`, usual: [letter.toUpperCase()] }).includes(chord)) return letter
  return null
}

// ---------- which keys can be chosen ----------

/** Whether Harbour has a window of its own (the Mac, Windows and Linux apps, or installed from the browser) rather
 * than a tab. */
const ownWindow = () =>
  !!desktop || /\bRecallMac\b/.test(navigator.userAgent) || !!window.matchMedia?.('(display-mode: standalone)').matches

/** Keys that a browser never gives to the page in a tab. */
export const browserKeeps = (chord: string) => ['⌘N', '⌘T', '⇧⌘N', '⇧⌘T'].includes(chord) && !ownWindow()

// Editing text, moving through matches, and closing or reloading the window.
const TAKEN = 'A C V X Z Y B I U G W Q R H M'
  .split(' ')
  .flatMap((k) => [`⌘${k}`, `⇧⌘${k}`])
  .concat('F5')

/** Why keys can't be this shortcut's, or null when they can. `all` is every shortcut there is. */
export function refuse(chord: string, action: Action, all: Action[], now = changes): string | null {
  const place = (id: string) => id.split('.')[0]
  const here = place(action.id)
  if (here === 'go') {
    if (!/^[A-Z]$/.test(chord)) return 'Choose a letter, to press after G'
    if (chord === 'G') return 'G comes first already'
  } else if (chord === 'G') return 'G starts “Go to”'
  else if (TAKEN.includes(chord) || (chord.endsWith('⌫') && !action.usual.includes(chord))) return 'That’s used for text or for the window'
  // Each module's keys work on its own pages, so they only have to differ from each other and from the app's.
  const meets = (other: string) =>
    here === 'go' || other === 'go' ? here === other : here === other || [here, other].some((p) => p === 'app' || p === 'lists')
  const other = all.find((a) => a.id !== action.id && meets(place(a.id)) && keysOf(a, now).includes(chord))
  return other ? `That’s “${other.what}” already` : null
}

// ---------- showing them ----------

/** The keys that work here, the best first: a browser's own are left out in a tab. */
export const working = (action: Action, now = changes) => keysOf(action, now).filter((k) => !browserKeeps(k))

/** Gives the first key of a shortcut for the whole app, or of a page by its letter after G, to show beside a button. */
export function useHints() {
  const now = useChanges()
  return {
    hint: (id: AppAction): string | undefined => working(appAction(id), now)[0],
    goHint: (letter: string) => {
      const key = keysOf(goAction({ key: letter, label: '' }), now)[0]
      return key && `G then ${key}`
    },
  }
}

/** "⇧⌘G" as the keys to draw: ⇧⌘, then G. */
export const parts = (chord: string) => {
  const held = MODIFIERS.exec(chord)![0]
  return held ? [held, chord.slice(held.length)] : [chord]
}
