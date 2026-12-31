// Links to Google Drive files, shown by their file's name instead of a long address.

import { useQueries, type QueryClient } from '@tanstack/react-query'
import { api, type DriveName } from '../api'

const LINK = /https?:\/\/(?:docs|drive)\.google\.com\/[^\s<>()"']*[^\s<>()"'.,;:!?]/gi
const HOUR = 3600_000
/** The most ids the server takes at once. */
const BATCH = 50

export interface DriveLink {
  url: string
  /** Null for one that doesn't say which file it is, such as a document published to the web. */
  id: string | null
  /** What to call it until its name is known, or when no connected account can open it. */
  kind: string
}

const KINDS: Record<string, string> = {
  document: 'Google Doc',
  spreadsheets: 'Google Sheet',
  presentation: 'Google Slides',
  forms: 'Google Form',
  drawings: 'Google Drawing',
  file: 'Drive file',
}

/** The file or folder a web address leads to; null for any other address, Drive's own pages included. */
export function driveLink(url: string): DriveLink | null {
  let u: URL
  try {
    u = new URL(url)
  } catch {
    return null
  }
  if (!/^https?:$/.test(u.protocol) || !/^(docs|drive)\.google\.com$/.test(u.hostname)) return null
  const [, type, published, id] =
    u.pathname.match(/\/(document|spreadsheets|presentation|forms|drawings|file)(?:\/u\/\d+)?\/d\/(e\/)?([\w-]+)/) ?? []
  if (type) return { url, id: published ? null : id, kind: KINDS[type] }
  const folder = u.pathname.match(/\/folders\/([\w-]+)/)?.[1]
  if (folder) return { url, id: folder, kind: 'Drive folder' }
  const open = /^\/(open|uc)$/.test(u.pathname) && u.searchParams.get('id')
  return open ? { url, id: open, kind: 'Drive file' } : null
}

/** Where a Drive link leads inside Harbour, as what to add to the page's query: a file opens over the page, a folder
 * in the Drive list. Null for links to elsewhere, and for Google's own files (Docs, Sheets, Slides, forms), which are
 * read and written in Google's apps. */
export function insideDrive(url: string): { file: string } | { folder: string } | null {
  const link = driveLink(url)
  if (!link?.id || link.kind.startsWith('Google ')) return null
  return link.kind === 'Drive folder' ? { folder: link.id } : { file: link.id }
}

const GOOGLE_FILE = /^application\/vnd\.google-apps\.(document|spreadsheet|presentation)$/

/** Where Google opens one of its own Docs, Sheets or Slides; null for any other file. */
export function googleFileUrl({ id, mime }: { id: string; mime: string }): string | null {
  const kind = mime.match(GOOGLE_FILE)?.[1]
  return kind ? `https://docs.google.com/${kind === 'spreadsheet' ? 'spreadsheets' : kind}/d/${id}/edit` : null
}

/** Opens a Google Doc, Sheet or Slides at Google; false when it isn't one, so the caller opens it in Harbour. */
export function openGoogleFile(file: { id: string; mime: string } | null | undefined): boolean {
  const url = file && googleFileUrl(file)
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
  return !!url
}

/** An address for a file, whatever kind it is. */
export const driveFileUrl = (id: string) => `https://drive.google.com/file/d/${id}/view`

/** A text cut into the words around its Drive links and the links themselves. */
export function driveParts(text: string): (string | DriveLink)[] {
  const parts: (string | DriveLink)[] = []
  let from = 0
  for (const m of text.matchAll(LINK)) {
    const link = driveLink(m[0])
    if (!link) continue
    if (m.index > from) parts.push(text.slice(from, m.index))
    parts.push(link)
    from = m.index + m[0].length
  }
  if (from < text.length) parts.push(text.slice(from))
  return parts
}

const linksIn = (text: string) => driveParts(text).filter((p) => typeof p !== 'string')

export const hasDriveLink = (text: string) => /\b(docs|drive)\.google\.com\//i.test(text) && linksIn(text).length > 0

// Every row of a list asks for its own names, so those wanted at the same moment go in one request.
let waiting = new Map<string, Promise<DriveName | null>>()
let batch: Promise<Record<string, DriveName | null>> | undefined

function lookUp(id: string): Promise<DriveName | null> {
  if (waiting.size >= BATCH) {
    waiting = new Map()
    batch = undefined
  }
  const mine = waiting
  batch ??= new Promise((r) => setTimeout(r, 10)).then(() => {
    if (waiting === mine) {
      waiting = new Map()
      batch = undefined
    }
    return api.driveNames([...mine.keys()])
  })
  const name = batch.then((names) => names[id] ?? null)
  mine.set(id, name)
  return name
}

/** Said when a file in the person's Drive goes to the trash, which is Drive's as well as Harbour's. */
export const IN_DRIVE_TOO = 'It’s in the trash in Google Drive too.'

const nameQuery = (id: string) => ({
  queryKey: ['drive-name', id],
  queryFn: () => lookUp(id),
  // A file can be renamed, and one nobody could open may be shared later.
  staleTime: (q: { state: { data?: DriveName | null } }) => (q.state.data ? 24 * HOUR : HOUR),
})

/** The name of a link's file, asking the server when it isn't known yet. */
export async function driveName(qc: QueryClient, link: DriveLink): Promise<string> {
  const known = link.id ? await qc.ensureQueryData(nameQuery(link.id)).catch(() => null) : null
  return known?.name || link.kind
}

/** Names for the links in these texts: `name(link)` for one of them, `named(text)` for a text with all of them in it. */
export function useDriveNames(texts: string[]) {
  const ids = [...new Set(texts.flatMap(linksIn).flatMap((l) => l.id ?? []))]
  const names = useQueries({
    queries: ids.map(nameQuery),
    combine: (found) => found.map((f) => f.data?.name),
  })
  const name = (link: DriveLink) => (link.id && names[ids.indexOf(link.id)]) || link.kind
  return {
    name,
    named: (text: string) =>
      driveParts(text)
        .map((p) => (typeof p === 'string' ? p : name(p)))
        .join(''),
  }
}
