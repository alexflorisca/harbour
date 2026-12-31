/** Talking to the server: requests, and what goes wrong with them. */

import { noteReached } from '../lib/reach'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? ''

/** A failed response as an error with something a person can read: the server's own words when it sent some. */
export async function failure(res: Response): Promise<ApiError> {
  let message = res.status >= 500 ? 'Harbour ran into a problem. Try again in a moment.' : res.statusText || 'That didn’t work.'
  try {
    const detail = (await res.json()).detail
    // FastAPI sends validation failures as a list of problems, worded for developers.
    if (typeof detail === 'string') message = detail
    else if (Array.isArray(detail)) message = 'Part of that wasn’t in a form Harbour expects.'
  } catch {
    /* body was not JSON */
  }
  return new ApiError(res.status, message)
}

/** How long a request may go unanswered before checking that Harbour is there at all. A phone that has just lost its
 * connection can take minutes to say so. */
const QUIET_MS = 6_000
let checking = false

/** Whether an answer came from what stands in front of Harbour (Tailscale, a proxy) while Harbour itself is down or
 * restarting. Harbour's own errors are JSON. */
const nobodyHome = (res: Response) => [502, 503, 504].includes(res.status) && !res.headers.get('content-type')?.includes('application/json')

/** Asks the server for a sign of life, and notes whether there was one. */
export async function check(): Promise<void> {
  if (checking) return
  checking = true
  try {
    const res = await fetch(`${BASE}/api/health`, { cache: 'no-store', signal: AbortSignal.timeout(QUIET_MS) })
    noteReached(!nobodyHome(res))
  } catch {
    noteReached(false)
  } finally {
    checking = false
  }
}

/** fetch, with a dropped connection reported as an ApiError (status 0) rather than the browser's TypeError. */
export async function send(url: string, init: RequestInit): Promise<Response> {
  const quiet = setTimeout(() => void check(), QUIET_MS)
  try {
    const res = await fetch(url, init)
    if (nobodyHome(res)) throw new TypeError(`${res.status} from in front of Harbour`)
    noteReached(true)
    return res
  } catch (e) {
    if (e instanceof TypeError) {
      noteReached(false)
      throw new ApiError(0, 'Couldn’t reach Harbour. Check the connection.')
    }
    throw e
  } finally {
    clearTimeout(quiet)
  }
}

/** Whether a failed request may work if tried again: no answer, no answer in time, or a server error. */
export const passing = (e: unknown) => !(e instanceof ApiError) || e.status === 0 || e.status >= 500

let beforeReading: (() => Promise<void> | undefined) | undefined
/** Sets something for pages to wait on before they load, such as changes still being sent. */
export const waitBeforeReading = (wait: typeof beforeReading) => void (beforeReading = wait)

/** `timeout` (ms) gives up on a request a half-open connection would otherwise leave waiting for good. */
export async function request<T>(path: string, init: RequestInit = {}, timeout?: number): Promise<T> {
  if (!init.method) await beforeReading?.()
  return requestNow<T>(path, init, timeout)
}

/** A request that waits for nothing. */
export async function requestNow<T>(path: string, init: RequestInit = {}, timeout?: number): Promise<T> {
  const timer = timeout ? AbortSignal.timeout(timeout) : undefined
  const signal = timer && init.signal ? AbortSignal.any([init.signal, timer]) : (timer ?? init.signal)
  try {
    const res = await send(BASE + path, { credentials: 'include', ...init, signal })
    if (!res.ok) throw await failure(res)
    if (res.status === 204) return undefined as T
    return (await res.json()) as T
  } catch (e) {
    if (timer?.aborted && !init.signal?.aborted) throw new ApiError(0, 'Harbour took too long to answer.')
    throw e
  }
}

export const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
})

/** Lets a save finish after the tab closes. Browsers only allow this for small bodies. */
export const keptAlive = (init: RequestInit): RequestInit =>
  typeof init.body === 'string' && init.body.length < 20_000 ? { ...init, keepalive: true } : init

export function query(params: Record<string, unknown>): string {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') sp.set(k, String(v))
  }
  const s = sp.toString()
  return s ? `?${s}` : ''
}

/** A form to post, leaving out fields that are undefined. A list goes in as one field per entry. */
export function form(fields: Record<string, string | Blob | Blob[] | undefined>): RequestInit {
  const body = new FormData()
  for (const [name, value] of Object.entries(fields)) {
    if (value !== undefined) for (const v of Array.isArray(value) ? value : [value]) body.append(name, v)
  }
  return { method: 'POST', body }
}
