import { useQuery } from '@tanstack/react-query'
import { Book, HardDrive, Hash, ListChecks, NotebookPen, Pin, Trash2, Users, type LucideIcon } from 'lucide-react'
import { createElement, useMemo } from 'react'
import { api, type Contact, type ListParams, type Notebook, type Task } from '../api'
import Avatar from '../components/Avatar'
import type { SearchHit, SearchPlace } from '../module'
import { useModules } from '../modules'
import { lately } from '../pages/contacts/near'
import { driveName, driveParts } from './driveLinks'
import { plural } from './format'
import { contactPage, findPeople, nameOf, roleOf } from './people'
import { loaded, says } from './search'
import { matchTasks, whenLabel } from './tasks'

/** A list of notes at an address of its own: a notebook, a tag, or one of the library's views. */
function listPlace(id: string, label: string, icon: LucideIcon, params: ListParams, address: Record<string, string>): SearchPlace {
  return {
    id,
    label,
    icon,
    notes: true,
    on: (page) => page.pathname === '/' && Object.entries(address).every(([k, v]) => page.searchParams.get(k) === v),
    find: async (q, { limit, signal }) => {
      const { items } = await api.list({ ...params, q: q || undefined, limit }, signal)
      return items.map((item) => ({
        id: `item:${item.id}`,
        title: item.title,
        item,
        // Opened in its list, narrowed to the search, so the others found are a step away.
        to: `/?${new URLSearchParams({ ...address, ...(q ? { q } : {}), item: item.id })}`,
      }))
    },
    more: (q) => (q ? { label: 'See all', to: `/?${new URLSearchParams({ ...address, q })}` } : null),
  }
}

const NOTES = listPlace('notes', 'Notes', NotebookPen, { kind: 'note,document,audio', source: 'local' }, { view: 'notes' })
const DRIVE = listPlace('drive', 'Drive', HardDrive, { source: 'drive' }, { view: 'drive' })

const TASKS: SearchPlace = {
  id: 'tasks',
  label: 'Tasks',
  icon: ListChecks,
  on: (page) => page.pathname === '/tasks' || page.pathname === '/shopping',
  find: async (q, { qc, here, limit }) => {
    const get = (done: boolean) => loaded(qc, ['tasks', done ? 'done' : 'open', null], () => api.tasks(done))
    const [open, done] = await Promise.all([get(false), q ? get(true) : []])
    // The list being looked at comes first.
    const list = here?.searchParams.get('list')?.toLowerCase()
    const inList = (t: Task) => !!list && t.list?.toLowerCase() === list
    const listFirst = (ts: Task[]) => [...ts.filter(inList), ...ts.filter((t) => !inList(t))]
    if (!q) return listFirst(open).slice(0, limit).map(taskHit)
    // Searched as shown: by the name of a linked Drive file, not its address.
    const named = async (ts: Task[]) =>
      Promise.all(
        ts.map(async (t) => {
          const parts = await Promise.all(driveParts(t.text).map((p) => (typeof p === 'string' ? p : driveName(qc, p))))
          return { ...t, text: parts.join('') }
        }),
      )
    const found = async (ts: Task[]) => {
      const all = await named(ts)
      const best = matchTasks(all, q, all.length)
      return [...best, ...all.filter((t) => !best.includes(t) && says(q, t.text, t.list))]
    }
    return [...listFirst(await found(open)), ...(await found(done))].slice(0, limit).map(taskHit)
  },
  // A search that finds nothing is often the task itself.
  missing: (q) => ({ label: `Add “${q}” as a task`, to: '/tasks', state: { add: q } }),
}

const taskHit = (t: Task): SearchHit => ({
  id: `task:${t.id}`,
  title: t.text,
  note: [t.list && `#${t.list}`, t.done ? 'Done' : whenLabel(t)].filter(Boolean).join(' · '),
  to: `/tasks?task=${t.id}`,
})

const CONTACTS: SearchPlace = {
  id: 'contacts',
  label: 'Contacts',
  icon: Users,
  on: (page) => page.pathname === '/contacts',
  find: async (q, { qc, limit }) => {
    const people = await findPeople(qc, q)
    return (q ? people : lately(people)).slice(0, limit).map(contactHit)
  },
}

function contactHit(c: Contact): SearchHit {
  const name = nameOf(c)
  return {
    id: `contact:${c.id}`,
    title: name,
    detail: roleOf(c) || [...c.emails.filter((e) => e !== name), c.phones].filter(Boolean)[0] || undefined,
    picture: createElement(Avatar, { photo: c.photo, className: 'size-9' }),
    // Over the page the search was opened from.
    href: contactPage(c.id),
  }
}

const NOTEBOOKS: SearchPlace = {
  id: 'notebooks',
  label: 'Notebooks',
  icon: Book,
  on: (page) => page.pathname === '/notebooks',
  find: async (q, { qc, limit }) => {
    const all = await loaded(qc, ['notebooks'], api.notebooks)
    return all
      .filter((n) => says(q, n.name))
      .slice(0, limit)
      .map((n) => ({ id: `notebook:${n.id}`, title: n.name, note: plural(n.count, 'note'), to: `/?notebook=${n.id}` }))
  },
}

/** The list of notes a page shows, when it's narrower than everything. */
function listAt(page: URL, notebooks: Notebook[] | undefined): SearchPlace | null {
  if (page.pathname !== '/') return null
  const p = page.searchParams
  const notebook = p.get('notebook')
  if (notebook)
    return listPlace(
      `notebook:${notebook}`,
      notebooks?.find((n) => n.id === notebook)?.name ?? 'This notebook',
      Book,
      { notebook_id: notebook },
      { notebook },
    )
  const tag = p.get('tag')
  if (tag) return listPlace(`tag:${tag}`, `#${tag}`, Hash, { tag }, { tag })
  if (p.get('view') === 'pinned') return listPlace('pinned', 'Pinned', Pin, { pinned: true }, { view: 'pinned' })
  if (p.get('view') === 'trash') return listPlace('trash', 'Trash', Trash2, { trashed: true }, { view: 'trash' })
  return null
}

/** Every place a search from this page can be narrowed to, with the page's own first, and which one that is. */
export function useSearchPlaces(from: string): { here: SearchPlace | null; places: SearchPlace[] } {
  const { modules, links } = useModules()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks }).data
  return useMemo(() => {
    const page = new URL(from, 'http://x')
    const position = (name: string) => links.findIndex((l) => modules.find((m) => m.name === name)?.links?.includes(l))
    const theirs = modules
      .filter((m) => m.search)
      .sort((a, b) => position(a.name) - position(b.name))
      .flatMap((m) => m.search!)
    const all = [NOTES, TASKS, ...theirs, CONTACTS, ...(caps?.gdrive_connected ? [DRIVE] : [])]
    const here = [...all, NOTEBOOKS].find((p) => p.on(page, caps)) ?? listAt(page, notebooks)
    return { here, places: [...(here ? [here] : []), ...all.filter((p) => p !== here && !p.private)] }
  }, [from, modules, links, caps, notebooks])
}
