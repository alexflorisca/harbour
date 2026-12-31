import { useMemo, type ComponentType } from 'react'
import { useLocation, type NavigateFunction } from 'react-router-dom'
import { openedOver } from './searchReturn'

/**
 * What is open over the page: a note, a task, an event, a person, an email. Each opens on top of the last, whatever
 * page is beneath, and closing one leaves the one it was opened from, just as it was. They are in the page's address in
 * the order they were opened (`?event=…&contact=…`), so Back closes the top one and a reload brings them all back.
 */
export interface Over {
  kind: string
  id: string
  /** The Google account an event is in, when it isn't the main one. */
  account?: string
}

/** What draws one kind of thing over the page. */
export interface OverKind {
  View: ComponentType<{ id: string; account?: string; onClose: () => void }>
  /** The page of its own that it has, for things such as notes. From a list it opens there; from anything else that is
   * being looked at, it opens over that, with a button that leads here. */
  page?: (id: string) => string
}

const kinds = new Set(['note', 'task', 'contact', 'file', 'about'])

/** Called with what the modules show over a page, so their part of an address is known. */
export const addOverKinds = (names: string[]) => names.forEach((n) => kinds.add(n))

/** Splits a page's query into the page's own and what is open over it, the last on top. */
export function readOver(search: string | URLSearchParams): { own: URLSearchParams; stack: Over[] } {
  const own = new URLSearchParams()
  const stack: Over[] = []
  for (const [key, value] of new URLSearchParams(search)) {
    const last = stack.at(-1)
    if (kinds.has(key)) stack.push({ kind: key, id: value })
    else if (key === 'account' && last?.kind === 'event') last.account = value
    else own.append(key, value)
  }
  return { own, stack }
}

export function writeOver(own: URLSearchParams, stack: Over[]): string {
  const all = new URLSearchParams(own)
  for (const o of stack) {
    all.append(o.kind, o.id)
    if (o.account) all.append('account', o.account)
  }
  const search = all.toString()
  return search ? `?${search}` : ''
}

export const keyOf = (o: Over) => `${o.kind}:${o.id}`

/** What is on top of everything open over the page. */
export const topOver = () => readOver(window.location.search).stack.at(-1)

const same = (a: Over, b: Over) => a.kind === b.kind && a.id === b.id

interface Entry {
  idx?: number
  usr?: { over?: number } | null
}
const entry = () => (window.history.state ?? {}) as Entry
/** How many of what is open were opened one after another here, so that many steps back close them. */
const opened = () => entry().usr?.over ?? 0

// A step back takes a moment, and until then the address is the old one: asked twice, it must still be one step.
let leaving: number | undefined

function closeTop(navigate: NavigateFunction, count: number) {
  if (count < 1 || (leaving !== undefined && leaving === entry().idx)) return
  if (opened() >= count) {
    leaving = entry().idx
    window.addEventListener('popstate', () => (leaving = undefined), { once: true })
    navigate(-count)
    return
  }
  const { own, stack } = readOver(window.location.search)
  navigate({ pathname: window.location.pathname, search: writeOver(own, stack.slice(0, -count)) }, { replace: true })
}

/** Closes one thing, and whatever was opened from it. */
export function closeOver(navigate: NavigateFunction, what: Over) {
  const { stack } = readOver(window.location.search)
  const at = stack.findLastIndex((o) => same(o, what))
  if (at >= 0) closeTop(navigate, stack.length - at)
}

/** Opens something on top. What is open already is gone back to instead, so nothing is ever open twice. */
export function openOver(navigate: NavigateFunction, what: Over) {
  const { own, stack } = readOver(window.location.search)
  const at = stack.findIndex((o) => same(o, what))
  if (at >= 0) return closeTop(navigate, stack.length - 1 - at)
  if (what.kind === 'note' && window.location.pathname === '/' && own.get('item') === what.id) return closeTop(navigate, stack.length)
  openedOver(keyOf(what))
  navigate({ pathname: window.location.pathname, search: writeOver(own, [...stack, what]) }, { state: { over: opened() + 1 } })
}

/** What is open over the page, the last on top. */
export function useOver(): Over[] {
  const { search } = useLocation()
  return useMemo(() => readOver(search).stack, [search])
}

/** What a link inside Harbour leads to, of the things every Harbour has. Modules say the same for theirs (`opens`). */
export function overAt(href: string): Over | null {
  const u = new URL(href, window.location.origin)
  if (u.origin !== window.location.origin) return null
  const p = u.searchParams
  const at = (kind: string, id: string | null | undefined) => (id ? { kind, id } : null)
  if (u.pathname === '/') return at('note', p.get('item'))
  if (u.pathname === '/tasks') return at('task', p.get('task'))
  if (u.pathname === '/contacts') return at('contact', p.get('contact'))
  return at('about', u.pathname.match(/^\/about\/([^/]+)$/)?.[1])
}

/** Whether one thing is being looked at, rather than a list or a place: it stays, and what it leads to opens over it. */
export function lookingAtOne(): boolean {
  const { pathname, search } = window.location
  const p = new URLSearchParams(search)
  return (
    (pathname === '/' && p.has('item')) ||
    pathname === '/ask' ||
    pathname.startsWith('/about/') ||
    (pathname === '/trips' && p.has('trip')) ||
    !!document.querySelector('[role="dialog"][aria-modal="true"]')
  )
}
