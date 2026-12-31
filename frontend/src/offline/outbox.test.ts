// @vitest-environment happy-dom
import { QueryClient } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import type { Item } from '../api/types'

// The device's store and the server, each a few lines.
const stored = vi.hoisted(() => new Map<string, unknown>())
const server = vi.hoisted(() => ({ up: false, answer: (_path: string, _init: RequestInit): unknown => ({}) }))
const sent = vi.hoisted(() => [] as { path: string; method: string; body: Record<string, unknown>; key: string }[])
vi.mock('./store', () => ({
  savedFor: () => null,
  readAll: async () => structuredClone([...stored.values()]),
  write: async (_: string, put: [string, unknown][], remove: string[] = []) => {
    for (const [k, v] of put) stored.set(k, structuredClone(v))
    for (const k of remove) stored.delete(k)
    return true
  },
}))
vi.mock('../lib/reach', () => ({ reach: () => (server.up ? 'ok' : 'offline'), onReachChange: () => {} }))
vi.mock('../api/client', async (original) => ({
  ...(await original<object>()),
  requestNow: async (path: string, init: RequestInit = {}) => {
    const body = JSON.parse((init.body as string) ?? '{}')
    sent.push({ path, method: init.method ?? 'GET', body, key: (init.headers as Record<string, string>)?.['Idempotency-Key'] })
    return server.answer(path, init)
  },
}))

const id = 'a'.repeat(32)
const path = `/api/items/${id}`
const edit = (body: Record<string, unknown>) => ({ method: 'PATCH' as const, path, body, what: 'Edit' })

let outbox: typeof import('./outbox')
beforeEach(async () => {
  vi.resetModules()
  stored.clear()
  sent.length = 0
  server.up = false
  server.answer = () => ({})
  outbox = await import('./outbox')
  await outbox.startSending(new QueryClient(), async () => {})
})
const keep = (c: Parameters<typeof outbox.sendOrKeep>[0]) => outbox.sendOrKeep(c, () => 'shown')
const reconnect = () => {
  server.up = true
  return outbox.sendWaiting()
}

