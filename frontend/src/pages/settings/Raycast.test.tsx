// @vitest-environment happy-dom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../../api'
import * as asking from '../../lib/ask'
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
  expect(await screen.findByText(/not used yet/)).toBeTruthy()
  expect(screen.queryByText('harbour_abc')).toBeNull()
})

test('a new key stays on show while an older one is removed', async () => {
  const key = (id: string, name: string) => ({ id, name, created_at: '2026-01-01T10:00:00+00:00', last_used: null })
  vi.spyOn(api, 'appKeys').mockResolvedValue([key('2', 'New'), key('1', 'Old')])
  vi.spyOn(api, 'makeAppKey').mockResolvedValue({ key: 'harbour_abc' })
  vi.spyOn(asking, 'ask').mockResolvedValue(true as never)
  const remove = vi.spyOn(api, 'removeAppKey').mockResolvedValue(undefined as never)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Raycast />
    </QueryClientProvider>,
  )
  fireEvent.click(await screen.findByText('Make a key'))
  await screen.findByText('harbour_abc')
  fireEvent.click(screen.getAllByText('Remove')[1])
  await vi.waitFor(() => expect(remove).toHaveBeenCalled())
  await new Promise((r) => setTimeout(r, 20))
  expect(screen.queryByText('harbour_abc')).toBeTruthy()
  fireEvent.click(screen.getAllByText('Remove')[0])
  await vi.waitFor(() => expect(screen.queryByText('harbour_abc')).toBeNull())
})
