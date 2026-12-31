// @vitest-environment happy-dom
import { cleanup, renderHook } from '@testing-library/react'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Item } from '../../api'
import { getDraft, keepDraft } from '../../lib/drafts'
import { later, page, pass } from '../../testing/hooks'
import { FakeNotes } from '../../testing/notes'
import { useKnocking } from '../../lib/knocking'
import { startSending } from '../../offline/outbox'
import { newEditor, noteSynced, useSaving } from './useSaving'

// The app's own store on the device, which this browser lacks, and whether there is room left in it.
const device = vi.hoisted(() => new Map<string, unknown>())
let room = true
vi.mock('../../offline/store', () => ({
  savedFor: () => null,
  readAll: async () => structuredClone([...device.values()]),
  write: async (_: string, put: [string, unknown][], remove: string[] = []) => {
    if (put.length && !room) return false
    for (const [key, value] of put) device.set(key, structuredClone(value))
    for (const key of remove) device.delete(key)
    return true
  },
}))
/** Long enough for the app to notice the server is back, and send what waited. */
const AWHILE = 45_000

let server: FakeNotes
let app: ReturnType<typeof page>
let id: string
let count = 0

/** Starts the app, as main.tsx does, looking out for the server. */
async function start() {
  app = page()
  await startSending(app.qc, async () => {})
  renderHook(useKnocking, { wrapper: app.wrapper })
}

