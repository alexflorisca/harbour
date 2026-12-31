import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { FolderOpen, Loader2, LogIn, PackageOpen, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type ImportRun } from '../../api'
import { ask } from '../../lib/ask'
import { ago, plural } from '../../lib/format'
import { showError } from '../../lib/showError'
import { canChooseFolder, folderName, zipFolder } from '../../lib/zipFolder'
import { Card } from './parts'

interface App {
  name: string
  /** How to get the notes out of it, a line for each step. */
  steps: ReactNode[]
  accept: string
  /** Its notes are, or can be, a folder on the computer. */
  folder?: 'only' | 'too'
  note?: string
  /** The account can be signed in to instead, with nothing to export. */
  connect?: ReactNode
}

const B = ({ children }: { children: ReactNode }) => <b className="font-medium text-ink">{children}</b>

const APPS: App[] = [
  {
    name: 'Evernote',
    connect: <ConnectEvernote />,
    steps: [
      <>
        In Evernote on a computer, right-click a notebook and choose <B>Export…</B>
      </>,
      <>
        Pick the <B>ENEX</B> format and save it. Do this for each notebook.
      </>,
      'Choose the files here, all at once if you like.',
    ],
    accept: '.enex,.zip',
    note: 'Notebooks, tags, dates, checklists, tasks and attachments come too.',
  },
  {
    name: 'Apple Notes',
    steps: [
      'On a Mac with macOS 26 or later, open a folder in Notes and press ⌘A to select its notes.',
      <>
        Choose <B>File → Export as → Markdown</B> and save it. The folder it makes becomes a notebook, so name it as you’d like that called.
      </>,
      'Choose that folder here.',
    ],
    accept: '.zip',
    folder: 'too',
    note: 'Apple leaves out dates and locked notes. With a big folder, export about 100 notes at a time: some people find notes missing from larger exports.',
  },
  {
    name: 'Notion',
    steps: [
      <>
        In Notion on a computer, open <B>Settings → General</B> and choose <B>Export all workspace content</B>.
      </>,
      <>
        Pick <B>Markdown &amp; CSV</B>, with everything included.
      </>,
      'Choose the .zip Notion emails you here, as it is.',
    ],
    accept: '.zip',
    note: 'Pages keep their links to each other. Each database becomes a note with a table, and rows with something written in them become notes. Board and calendar views and comments stay behind.',
  },
  {
    name: 'Obsidian',
    steps: ['Choose your vault’s folder here. Nothing in it is changed.'],
    accept: '.zip',
    folder: 'too',
    note: 'Links between notes, tags, properties, pictures and files come too. Canvases, bases and Excalidraw drawings stay behind.',
  },
  {
    name: 'Google Keep',
    steps: [
      <>
        Open{' '}
        <a href="https://takeout.google.com" target="_blank" rel="noreferrer" className="text-accent underline">
          Google Takeout
        </a>
        , choose <B>Deselect all</B>, then tick <B>Keep</B>.
      </>,
      'Create the export as a .zip, and download it when Google emails you.',
      'Choose the .zip here.',
    ],
    accept: '.zip',
    note: 'Labels, checklists, dates and pictures come too. Notes in Keep’s bin don’t.',
  },
  {
    name: 'Bear',
    steps: [
      <>
        In Bear on a Mac, choose <B>File → Backup Notes…</B> and save the backup.
      </>,
      'Choose the .bear2bk file here.',
    ],
    accept: '.bear2bk,.textpack,.zip',
    folder: 'too',
    note: 'Tags and pictures come too.',
  },
  {
    name: 'Joplin',
    steps: [
      <>
        In Joplin on a computer, choose <B>File → Export all → JEX</B>.
      </>,
      'Choose the .jex file here.',
    ],
    accept: '.jex',
    note: 'Notebooks, tags, dates, attachments and links between notes come too.',
  },
  {
    name: 'Simplenote',
    steps: ['In Simplenote on a computer, export your notes to a .zip.', 'Choose the .zip here, as it is.'],
    accept: '.zip',
    note: 'Tags and dates come too.',
  },
  {
    name: 'Harbour',
    steps: [
      <>
        In the other Harbour, open <B>Settings → Data</B> and choose <B>Download everything</B>.
      </>,
      'Choose the .zip here, as it is.',
    ],
    accept: '.zip',
    note: 'Everything in it comes back: notes, tasks, journal, money and the rest. What’s already here isn’t changed or doubled. Banks and Google need connecting again.',
  },
  {
    name: 'Another app',
    steps: [
      <>
        Export your notes as <B>Markdown</B> or <B>TextBundle</B>. Craft, Ulysses, UpNote and many others can.
      </>,
      'Choose the folder or .zip here.',
    ],
    accept: '.zip,.textpack',
    folder: 'too',
    note: 'Plain text files, PDFs, photos and Word files in it come too.',
  },
]

