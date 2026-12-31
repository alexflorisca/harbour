// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api, type GmailPush } from '../../../api'
import { page } from '../../../testing/hooks'
import { InstantEmail } from './InstantEmail'

const status = (now: Partial<GmailPush> = {}): GmailPush => ({ on: false, working: false, error: '', project: '12345', can_set_up: true, ...now })

const open = (now: GmailPush) => {
  vi.spyOn(api, 'gmailPush').mockResolvedValue(now)
  return render(<InstantEmail />, page())
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test('the command is for this Harbour’s own project, and the key pasted turns it on', async () => {
  const save = vi.spyOn(api, 'gmailPushSetUp').mockResolvedValue(status({ on: true, working: true }))
  open(status())
  fireEvent.click(await screen.findByRole('button', { name: 'Set up' }))
  expect(screen.getByText(/instant-email\.sh \| bash -s 12345$/)).toBeTruthy()
  fireEvent.change(screen.getByRole('textbox', { name: 'Key' }), { target: { value: 'the-key' } })
  fireEvent.click(screen.getByRole('button', { name: 'Turn on' }))
  expect(await screen.findByText(/^On\. Gmail tells/)).toBeTruthy()
  expect(save).toHaveBeenCalledWith('the-key')
})

test('what Google says is shown when it isn’t working', async () => {
  open(status({ on: true, error: 'No such subscription' }))
  expect(await screen.findByText(/No such subscription/)).toBeTruthy()
  expect(screen.getByText(/asks every few seconds meanwhile/)).toBeTruthy()
})

test('only whoever runs this Harbour is offered it', async () => {
  const { container } = open(status({ can_set_up: false }))
  await vi.waitFor(() => expect(api.gmailPush).toHaveBeenCalled())
  expect(container.textContent).toBe('')
})
