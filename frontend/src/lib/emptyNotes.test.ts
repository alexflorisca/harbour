// @vitest-environment happy-dom
import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Item } from '../api'
import { later } from '../testing/hooks'
import { FakeNotes } from '../testing/notes'
import { keepDraft } from './drafts'
import { watchEmpty } from './emptyNotes'

let server: FakeNotes
let qc: QueryClient

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  server = new FakeNotes()
  qc = new QueryClient()
  vi.stubGlobal('fetch', server.fetch)
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

/** Opens a note, as a page showing it does. Returns what leaving it does. */
function open(fields: Partial<Item> = {}) {
  qc.setQueryData(['item', 'n1'], server.notes.get('n1') ?? server.add('n1', fields))
  return watchEmpty(qc, 'n1', [{ tag: 'recipe', isBlank: (html) => html === '<h2>Method</h2>' }])
}
const settle = (ms = 0) => vi.advanceTimersByTimeAsync(ms)
const kept = () => server.notes.has('n1')

describe('leaving a note', () => {
  it.each(['', '<p></p>', '<p>\u00a0 </p><p><br></p>'])('deletes one with nothing in it: %j', async (body_html) => {
    open({ body_html })()
    await settle()
    expect(kept()).toBe(false)
  })

  it.each<[string, Partial<Item>]>([
    ['text', { body_html: '<p>Call the vet</p>' }],
    ['a title', { title: 'Vet' }],
    ['a picture', { body_html: '<p><img src="/a.jpg"></p>' }],
    ['a table', { body_html: '<table><tr><td></td></tr></table>' }],
    ['a file', { files: [{ id: 'f' }] as Item['files'] }],
    ['a reminder', { reminders: [{ id: 'r' }] as Item['reminders'] }],
    ['an icon', { icon: '🏝️' }],
    ['a pin', { pinned: true }],
    ['somewhere it came from', { source: 'web' }],
  ])('keeps one with %s, without asking the server', async (_, fields) => {
    open(fields)()
    await settle()
    expect(kept()).toBe(true)
    expect(server.requests).toEqual([])
  })

  it('deletes one with only what its template came with', async () => {
    server.fetch = async () => Response.json({ discarded: true })
    vi.stubGlobal('fetch', server.fetch)
    open({ title: 'New recipe', tags: ['recipe'], body_html: '<h2>Method</h2>' })()
    await settle()
    expect(qc.getQueryData(['item', 'n1'])).toBeUndefined()
  })

  it.each<[string, Partial<Item>]>([
    ['filled in', { title: 'New recipe', tags: ['recipe'], body_html: '<h2>Method</h2><p>Bake</p>' }],
    ['given a name', { title: 'Trifle', tags: ['recipe'], body_html: '<h2>Method</h2>' }],
    ['not from the template', { title: 'New recipe', body_html: '<h2>Method</h2>' }],
  ])('keeps a templated one that is %s', async (_, fields) => {
    open(fields)()
    await settle()
    expect(server.requests).toEqual([])
    expect(kept()).toBe(true)
  })

  it('keeps one when something written in it could not be saved', async () => {
    const leave = open()
    const save = qc.getMutationCache().build(qc, { mutationKey: ['save', 'n1'], mutationFn: () => Promise.reject(new Error('no')) })
    await save.execute(undefined).catch(() => {})
    leave()
    await settle()
    expect(kept()).toBe(true)
  })

  it('waits until every page showing it has gone', async () => {
    const main = open()
    const side = open()
    main()
    await settle()
    expect(kept()).toBe(true)
    side()
    await settle()
    expect(kept()).toBe(false)
  })

  it('leaves it alone when it is opened again straight away', async () => {
    open()()
    const leave = open()
    await settle()
    expect(kept()).toBe(true)
    leave()
    await settle()
  })

  it('keeps one whose text is still only on this device', async () => {
    const leave = open()
    keepDraft('n1', '<p>typed on the train</p>')
    leave()
    await settle()
    expect(kept()).toBe(true)
  })

  it('goes by the server when another device has written in it meanwhile', async () => {
    const leave = open()
    server.edit('n1', '<p>Call the vet</p>')
    leave()
    await settle()
    expect(server.requests).toEqual(['POST /api/items/n1/discard-if-empty'])
    expect(kept()).toBe(true)
    expect(qc.getQueryData(['item', 'n1'])).toBeDefined()
  })

  it('takes a deleted one out of the lists', async () => {
    qc.setQueryData(['items', 'all'], { items: [] })
    open()()
    await settle()
    expect(qc.getQueryData(['item', 'n1'])).toBeUndefined()
    expect(qc.getQueryState(['items', 'all'])!.isInvalidated).toBe(true)
  })

  it('waits for a save on its way, and looks at what it saved', async () => {
    const leave = open()
    const saving = later<void>()
    const save = qc.getMutationCache().build(qc, { mutationKey: ['save', 'n1'], mutationFn: () => saving.promise })
    void save.execute(undefined)
    leave()
    await settle(1000)
    expect(server.requests).toEqual([])
    qc.setQueryData<Item>(['item', 'n1'], (old) => ({ ...old!, body_html: '<p>Call the vet</p>' }))
    saving.resolve()
    await settle(1000)
    expect(kept()).toBe(true)
  })
})