beforeEach(async () => {
  vi.useFakeTimers()
  localStorage.clear()
  device.clear()
  room = true
  server = new FakeNotes()
  vi.stubGlobal('fetch', server.fetch)
  for (const kind of ['error', 'warning', 'info'] as const) vi.spyOn(toast, kind).mockReturnValue('')
  // The saved versions of notes are kept for as long as the app is open, so each test has a note of its own.
  id = (++count).toString(16).padStart(32, '0')
  server.add(id, { title: 'Trip', body_html: '<p>one</p>' })
  await start()
})
afterEach(async () => {
  // What is still waiting would be sent in the next test.
  server.trouble = null
  await pass(AWHILE)
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** Goes back to a note opened earlier, which the app still has in memory. */
const renderSaving = ({ qc, wrapper }: ReturnType<typeof page>) =>
  renderHook(() => useSaving(id, !!qc.getQueryData(['item', id])), { wrapper })

/** Opens the note as the app does: the item loaded, and an editor that has taken its text. */
function open({ qc, wrapper } = app) {
  const item = { ...server.notes.get(id)! }
  qc.setQueryData(['item', id], item)
  if (!getDraft(id)) noteSynced(id, item.body_version)
  const editor = newEditor()
  const { result, unmount } = renderSaving({ qc, wrapper })
  return {
    qc,
    wrapper,
    close: unmount,
    type: (html: string) => result.current.saveBody(html, editor),
    save: (changes: Partial<Item>) => result.current.save(changes),
    shown: () => qc.getQueryData<Item>(['item', id])!,
  }
}

describe('typing in a note', () => {
  it('saves each pause on top of the last, and leaves nothing waiting on the device', async () => {
    const note = open()
    note.type('<p>one two</p>')
    await pass()
    note.type('<p>one two three</p>')
    await pass()
    expect(server.text(id)).toBe('<p>one two three</p>')
    expect(server.copies()).toEqual([])
    expect(getDraft(id)).toBeNull()
  })

  it('shows what was typed, not the answer to an earlier save, while more is on its way', async () => {
    const note = open()
    const answer = later<void>()
    server.hold = answer.promise
    note.type('<p>first</p>')
    await pass()
    note.type('<p>first second</p>')
    answer.resolve()
    server.hold = null
    const seen = new Set<string>()
    const stop = note.qc.getQueryCache().subscribe(() => seen.add(note.shown().body_html))
    await pass()
    stop()
    expect([...seen]).toEqual(['<p>first second</p>'])
    expect(server.text(id)).toBe('<p>first second</p>')
  })

  it('shows the new text in lists without fetching them all again', async () => {
    const note = open()
    const other = { id: 'other', preview: 'Milk' }
    note.qc.setQueryData(['items', 'all'], { items: [{ id, preview: 'one' }, other] })
    note.qc.setQueryData(['items', 'edited'], [other]) // Home keeps a bare list
    server.notes.get(id)!.preview = 'one two'
    note.type('<p>one two</p>')
    await pass()
    expect(note.qc.getQueryData(['items', 'all'])).toMatchObject({ items: [{ id, preview: 'one two' }, other] })
    expect(note.qc.getQueryData(['items', 'edited'])).toEqual([other])
    expect(server.requests).toEqual([`PATCH /api/items/${id}`])
  })

  it('keeps text typed during a save on the device when only that save lands', async () => {
    const note = open()
    const answer = later<void>()
    server.hold = answer.promise
    note.type('<p>a</p>')
    await pass()
    server.trouble = 500
    note.type('<p>a b</p>')
    answer.resolve()
    await pass()
    expect(server.text(id)).toBe('<p>a</p>')
    expect(getDraft(id)?.html).toBe('<p>a b</p>')
  })
})

describe('a note changed on another device', () => {
  it('keeps both: the other device’s text in the note, and what was typed in a copy', async () => {
    const note = open()
    server.edit(id, '<p>from the phone</p>')
    note.type('<p>from the laptop</p>')
    await pass()
    expect(server.text(id)).toBe('<p>from the phone</p>')
    expect(server.copies().map((n) => [n.title, n.body_html])).toEqual([['Trip (conflict copy)', '<p>from the laptop</p>']])
    expect(note.shown().body_html).toBe('<p>from the phone</p>')
    expect(toast.warning).toHaveBeenCalledOnce()
  })

  it('sends the rest of what that editor types to the same copy', async () => {
    const note = open()
    server.edit(id, '<p>from the phone</p>')
    note.type('<p>laptop</p>')
    await pass()
    note.type('<p>laptop, and more</p>')
    await pass()
    expect(server.text(id)).toBe('<p>from the phone</p>')
    expect(server.copies().map((n) => n.body_html)).toEqual(['<p>laptop, and more</p>'])
    expect(toast.error).not.toHaveBeenCalled()
  })
})

describe('when the server can’t be reached', () => {
  it('keeps what is typed on the device, and sends it once when the server is back', async () => {
    const note = open()
    server.trouble = 'offline'
    note.type('<p>on the</p>')
    await pass()
    note.type('<p>on the train</p>')
    await pass(60_000)
    expect(note.shown().body_html).toBe('<p>on the train</p>')
    expect(toast.error).not.toHaveBeenCalled()
    server.trouble = null
    await pass(AWHILE)
    expect(server.text(id)).toBe('<p>on the train</p>')
    expect(server.copies()).toEqual([])
    expect(device.size).toBe(0)
  })

  it('sends it even when the app was closed in between', async () => {
    const note = open()
    server.trouble = 'offline'
    note.type('<p>on the train</p>')
    await pass()
    note.close()
    server.trouble = null
    await start()
    await pass(AWHILE)
    expect(server.text(id)).toBe('<p>on the train</p>')
  })

  it('carries on from there: what is typed next isn’t taken for another device’s', async () => {
    const note = open()
    server.trouble = 'offline'
    note.type('<p>on the train</p>')
    await pass()
    server.trouble = null
    await pass(AWHILE)
    note.type('<p>off the train</p>')
    await pass()
    expect(server.text(id)).toBe('<p>off the train</p>')
    expect(server.copies()).toEqual([])
  })

  it('puts it in a copy if the note was changed elsewhere in the meantime, and what is typed next too', async () => {
    const note = open()
    server.trouble = 'offline'
    note.type('<p>on the train</p>')
    await pass()
    server.trouble = null
    server.edit(id, '<p>from the phone</p>')
    await pass(AWHILE)
    expect(server.text(id)).toBe('<p>from the phone</p>')
    expect(note.shown().body_html).toBe('<p>from the phone</p>')
    note.type('<p>on the train, and off it</p>')
    await pass()
    expect(server.text(id)).toBe('<p>from the phone</p>')
    expect(server.copies().map((n) => n.body_html)).toEqual(['<p>on the train, and off it</p>'])
  })
})

describe('when the server is there but can’t save', () => {
  it('tries again by itself', async () => {
    const note = open()
    server.trouble = 500
    note.type('<p>on the train</p>')
    await pass(2000)
    server.trouble = null
    await pass(AWHILE)
    expect(server.text(id)).toBe('<p>on the train</p>')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('says so after giving up, and keeps the text on the page and the device', async () => {
    const note = open()
    server.trouble = 500
    note.type('<p>on the train</p>')
    await pass(60_000)
    expect(toast.error).toHaveBeenCalledWith('Not saved', expect.anything())
    expect(note.shown().body_html).toBe('<p>on the train</p>')
    expect(getDraft(id)?.html).toBe('<p>on the train</p>')
  })

  it('does not repeat a save the server refuses', async () => {
    const note = open()
    server.trouble = 422
    note.type('<p>no</p>')
    await pass(60_000)
    expect(server.requests).toHaveLength(1)
    expect(getDraft(id)?.html).toBe('<p>no</p>')
  })
})

describe('text whose save was given up on', () => {
  const reopen = (note: ReturnType<typeof open>) => (note.close(), void renderSaving(note))

  it.each<[string, () => void]>([
    ['the server failing', () => (server.trouble = 500)],
    ['no connection, and no room on the device to queue it', () => ((server.trouble = 'offline'), (room = false))],
  ])('is sent when the note is opened again, after %s', async (_, trouble) => {
    const note = open()
    trouble()
    note.type('<p>on the train</p>')
    await pass(60_000)
    expect(server.text(id)).toBe('<p>one</p>')
    server.trouble = null
    await pass(AWHILE)
    reopen(note)
    await pass()
    expect(server.text(id)).toBe('<p>on the train</p>')
    expect(server.copies()).toEqual([])
    expect(getDraft(id)).toBeNull()
  })

  it('is sent when the connection returns, without interrupting someone still in the note', async () => {
    const note = open()
    server.trouble = 500
    note.type('<p>on the train</p>')
    await pass(60_000)
    server.trouble = null
    window.dispatchEvent(new Event('online'))
    await pass()
    expect(server.text(id)).toBe('<p>on the train</p>')
    expect(toast.info).not.toHaveBeenCalled()
  })
})

describe('text left on this device when the app was closed', () => {
  // Starting the app forgets which version each note was at, so all it has to go on is what the draft says.
  it('never overwrites what another device has written since', async () => {
    keepDraft(id, '<p>on the train</p>', server.notes.get(id)!.body_version)
    server.edit(id, '<p>from the phone</p>')
    const note = open()
    await pass()
    expect(server.text(id)).toBe('<p>from the phone</p>')
    expect(server.copies().map((n) => n.body_html)).toEqual(['<p>on the train</p>'])
    expect(note.shown().body_html).toBe('<p>from the phone</p>')
  })

  it('is put back on the page, saying so', async () => {
    keepDraft(id, '<p>on the train</p>', server.notes.get(id)!.body_version)
    server.trouble = 'offline'
    const note = open()
    await pass()
    expect(note.shown().body_html).toBe('<p>on the train</p>')
    expect(toast.info).toHaveBeenCalledOnce()
  })

  it('is let go if it had reached the server after all', async () => {
    keepDraft(id, '<p>on the train</p>', server.notes.get(id)!.body_version)
    server.edit(id, '<p>on the train</p>')
    open()
    await pass()
    expect(getDraft(id)).toBeNull()
    expect(server.requests).toEqual([])
  })
})

describe('changing a note’s title, tags and the rest', () => {
  it('says so when a change is refused, and shows what the server has', async () => {
    const note = open()
    server.trouble = 422
    note.save({ title: 'Trip to Rome' })
    await pass()
    expect(toast.error).toHaveBeenCalledWith('Not saved', expect.anything())
    expect(note.qc.getQueryState(['item', id])!.isInvalidated).toBe(true)
  })

  it('shows each change at once and sends them in order, one at a time', async () => {
    const note = open()
    const answer = later<void>()
    server.hold = answer.promise
    note.save({ tags: ['home'] })
    note.save({ tags: ['home', 'urgent'] })
    await pass()
    expect(note.shown().tags).toEqual(['home', 'urgent'])
    expect(server.requests).toHaveLength(1)
    answer.resolve()
    server.hold = null
    await pass()
    expect(server.notes.get(id)!.tags).toEqual(['home', 'urgent'])
    expect(note.shown().tags).toEqual(['home', 'urgent'])
  })
})
