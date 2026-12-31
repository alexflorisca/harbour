// @vitest-environment happy-dom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../../../api'
import { page } from '../../../testing/hooks'
import { InstantEmailProblem } from './InstantEmail'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test('Settings says why Gmail stopped telling Harbour, and nothing otherwise', async () => {
  const push = vi.spyOn(api, 'gmailPush').mockResolvedValue({ error: '' })
  const { container } = render(<InstantEmailProblem />, page())
  await vi.waitFor(() => expect(push).toHaveBeenCalled())
  expect(container.textContent).toBe('')
  cleanup()
  push.mockResolvedValue({ error: 'No such subscription' })
  render(<InstantEmailProblem />, page())
  expect(await screen.findByText(/No such subscription/)).toBeTruthy()
})