describe('outbox', () => {
  it('sends straight away while the server answers', async () => {
    server.up = true
    server.answer = () => 'saved'
    expect(await keep(edit({ title: 'A' }))).toBe('saved')
    expect(stored.size).toBe(0)
  })

  it('holds the latest of a note typed in, on the version it was typed on', async () => {
    expect(await keep(edit({ body_html: 'a', base_version: 'v1' }))).toBe('shown')
    await keep(edit({ body_html: 'ab', base_version: 'later' }))
    await keep(edit({ title: 'T' }))
    await reconnect()
    expect(sent.map((s) => s.body)).toEqual([{ body_html: 'ab', base_version: 'v1', title: 'T' }])
    expect(stored.size).toBe(0)
  })

  it('creates a note whole, with what was typed since', async () => {
    await keep({ method: 'POST', path: '/api/items', body: { id }, what: 'New note' })
    await keep(edit({ title: 'T' }))
    await keep(edit({ body_html: 'x' }))
    await keep(edit({ pinned: true }))
    await reconnect()
    expect(sent.map((s) => [s.method, s.body])).toEqual([
      ['POST', { id, title: 'T', body_html: 'x' }],
      ['PATCH', { pinned: true }],
    ])
  })

  it('sends one again with the same key when its answer was lost, before any made since', async () => {
    server.up = true
    server.answer = () => {
      server.up = false
      throw new ApiError(0, 'gone')
    }
    await keep({ method: 'POST', path: '/api/tasks', body: { text: 'one' }, what: 'Add' })
    await keep({ method: 'POST', path: '/api/tasks', body: { text: 'two' }, what: 'Add' })
    server.answer = () => ({})
    await reconnect()
    expect(sent.map((s) => s.body.text)).toEqual(['one', 'one', 'two'])
    expect(sent[0].key).toBe(sent[1].key)
    expect(sent[2].key).not.toBe(sent[1].key)
  })

  it('puts text that conflicts in a copy, and later edits after it', async () => {
    const replaced: string[] = []
    outbox.onNoteReplaced((item, copy) => replaced.push(item.body_html, copy))
    server.up = true
    server.answer = () => {
      server.up = false
      throw new ApiError(0, 'gone')
    }
    await keep(edit({ body_html: 'mine', base_version: 'v1' }))
    await keep(edit({ body_html: 'mine too', base_version: 'v1' }))
    const theirs = { id, title: 'Shed', body_html: 'theirs', body_version: 'v2', notebook_id: null } as Item
    const copy = 'c'.repeat(32)
    server.answer = (p, init) => {
      if (p === path && init.method === 'PATCH') throw new ApiError(409, 'changed')
      if (p === '/api/items') return { ...theirs, id: copy, body_version: 'c1' }
      return p === path ? theirs : { ...theirs, id: copy, body_version: 'c2' }
    }
    await reconnect()
    const [, , , made, after] = sent
    expect(made.body).toMatchObject({ title: 'Shed (conflict copy)', body_html: 'mine' })
    expect(after).toMatchObject({ path: `/api/items/${copy}`, body: { body_html: 'mine too', base_version: 'c1' } })
    expect(replaced).toEqual(['theirs', copy])
    expect(stored.size).toBe(0)
  })

  it('drops one the server refuses, and goes on', async () => {
    await keep({ method: 'POST', path: '/api/tasks', body: { text: '' }, what: 'Add' })
    await keep({ method: 'POST', path: '/api/tasks', body: { text: 'fine' }, what: 'Add' })
    server.answer = (_, init) => {
      if (!JSON.parse(init.body as string).text) throw new ApiError(400, 'empty')
      return {}
    }
    await reconnect()
    expect(sent).toHaveLength(2)
    expect(stored.size).toBe(0)
  })

  it('keeps one the server fails on for as long as it takes, and lets the others through', async () => {
    vi.useFakeTimers()
    await keep(edit({ body_html: 'typed', base_version: 'v1' }))
    await keep(edit({ pinned: true }))
    await keep({ method: 'POST', path: '/api/tasks', body: { text: 'Other' }, what: 'Add' })
    let full = true
    server.answer = (p) => {
      if (full && p === path) throw new ApiError(500, 'disk full')
      return {}
    }
    for (let i = 0; i < 8; i++) {
      await reconnect()
      vi.setSystemTime(Date.now() + 60_000)
    }
    // What builds on it waits with it.
    expect([...stored.values()].map((c) => (c as { body: unknown }).body)).toEqual([
      { body_html: 'typed', base_version: 'v1', pinned: true },
    ])
    expect(sent.filter((s) => s.path === '/api/tasks')).toHaveLength(1)
    // New changes to other things aren't held up either.
    expect(await outbox.sendOrKeep({ method: 'POST', path: '/api/tasks', body: { text: 'B' }, what: 'Add' }, () => 'kept')).toEqual({})
    full = false
    await reconnect()
    expect(stored.size).toBe(0)
    vi.useRealTimers()
  })

  it('offers the words of a change the server refuses', async () => {
    const { toast } = await import('sonner')
    const error = vi.spyOn(toast, 'error').mockReturnValue(1)
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue()
    await keep(edit({ body_html: '<p>One</p><p>two &amp; three</p>' }))
    server.answer = () => {
      throw new ApiError(413, 'too long')
    }
    await reconnect()
    const shown = error.mock.calls[0][1]!
    expect(shown.duration).toBe(Infinity)
    const dismiss = vi.spyOn(toast, 'dismiss').mockReturnValue(1)
    const press = () => {
      const e = { preventDefault: vi.fn() }
      ;(shown.action as unknown as { onClick: (e: unknown) => void }).onClick(e)
      return e
    }
    // Refused the clipboard, the message is still there to try again from.
    writeText.mockRejectedValueOnce(new DOMException('no', 'NotAllowedError'))
    expect(press().preventDefault).toHaveBeenCalled()
    await vi.waitFor(() => expect(error).toHaveBeenCalledWith('Couldn’t copy'))
    expect(dismiss).not.toHaveBeenCalled()
    press()
    expect(writeText).toHaveBeenLastCalledWith('One\ntwo & three')
    await vi.waitFor(() => expect(dismiss).toHaveBeenCalledWith(1))
  })
})
