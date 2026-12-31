import { useQuery } from '@tanstack/react-query'
import { ChevronDown, HardDrive, Library, Mail } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { api } from '../api'

/** Background work that reads what is already in the library: files, scans and recordings. */
const LIBRARY_JOBS = ['import_file', 'import_evernote', 'process', 'layout', 'title', 'embed', 'embed_backfill']
/** Fewer than this many waiting is everyday work, not a first read, and isn't worth a card. */
const LIBRARY_MIN = 10
/** Gmail reads about 50,000 emails in 15 minutes, until there's a measured rate to go on. */
const GMAIL_PER_MINUTE = 3300

interface Row {
  key: string
  icon: ReactNode
  title: string
  /** What is going on, in plain words. */
  detail: string
  done: number
  total: number | null
  /** A guess until a rate has been measured. */
  perMinute?: number
  /** Said when there is no way to tell yet. */
  hint?: string
}

const n = (x: number) => x.toLocaleString()

/** How long is left, in words: "about 20 minutes", "about 2 hours". */
function timeLeft(minutes: number) {
  if (minutes < 1.5) return 'about a minute left'
  if (minutes < 55) return `about ${Math.round(minutes / 5) * 5 || Math.round(minutes)} minutes left`
  const hours = Math.round(minutes / 30) / 2
  return `about ${hours === 1 ? 'an hour' : `${hours} hours`} left`
}

/** Progress per minute, measured since this screen first saw the count. */
function useRates() {
  const first = useRef<Record<string, { at: number; done: number }>>({})
  return (key: string, done: number) => {
    const start = first.current[key]
    if (!start || done < start.done) {
      first.current[key] = { at: Date.now(), done }
      return null
    }
    const minutes = (Date.now() - start.at) / 60000
    // Too soon to say, or nothing has moved yet.
    if (minutes < 0.4 || done === start.done) return null
    return (done - start.done) / minutes
  }
}

/** What Harbour is reading for the first time (Gmail, Drive, files brought in), with how long it should take.
 * Shows only while there is something to say and stays out of the way: one line when folded. */
export default function SetupProgress({ className, always }: { className?: string; always?: boolean }) {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const gmailOn = !!caps.data?.gmail_connected
  const driveOn = !!caps.data?.gdrive_connected
  const busy = (q: { state: { data?: unknown } }) => (q.state.data ? 5000 : false)
  const gmail = useQuery({
    queryKey: ['gmail', 'status'],
    queryFn: api.gmailStatus,
    enabled: gmailOn,
    refetchInterval: (q) => (q.state.data?.indexed ? 60000 : busy(q)),
  })
  const drive = useQuery({
    queryKey: ['drive', 'status'],
    queryFn: api.driveStatus,
    enabled: driveOn,
    refetchInterval: (q) => (q.state.data?.index.indexed && !q.state.data.index.text_pending ? 60000 : busy(q)),
  })
  const jobs = useQuery({ queryKey: ['jobs', 'summary'], queryFn: api.jobsSummary, refetchInterval: 5000 })
  const rate = useRates()
  const [open, setOpen] = useState(() => localStorage.getItem('setup-progress') !== 'folded')
  const toggle = () => {
    localStorage.setItem('setup-progress', open ? 'folded' : 'open')
    setOpen(!open)
  }

  const rows: Row[] = []
  const g = gmail.data
  if (gmailOn && g && g.enabled && !g.indexed && !g.error) {
    rows.push({
      key: 'gmail',
      icon: <Mail size={15} />,
      title: 'Reading your email',
      detail: g.scanned
        ? `${n(g.scanned)} emails so far. Harbour only reads, it never sends or changes mail.`
        : 'Starting… Harbour only reads, it never sends or changes mail.',
      done: g.scanned,
      total: g.total ? Math.max(g.total, g.scanned) : null,
      perMinute: GMAIL_PER_MINUTE,
    })
  }
  const d = drive.data?.index
  if (driveOn && d && !d.error) {
    if (!d.indexed) {
      rows.push({
        key: 'drive-list',
        icon: <HardDrive size={15} />,
        title: 'Finding your Drive files',
        detail: d.scanned ? `${n(d.scanned)} found so far. Your files stay in Drive.` : 'Starting… Your files stay in Drive.',
        done: d.scanned,
        total: null,
        hint: 'usually a few minutes',
      })
    } else if (d.text_pending > 0) {
      rows.push({
        key: 'drive-text',
        icon: <HardDrive size={15} />,
        title: 'Reading your Drive files',
        detail: `${n(d.text_done)} of ${n(d.text_done + d.text_pending)} read, so their words come up in search.`,
        done: d.text_done,
        total: d.text_done + d.text_pending,
      })
    }
  }
  const waiting = LIBRARY_JOBS.reduce((sum, type) => sum + (jobs.data?.queued[type] ?? 0), 0)
  if (waiting >= LIBRARY_MIN) {
    rows.push({
      key: 'library',
      icon: <Library size={15} />,
      title: 'Reading your notes and files',
      detail: `${n(waiting)} to go: text from scans, recordings and documents, so everything is searchable.`,
      // Counting down: done grows as the queue shrinks.
      done: -waiting,
      total: null,
    })
  }
  if (!rows.length) {
    return always ? <p className={`text-sm text-muted ${className ?? ''}`}>Everything is ready.</p> : null
  }

  const estimates = rows.map((r) => {
    const measured = rate(r.key, r.done)
    if (r.key === 'library') return measured ? timeLeft(waiting / measured) : 'working out how long…'
    const perMinute = measured ?? r.perMinute
    if (r.total && perMinute) return timeLeft((r.total - r.done) / perMinute)
    return r.hint ?? 'working out how long…'
  })

  return (
    <section className={`animate-enter rounded-2xl bg-panel text-sm shadow-card ${className ?? ''}`} aria-live="polite">
      <button onClick={toggle} className="flex w-full items-center gap-2.5 px-4 py-3 text-left" aria-expanded={open}>
        <span className="size-2 shrink-0 rounded-full bg-accent" />
        <span className="min-w-0 flex-1 truncate font-medium">
          Getting Harbour ready
          {!open && (
            <span className="font-normal text-muted">
              {' '}
              · {rows[0].title.toLowerCase()}, {estimates[0]}
            </span>
          )}
        </span>
        <ChevronDown size={16} className={`shrink-0 text-faint transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="space-y-3.5 px-4 pb-4">
          {rows.map((r, i) => {
            const share = r.total ? Math.min(1, Math.max(0, r.done / r.total)) : null
            return (
              <div key={r.key} className="flex gap-3">
                <span className="mt-0.5 shrink-0 text-accent">{r.icon}</span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="font-medium">{r.title}</span>
                    <span className="shrink-0 text-xs text-faint">{estimates[i]}</span>
                  </div>
                  <p className="mt-0.5 text-[0.8125rem] text-muted">{r.detail}</p>
                  <div className="mt-2 h-1 overflow-hidden rounded-full bg-raised">
                    {share === null ? (
                      <div className="h-full w-1/3 animate-pulse rounded-full bg-accent/50" />
                    ) : (
                      <div
                        className="h-full rounded-full bg-accent transition-[width] duration-700"
                        style={{ width: `${Math.max(3, share * 100)}%` }}
                      />
                    )}
                  </div>
                </div>
              </div>
            )
          })}
          <p className="text-xs text-faint">Use Harbour as normal meanwhile. Search fills in as it goes, and you can close this page.</p>
        </div>
      )}
    </section>
  )
}
