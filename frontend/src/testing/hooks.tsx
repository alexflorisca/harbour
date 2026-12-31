/** For tests of hooks and whole flows: a page to run them in, and a clock that only moves when told to. */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

export function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { networkMode: 'always' } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>
      <MemoryRouter>{children}</MemoryRouter>
    </QueryClientProvider>
  )
  return { qc, wrapper }
}

/** Lets `ms` pass, with every timer, request and render due in it. Needs `vi.useFakeTimers()`. */
export const pass = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms))

/** A promise settled from outside, for an answer that arrives when the test says so. */
export function later<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((yes, no) => ((resolve = yes), (reject = no)))
  return { promise, resolve, reject }
}
