// @vitest-environment happy-dom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api'
import ConnectClaude from './ConnectClaude'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const open = (leave: (to: string) => void) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/connect-claude?response_type=code&client_id=c&state=a%26b&code_challenge=x']}>
        <ConnectClaude leave={leave} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

test.each([
  ['Allow', true],
  ['No', false],
])('%s passes on what Claude asked, and goes where Harbour says', async (button, allow) => {
  const answered = vi.spyOn(api, 'answerClaude').mockResolvedValue({ go: 'https://claude.ai/back' })
  const leave = vi.fn()
  open(leave)
  expect(answered).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText(button))
  await waitFor(() => expect(leave).toHaveBeenCalledWith('https://claude.ai/back'))
  expect(answered.mock.calls[0][0]).toMatchObject({ allow, state: 'a&b', client_id: 'c', redirect_uri: '' })
})

test('a refusal is said on the page, and goes nowhere', async () => {
  vi.spyOn(api, 'answerClaude').mockRejectedValue(new Error('This didn’t come from Claude'))
  const leave = vi.fn()
  open(leave)
  fireEvent.click(screen.getByText('Allow'))
  expect((await screen.findByRole('alert')).textContent).toContain('didn’t come from Claude')
  expect(leave).not.toHaveBeenCalled()
})
