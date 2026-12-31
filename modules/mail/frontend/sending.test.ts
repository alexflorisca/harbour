// @vitest-environment happy-dom
import { QueryClient } from '@tanstack/react-query'
import { toast, type ExternalToast } from 'sonner'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '@/api'
import { api, type Draft } from './api'
import { followSending } from './sending'

vi.mock('sonner', () => ({ toast: Object.assign(vi.fn(), { error: vi.fn(), dismiss: vi.fn() }) }))

/** The notification as it stands. */
let note: { text: string; action?: { label: string; onClick: () => void }; description?: unknown } | null
let status: Draft['status'] | 'sent'
const reopen = vi.fn()

beforeEach(() => {
  vi.useFakeTimers()
  status = 'waiting'
  const show = (text: unknown, opts: ExternalToast = {}) => {
    note = { text: String(text), action: opts.action as never, description: opts.description }
    return ''
  }
  vi.mocked(toast).mockImplementation(show as never)
  vi.mocked(toast.error).mockImplementation(show as never)
  vi.mocked(toast.dismiss).mockImplementation(() => ((note = null), ''))
  vi.spyOn(api, 'draft').mockImplementation(async () => {
    if (status === 'sent') throw new ApiError(404, 'gone')
    return { status, error: 'Reconnect Google to let Harbour send email.' } as Draft
  })
  vi.spyOn(api, 'restoreDraft').mockImplementation(async () => {
    if (status !== 'waiting') throw new ApiError(status === 'sent' ? 404 : 409, 'gone')
    status = 'draft'
    return {} as Draft
  })
  reopen.mockReset()
  void followSending(new QueryClient(), 'd1', 'Sam', reopen)
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms)
const press = async (label: string) => {
  expect(note?.action?.label).toBe(label)
  note!.action!.onClick()
  await pass(0)
}

it('offers Undo while the server holds the email, then says it went', async () => {
  await pass(7000)
  expect(note).toMatchObject({ text: 'Sending to Sam', action: { label: 'Undo' } })
  await pass(2000)
  expect(note!.action).toBeUndefined()
  status = 'sent'
  await pass(5000)
  expect(note).toMatchObject({ text: 'Sent to Sam' })
})

it('opens the draft again when undone, and says nothing more', async () => {
  await press('Undo')
  expect(note!.text).toBe('Not sent')
  expect(reopen).toHaveBeenCalledWith('d1')
  await pass(60_000)
  expect(note!.text).toBe('Not sent')
  expect(api.draft).not.toHaveBeenCalled()
})

it('says when it was too late to undo, and doesn’t open a draft that has gone', async () => {
  status = 'sent'
  await press('Undo')
  expect(note!.text).toBe('Too late to undo, it has been sent')
  expect(reopen).not.toHaveBeenCalled()
})

it('doesn’t say an email went when it was only the undo that failed', async () => {
  vi.mocked(api.restoreDraft).mockRejectedValueOnce(new ApiError(503, 'Harbour isn’t answering.'))
  await press('Undo')
  expect(note!.text).toBe('Couldn’t undo. Harbour isn’t answering.')
})

it('says why an email wasn’t sent, for as long as it takes to be seen, and opens it', async () => {
  await pass(8000)
  status = 'failed'
  await pass(3000)
  expect(note).toMatchObject({ text: 'Not sent to Sam', description: 'Reconnect Google to let Harbour send email.' })
  await press('Open')
  expect(reopen).toHaveBeenCalledWith('d1')
})

it('doesn’t claim to know when an email takes minutes to go', async () => {
  await pass(8000)
  status = 'sending'
  await pass(60_000)
  expect(note!.text).toBe('Sending to Sam')
  await pass(120_000)
  expect(note).toMatchObject({ text: 'Still sending to Sam', description: expect.stringContaining('Drafts') })
})

it('keeps looking through a dropped connection rather than claiming it was sent', async () => {
  vi.mocked(api.draft).mockRejectedValueOnce(new ApiError(0, 'offline')).mockRejectedValueOnce(new ApiError(500, 'oops'))
  await pass(8000 + 6000)
  expect(note!.text).toBe('Sending to Sam')
  status = 'sent'
  await pass(3000)
  expect(note!.text).toBe('Sent to Sam')
})