/** Bringing notes over from another app: pick it, follow its few steps, and see how it went. */
export function MoveIn() {
  const [picked, setPicked] = useState<string | null>(null)
  const app = APPS.find((a) => a.name === picked)
  return (
    <Card
      icon={<PackageOpen size={18} />}
      title="Move in from another app"
      description="Your notes come across with their notebooks, tags, pictures and links. The other app isn’t changed."
    >
      <div className="grid grid-cols-[repeat(auto-fill,minmax(6rem,1fr))] gap-2" role="group" aria-label="Which app">
        {APPS.map((a) => (
          <button
            key={a.name}
            aria-pressed={a.name === picked}
            onClick={() => setPicked(a.name === picked ? null : a.name)}
            className={clsx(
              'min-h-12 rounded-xl border px-2 py-2 text-sm',
              a.name === picked ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line text-muted hover:text-ink',
            )}
          >
            {a.name}
          </button>
        ))}
      </div>
      {app && <Steps key={app.name} app={app} />}
      <Imports />
    </Card>
  )
}

/** Signing in to Evernote, which brings the whole account in with nothing to export. */
function ConnectEvernote() {
  const [leaving, setLeaving] = useState(false)
  const connect = async () => {
    setLeaving(true)
    try {
      const { url } = await api.connectEvernote()
      window.location.href = url
    } catch (e) {
      showError(e)
      setLeaving(false)
    }
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        On a <B>paid Evernote plan</B>, sign in and everything comes across by itself. Harbour only reads your notes, and signs out when it
        has finished. Evernote tasks need the export below.
      </p>
      <button disabled={leaving} onClick={connect} className="btn-primary flex">
        {leaving ? <Loader2 size={15} className="animate-spin" /> : <LogIn size={15} />} Connect Evernote
      </button>
      <p className="mt-4 border-t border-line/70 pt-4 text-sm font-medium">Or export your notes, on any plan</p>
    </div>
  )
}

function Steps({ app }: { app: App }) {
  const qc = useQueryClient()
  const file = useRef<HTMLInputElement>(null)
  const folder = useRef<HTMLInputElement>(null)
  const [sending, setSending] = useState(false)
  const folders = !!app.folder && canChooseFolder()

  // React has no name for this attribute.
  useEffect(() => folder.current?.setAttribute('webkitdirectory', ''), [])

  const send = async (get: () => Promise<File[]>) => {
    setSending(true)
    try {
      for (const f of await get()) await api.importArchive(f, app.name === 'Another app' ? '' : app.name)
      qc.invalidateQueries({ queryKey: ['imports'] })
    } catch (e) {
      toast.error('Couldn’t import', { description: (e as Error).message })
    } finally {
      setSending(false)
    }
  }
  const chosen = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    e.target.value = ''
    return files
  }

  return (
    <div className="animate-enter space-y-3">
      {app.connect}
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted">
        {app.steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        {folders && (
          <button disabled={sending} onClick={() => folder.current?.click()} className="btn-primary flex">
            {sending ? <Loader2 size={15} className="animate-spin" /> : <FolderOpen size={15} />} Choose the folder
          </button>
        )}
        <button
          disabled={sending}
          onClick={() => file.current?.click()}
          className={clsx(
            'press flex items-center gap-2 rounded-full px-4 py-2 text-sm font-medium disabled:opacity-50',
            folders || app.connect ? 'border border-line text-muted hover:text-ink' : 'btn-accent bg-accent text-white',
          )}
        >
          {!folders && (sending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />)}
          {folders ? 'Or a file' : `Choose the ${app.accept.split(',')[0]} file`}
        </button>
      </div>
      {app.note && <p className="text-xs text-muted">{app.note}</p>}
      <input
        ref={file}
        type="file"
        aria-label={`${app.name} files`}
        accept={app.accept}
        multiple
        hidden
        onChange={(e) => {
          const files = chosen(e)
          if (files.length) void send(async () => files)
        }}
      />
      <input
        ref={folder}
        type="file"
        aria-label={`${app.name} folder`}
        multiple
        hidden
        onChange={(e) => {
          const files = chosen(e)
          // What Notes calls the folder when it isn't given a name.
          const unnamed = app.name === 'Apple Notes' && folderName(files) === 'Archive'
          if (files.length) void send(async () => [await zipFolder(files, unnamed ? 'Apple Notes' : undefined)])
        }}
      />
    </div>
  )
}

