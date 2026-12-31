// @vitest-environment happy-dom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../../api'
import { Raycast } from './Raycast'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test('a key is made only when asked for, and shown once', async () => {
  vi.spyOn(api, 'appKeys').mockResolvedValue([{ id: '1', name: 'Raycast', created_at: '2026-01-01T10:00:00+00:00', last_used: null }])
  const make = vi.spyOn(api, 'makeAppKey').mockResolvedValue({ key: 'harbour_abc' })
  const page = () =>
    render(
      <QueryClientProvider client={new QueryClient()}>
        <Raycast />
      </QueryClientProvider>,
    )
  const { unmount } = page()
  fireEvent.click(await screen.findByText('Make a key'))
  expect(await screen.findByText('harbour_abc')).toBeTruthy()
  expect(make).toHaveBeenCalledTimes(1)
  unmount()
  page()
  expect(await screen.findByText('not used yet')).toBeTruthy()
  expect(screen.queryByText('harbour_abc')).toBeNull()
})
