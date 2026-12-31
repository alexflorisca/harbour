import type { Item } from '../api'

/**
 * A stand-in for Harbour's notes API, reached through `fetch` as the real one is. It keeps the server's rule that a
 * save made on an older copy of the text is refused, so tests can play a second device with `edit`.
 */
export class FakeNotes {
  notes = new Map<string, Item>()
  /** Every request made, as "PATCH /api/items/n1". */
  requests: string[] = []
  /** What stands between the app and the server: nothing, no connection, or a server that answers with this status. */
  trouble: null | 'offline' | number = null
  /** Holds the answer to each save until released. */
  hold: Promise<unknown> | null = null
  private made = 0
  private version = 0

  add(id: string, fields: Partial<Item> = {}): Item {
    const note = {
      id,
      kind: 'note',
      title: '',
      icon: '',
      source: 'manual',
      body_html: '',
      body_version: `v${++this.version}`,
      pinned: false,
      tags: [],
      files: [],
      reminders: [],
      notebook_id: null,
      trashed_at: null,
      updated_at: this.now(),
      ...fields,
    } as unknown as Item
    this.notes.set(id, note)
    return note
  }

  /** Another device changing the text. */
  edit(id: string, body_html: string) {
    // A new object each time: the app may hold the one it was given.
    this.notes.set(id, { ...this.notes.get(id)!, body_html, body_version: `v${++this.version}`, updated_at: this.now() })
  }

  text = (id: string) => this.notes.get(id)?.body_html
  copies = () => [...this.notes.values()].filter((n) => n.title.endsWith('(conflict copy)'))
  private now = () => new Date(Date.UTC(2026, 0, 1) + ++this.version * 1000).toISOString()

  fetch = async (url: string, init: RequestInit = {}): Promise<Response> => {
    const method = init.method ?? 'GET'
    // The app asks this every few seconds while the server isn't answering.
    if (url !== '/api/health') this.requests.push(`${method} ${url}`)
    if (this.trouble === 'offline') throw new TypeError('Failed to fetch')
    if (this.trouble) return Response.json({ detail: 'no' }, { status: this.trouble })
    const id = url.match(/^\/api\/items\/([^/]+)/)?.[1]
    const note = id ? this.notes.get(id) : undefined
    if (id && !note) return Response.json({ detail: 'That item no longer exists.' }, { status: 404 })
    if (method === 'POST' && url === '/api/items') {
      const { id: chosen = `made${++this.made}`, ...fields } = JSON.parse(init.body as string)
      return Response.json({ ...this.add(chosen, fields) })
    }
    if (method === 'POST' && url.endsWith('/discard-if-empty')) {
      return Response.json({ discarded: !note!.body_html.replace(/<[^>]*>|\s/g, '') && this.notes.delete(id!) })
    }
    if (method === 'PATCH') {
      const { base_version, ...changes } = JSON.parse(init.body as string)
      if (changes.body_html !== undefined && base_version && base_version !== note!.body_version && changes.body_html !== note!.body_html) {
        return Response.json({ detail: 'this note was changed elsewhere' }, { status: 409 })
      }
      if (changes.body_html !== undefined && changes.body_html !== note!.body_html) this.edit(id!, changes.body_html)
      const answer = { ...this.notes.get(id!)!, ...changes }
      this.notes.set(id!, answer)
      if (this.hold) await this.hold
      return Response.json(answer)
    }
    return Response.json({ ...note! })
  }
}