/** The latest imports: how far each has got, then what came in, what didn't, and undoing it. */
function Imports() {
  const qc = useQueryClient()
  const runs = useQuery({
    queryKey: ['imports'],
    queryFn: api.imports,
    refetchInterval: (q) => (q.state.data?.some((r) => r.state === 'running') ? 1500 : false),
  })
  const running = runs.data?.filter((r) => r.state === 'running').length ?? 0
  const count = runs.data?.length
  const before = useRef({ running, count })
  useEffect(() => {
    // One has just finished. Harbour's own export can bring back anything, so every page has changed.
    if (running < before.current.running || (before.current.count !== undefined && count !== before.current.count))
      void qc.invalidateQueries()
    before.current = { running, count }
  }, [running, count, qc])
  if (!runs.data?.length) return null
  return (
    <ul className="divide-y divide-line/60 border-t border-line/70">
      {runs.data.slice(0, 5).map((r) => (
        <Import key={r.id} run={r} />
      ))}
    </ul>
  )
}

function Import({ run }: { run: ImportRun }) {
  const qc = useQueryClient()
  const undo = useMutation({
    mutationFn: () => api.undoImport(run.id),
    onSuccess: ({ kept }) => {
      if (kept) toast(`Kept ${plural(kept, 'thing')} you’ve changed since`)
      qc.invalidateQueries()
    },
    onError: showError,
  })
  const confirm = async () => {
    const yes = await ask({
      title: 'Undo this import?',
      body: also(run)
        ? `${run.created ? `${plural(run.created, 'note')} will move to trash, and the` : 'The'} other things it brought in will be deleted. Whatever you’ve changed since stays.`
        : `${plural(run.created, 'note')} will move to trash. Any you’ve changed since stay.`,
      action: 'Undo import',
    })
    if (yes) undo.mutate()
  }
  return (
    <li className="flex items-start gap-3 py-3 last:pb-0">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{run.name}</p>
        <p className={clsx('text-sm', run.state === 'failed' ? 'text-danger' : 'text-muted')}>{outcome(run)}</p>
        {run.state === 'done' && run.created > 0 && also(run) && <p className="text-xs text-muted">Also brought in: {also(run)}.</p>}
        {run.state === 'done' && run.waiting > 0 && (
          <p className="text-xs text-muted">
            {plural(run.waiting, 'more thing')} on emails or Drive files, such as reminders, {run.waiting === 1 ? 'comes' : 'come'} back
            once Google is connected and they’ve been read in.
          </p>
        )}
        {run.state !== 'running' && leftOut(run) && <p className="text-xs text-muted">{leftOut(run)}</p>}
        {run.state === 'running' && !!run.total && (
          <div className="mt-2 h-1 overflow-hidden rounded-full bg-raised">
            <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${(100 * run.created) / run.total}%` }} />
          </div>
        )}
      </div>
      {run.state !== 'running' && run.state !== 'undone' && (run.created > 0 || !!also(run) || run.waiting > 0) && (
        <button onClick={confirm} disabled={undo.isPending} className="btn-outline btn-small shrink-0">
          Undo
        </button>
      )}
    </li>
  )
}

function outcome(r: ImportRun) {
  if (r.state === 'running') return r.total ? `Bringing in ${r.created.toLocaleString()} of ${r.total.toLocaleString()}…` : 'Reading it…'
  if (r.state === 'undone') return r.created ? 'Undone. Its notes are in the trash.' : 'Undone.'
  if (r.state === 'failed') return r.error ? `Didn’t finish: ${r.error}` : 'Didn’t finish. Try it again.'
  if (!r.created && also(r)) return `Brought in ${also(r)} · ${ago(r.finished_at ?? r.created_at)}`
  if (!r.created) return r.skipped ? 'Nothing new: you already have what’s in it.' : 'There were no notes in it.'
  const into = r.notebooks.length > 3 ? plural(r.notebooks.length, 'notebook') : r.notebooks.join(', ')
  return `Brought in ${plural(r.created, 'note')}${into ? ` to ${into}` : ''} · ${ago(r.finished_at ?? r.created_at)}`
}

/** What came back besides notes, from an export of Harbour's own: "112 tasks, 9 habits". */
function also(r: ImportRun) {
  return Object.entries(r.also)
    .map(([what, n]) => `${n.toLocaleString()} ${n === 1 ? singular(what) : what.toLowerCase()}`)
    .join(', ')
}

const singular = (what: string) =>
  what
    .toLowerCase()
    .replace(/ies$/, 'y')
    .replace(/(search)es$/, '$1')
    .replace(/s$/, '')

/** What didn't come across, as one line: "Left out: 2 Obsidian canvas, 1 empty. 4 you already have." */
function leftOut(r: ImportRun) {
  const kinds = Object.entries(r.left_out)
  const known = kinds.length ? `Left out: ${kinds.map(([why, n]) => `${n} ${why}`).join(', ')}.` : ''
  const had = r.created && r.skipped ? `${r.skipped} skipped, which you already have or couldn’t be read.` : ''
  return [known, had].filter(Boolean).join(' ')
}
