// @vitest-environment happy-dom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { later, page, pass } from '@/testing/hooks'
import { line } from './addresses'
import { api, type Draft, type DraftContent, type DraftFile } from './api'
import { useDraft, type Writing } from './useDraft'

/** The drafts on the server, by id. */
let drafts: Map<string, DraftContent>

beforeEach(() => {
  vi.useFakeTimers()
  drafts = new Map()
  vi.spyOn(api, 'newDraft').mockImplementation(async (c) => {
    const id = `d${drafts.size + 1}`
    drafts.set(id, c)
    return { ...c, id } as Draft
  })
  vi.spyOn(api, 'saveDraft').mockImplementation(async (id, c) => {
    drafts.set(id, c)
    return { ...c, id } as Draft
  })
  vi.spyOn(api, 'discardDraft').mockImplementation(async (id) => void drafts.delete(id))
})
afterEach(async () => {
  cleanup()
  await pass() // closing saves what is left
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const EMPTY: Writing = { account: null, lines: { to: line(), cc: line(), bcc: line() }, subject: '', html: '', nudge: null }

function write(start = EMPTY, draft: Draft | null = null) {
  const { result, unmount } = renderHook(() => useDraft(start, draft), { wrapper: page().wrapper })
  return {
    draft: () => result.current,
    subject: (subject: string) => act(() => result.current.change((w) => ({ ...w, subject }))),
    close: unmount,
  }
}
const subjects = () => [...drafts.values()].map((d) => d.subject)

describe('writing an email', () => {
  it('makes one draft, once typing pauses, and keeps saving to it', async () => {
    const email = write()
    email.subject('Hel')
    await pass(500)
    email.subject('Hello')
    await pass(500)
    expect(drafts.size).toBe(0)
    await pass(500)
    email.subject('Hello Sam')
    await pass(1000)
    expect(subjects()).toEqual(['Hello Sam'])
    expect(email.draft().state).toBe('saved')
  })

  it('makes only one draft when the first save is slow', async () => {
    const answer = later<void>()
    const made = vi.mocked(api.newDraft).getMockImplementation()!
    vi.mocked(api.newDraft).mockImplementation(async (c) => (await answer.promise, made(c)))
    const email = write()
    email.subject('One')
    await pass(1000)
    email.subject('Two')
    await pass(1000)
    answer.resolve()
    await pass()
    expect(subjects()).toEqual(['Two'])
  })

  it('saves what was typed last when it is closed before the pause', async () => {
    const email = write()
    email.subject('Hello')
    email.close()
    await pass()
    expect(subjects()).toEqual(['Hello'])
  })

  it('saves what was typed last when the browser goes away', async () => {
    const email = write()
    email.subject('Hello')
    act(() => void window.dispatchEvent(new Event('pagehide')))
    await pass()
    expect(subjects()).toEqual(['Hello'])
  })

  it('makes no draft of an email that was only opened, and changes none', async () => {
    write().close()
    drafts.set('d1', { subject: 'Hello' } as DraftContent)
    write({ ...EMPTY, subject: 'Hello' }, { id: 'd1', files: [] } as unknown as Draft).close()
    await pass(5000)
    expect(api.newDraft).not.toHaveBeenCalled()
    expect(api.saveDraft).not.toHaveBeenCalled()
    expect(subjects()).toEqual(['Hello'])
  })

  it('keeps one that only has a file in it', async () => {
    const email = write()
    await act(() => email.draft().saved()) // attaching a file needs a draft to put it in
    act(() => email.draft().changeFiles(() => [{ id: 'f1' } as DraftFile]))
    expect(email.draft().isBlank()).toBe(false)
    email.close()
    await pass()
    expect(drafts.size).toBe(1)
  })

  it('leaves nothing behind when closed with nothing in it', async () => {
    const email = write()
    email.subject('Hello')
    await pass(1000)
    email.subject('')
    email.close()
    await pass()
    expect(drafts.size).toBe(0)
  })

  it('says a save failed, and sends the same text when tried again', async () => {
    vi.mocked(api.newDraft).mockRejectedValueOnce(new Error('offline'))
    const email = write()
    email.subject('Hello')
    await pass(1000)
    expect(email.draft().state).toBe('failed')
    await act(() => email.draft().retry())
    expect(email.draft().state).toBe('saved')
    expect(subjects()).toEqual(['Hello'])
  })
})

describe('sending it', () => {
  it('has everything typed on the server first, addresses still being typed included', async () => {
    const email = write()
    act(() => email.draft().change((w) => ({ ...w, subject: 'Hello', lines: { ...w.lines, to: line([]) } })))
    await pass(1000)
    act(() => email.draft().change((w) => ({ ...w, lines: { ...w.lines, to: { people: [], draft: 'sam@example.com' } } })))
    let id = ''
    await act(async () => void (id = await email.draft().saved()))
    expect(drafts.get(id)).toMatchObject({ subject: 'Hello', to: [{ address: 'sam@example.com' }] })
  })

  it('does not go ahead when the last words could not be saved', async () => {
    const email = write()
    email.subject('Hello')
    await pass(1000)
    vi.mocked(api.saveDraft).mockRejectedValueOnce(new Error('offline'))
    email.subject('Hello Sam')
    await act(() => expect(email.draft().saved()).rejects.toThrow('offline'))
  })

  it('never brings a sent email back as a draft', async () => {
    const email = write()
    email.subject('Hello')
    await pass(1000)
    drafts.clear() // sent
    email.subject('Hello again')
    act(() => email.draft().finish())
    email.close()
    await pass(5000)
    expect(drafts.size).toBe(0)
  })
})
