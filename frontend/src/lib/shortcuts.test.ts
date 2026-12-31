// @vitest-environment happy-dom
import { afterEach, expect, test } from 'vitest'
import { modules } from '../modules'
import {
  ANYWHERE,
  appPressed,
  browserKeeps,
  goAction,
  letterFor,
  LISTS,
  moduleActions,
  pressed,
  refuse,
  setChanges,
  working,
  type Action,
} from './shortcuts'

afterEach(() => setChanges({}))

const key = (key: string, code: string, held: Partial<Record<'altKey' | 'shiftKey' | 'metaKey' | 'ctrlKey', boolean>> = {}) =>
  new KeyboardEvent('keydown', { key, code, ...held })
const alt = { altKey: true }
const meta = { metaKey: true }
const shift = { shiftKey: true }

const mail: Action[] = moduleActions('mail', [
  ['E', 'Archive'],
  ['C', 'Write an email'],
  ['⌘↵', 'Send'],
]).actions
const calendar: Action[] = moduleActions('calendar', [['D', 'Day']]).actions
const go = [goAction({ key: 'h', label: 'Home' }), goAction({ key: 't', label: 'Tasks' })]
const all: Action[] = [...ANYWHERE, ...LISTS, ...mail, ...calendar, ...go]
const named = (id: string) => all.find((a) => a.id === id)!

test('keys are read as they are written, on any keyboard', () => {
  expect(pressed(key('n', 'KeyN'))).toBe('N')
  // Option makes other characters on a Mac, and some wait for the next key.
  expect(pressed(key('Dead', 'KeyN', alt))).toBe('⌥N')
  expect(pressed(key('™', 'Digit2', alt))).toBe('⌥2')
  expect(pressed(key('k', 'KeyK', { ctrlKey: true }))).toBe('⌘K')
  expect(pressed(key('K', 'KeyK', { ...meta, ...shift }))).toBe('⇧⌘K')
  // A Dvorak keyboard says what its letters are, and a Russian one where they are.
  expect(pressed(key('j', 'KeyC'))).toBe('J')
  expect(pressed(key('о', 'KeyJ'))).toBe('J')
  expect(pressed(key('?', 'Slash', shift))).toBe('?')
  expect(pressed(key('/', 'Slash', { ...meta, ...shift }))).toBe('⌘?')
  expect(pressed(key('Backspace', 'Backspace', meta))).toBe('⌘⌫')
  expect(pressed(key('Backspace', 'Backspace'))).toBeNull()
  for (const [k, code] of [
    ['Enter', 'Enter'],
    ['ArrowUp', 'ArrowUp'],
    [' ', 'Space'],
    ['Meta', 'MetaLeft'],
    ['Escape', 'Escape'],
  ])
    expect(pressed(key(k, code, meta))).toBeNull()
})

test('a new note has both its keys, and a changed shortcut only the new ones', () => {
  expect(appPressed(key('n', 'KeyN', meta))).toBe('app.note')
  expect(appPressed(key('n', 'KeyN', alt))).toBe('app.note')
  setChanges({ 'app.note': ['⌘J'], 'mail.e': ['Y'], 'mail.c': [] })
  expect(appPressed(key('n', 'KeyN', meta))).toBeNull()
  expect(appPressed(key('j', 'KeyJ', meta))).toBe('app.note')
  expect(letterFor(key('y', 'KeyY'), 'mail', 'ec')).toBe('e')
  expect(letterFor(key('e', 'KeyE'), 'mail', 'ec')).toBeNull()
  expect(letterFor(key('c', 'KeyC'), 'mail', 'ec')).toBeNull()
})

test('keys that already do something are refused, and it says what', () => {
  expect(refuse('⌘K', named('app.note'), all)).toContain('Search everything')
  expect(refuse('J', named('mail.e'), all)).toContain('Next')
  expect(refuse('C', named('mail.e'), all)).toContain('Write an email')
  expect(refuse('E', named('app.here'), all)).toContain('Archive')
  expect(refuse('⌘C', named('app.note'), all)).toBeTruthy()
  expect(refuse('⌘⌫', named('app.note'), all)).toBeTruthy()
  expect(refuse('⌘⌫', named('lists.trash'), all)).toBeNull()
  expect(refuse('G', named('app.here'), all)).toBeTruthy()
  expect(refuse('⌘J', named('app.note'), all)).toBeNull()
  // Two modules' pages are never both open, and the letters after G are apart from everything.
  expect(refuse('D', named('mail.e'), all)).toBeNull()
  expect(refuse('C', named('go.h'), all)).toBeNull()
  expect(refuse('T', named('go.h'), all)).toContain('Tasks')
  expect(refuse('⌥T', named('go.h'), all)).toBeTruthy()
  // What was changed is free again.
  expect(refuse('⌘K', named('app.note'), all, { 'app.search': ['⌘J'] })).toBeNull()
})

test('a browser’s tab keeps ⌘N, so the other key is the one shown', () => {
  expect(browserKeeps('⌘N')).toBe(true)
  expect(working(named('app.note'))).toEqual(['⌥N'])
})

test('no two usual shortcuts share a key', () => {
  const every = [...ANYWHERE, ...LISTS, ...modules.flatMap((m) => (m.shortcuts ? moduleActions(m.name, m.shortcuts.keys).actions : []))]
  for (const a of every) for (const k of a.usual) expect(refuse(k, a, every), `${a.what} ${k}`).toBeNull()
})
