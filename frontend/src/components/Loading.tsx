import type { ComponentProps } from 'react'
import { ApiError } from '../api/client'
import { useLostTouch } from '../lib/reach'
import { PlaceholderRows } from './Placeholder'

type Asked = {
  isLoading: boolean
  isPending: boolean
  isFetching: boolean
  isError: boolean
  data?: unknown
  error: Error | null
  fetchStatus: string
  refetch: () => unknown
}

/**
 * What a page shows until its data arrives: placeholder rows; with no connection and nothing kept on the device, when to
 * expect it; and if it couldn't be loaded, that it couldn't, so a failure never looks like an empty page.
 * `what` is what's missing, as in “your habits”.
 */
export default function Loading({ query, what, ...rows }: { query: Asked; what: string } & ComponentProps<typeof PlaceholderRows>) {
  const lostTouch = useLostTouch() !== 'ok'
  if (query.data !== undefined) return null
  const paused = query.isPending && query.fetchStatus === 'paused'
  if (paused && lostTouch)
    return <p className="py-10 text-center text-sm text-muted">This opens once you’re back online.</p>
  if (query.isFetching || paused) return <PlaceholderRows {...rows} />
  if (query.isError) return <CouldntLoad what={what} error={query.error} retry={() => void query.refetch()} />
  return null
}

/** Something that didn't load: what it was, why where the reason helps, and a way to try again. */
export function CouldntLoad({ what, error, retry }: { what: string; error?: Error | null; retry: () => void }) {
  // Only the server's own refusals explain anything: “Internal error” or “Failed to fetch” would just worry someone.
  const why = error instanceof ApiError && error.status < 500 ? error.message : null
  return (
    <div role="alert" className="flex animate-fade flex-col items-center px-4 py-10 text-center text-sm text-muted">
      <p className="text-balance">
        Couldn’t load {what}.{why && ` ${why}`}
      </p>
      <button type="button" onClick={retry} className="btn-soft mt-3">
        Try again
      </button>
    </div>
  )
}
