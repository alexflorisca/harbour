// @vitest-environment happy-dom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import type { Thread } from './api'
import { Places } from './Places'

afterEach(cleanup)

const promo = (id: string, more: Partial<Thread>) =>
  ({ id, box: 'promo', sender: 'Argyle Shoes', senders: ['Argyle Shoes'], subject: `Subject ${id}`, snippet: '', at: '2026-12-24T09:00:00Z', count: 1, ...more }) as Thread

it('lists promotions by what they offer, each opening its email', () => {
  const onOpen = vi.fn()
  const threads = [promo('a', { offer: '20% off all boots', ends: '2020-01-04' }), promo('b', { offer: null })]
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Places v={{ granted: true, can_act: true, refreshed_at: 'now', promo: threads }} onOpen={onOpen} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByRole('button', { name: /^Promotions 2/ }))
  screen.getByText('Ended 4 Jan')
  // The offer says more than the subject; one the AI hasn't read keeps its subject.
  expect(screen.queryByText('Subject a')).toBeNull()
  screen.getByText('Subject b')
  fireEvent.click(screen.getByText('20% off all boots'))
  expect(onOpen).toHaveBeenCalledWith('a')
})
