import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { api, exportUrl } from '../../api'
import { PlaceholderRows } from '../../components/Placeholder'
import { jobLabel } from '../../lib/jobs'
import { plural } from '../../lib/format'
import { Problem } from './google/Problem'
import { Card, Status } from './parts'

export function ExportAll() {
  const parts = useQuery({ queryKey: ['export', 'parts'], queryFn: api.exportParts })
  // What's left out is remembered rather than what's in, and only while the page is open, so nothing new is ever missed.
  const [out, setOut] = useState<string[]>([])
  const list = parts.data ?? []
  const left = list.filter((p) => out.includes(p.id))
  return (
    <Card icon={<Download size={18} />} title="Export" description="Everything you’ve saved, as plain files you can open anywhere.">
      {parts.isError && <Problem>Couldn’t see what there is to export: {(parts.error as Error).message}</Problem>}
      {parts.isLoading && <PlaceholderRows rows={5} />}
      {list.length > 0 && (
        <>
          <fieldset className="space-y-1">
            <legend className="mb-1 text-xs font-medium text-muted">What to include</legend>
            {list.map((p) => (
              <label key={p.id} className="flex cursor-pointer items-start gap-3 py-1.5 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0"
                  checked={!out.includes(p.id)}
                  onChange={(e) => setOut(e.target.checked ? out.filter((id) => id !== p.id) : [...out, p.id])}
                />
                <span>
                  <span className="font-medium">{p.label}</span>
                  <span className="block text-xs text-muted">{p.holds}</span>
                </span>
              </label>
            ))}
          </fieldset>
          {left.length === list.length ? (
            <button disabled className="btn-outline inline-flex">
              <Download size={14} className="text-accent" /> Tick something to download
            </button>
          ) : (
            <a href={exportUrl(left.map((p) => p.id))} download className="btn-outline inline-flex">
              <Download size={14} className="text-accent" /> {left.length ? 'Download what’s ticked' : 'Download everything'}
            </a>
          )}
        </>
      )}
      <p className="text-xs text-faint">
        You get a zip. Notes are Markdown files in a folder per notebook, with their files beside them. Lists and tables open in any
        spreadsheet. Emails, calendar events, Google contacts and Drive files stay in Google. To bring it all back, choose the zip under
        Import.
      </p>
    </Card>
  )
}

export function SystemStatus() {
  const qc = useQueryClient()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const stats = useQuery({ queryKey: ['stats'], queryFn: api.stats })
  const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api.jobs(), refetchInterval: 3000 })
  const failed = jobs.data?.filter((j) => j.status === 'failed') ?? []
  const c = caps.data
  const copies = c?.backup_problems?.find((p) => p.where === 'computer')

  return (
    <Card icon={<RefreshCw size={18} />} title="System" description="What this server can do, and background work.">
      {copies && <Problem>The daily copy of your library didn’t finish: {copies.text}</Problem>}
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <Status label="Storage" value={c?.storage === 's3' ? 'Amazon S3 / compatible' : 'Local disk'} ok />
        <Status label="Reading scans" value={c?.ocr ? 'Tesseract + OCRmyPDF' : 'Not installed'} ok={c?.ocr} />
        <Status label="Transcription" value={c?.transcription ? `Whisper (${c.whisper_model})` : 'Off'} ok={c?.transcription} />
        <Status label="Document formatting" value={c?.layout ? 'Docling (headings, tables)' : 'Off'} ok={c?.layout} />
        <Status
          label="Automatic titles"
          value={c?.auto_titles === 'local' ? 'Local model' : c?.auto_titles === 'heuristic' ? 'First sentence' : 'Off'}
          ok={c?.auto_titles !== 'off'}
        />
        <Status
          label="Auto-organise"
          value={
            c?.ai
              ? `${c.ai_name ?? 'Claude'} (${c.ai_model}${c.claude_code?.enabled ? ', via Claude Code' : ''})`
              : c?.claude_code?.enabled
                ? 'Off: Claude Code not signed in'
                : 'Off: choose an AI in Connections'
          }
          ok={c?.ai}
        />
      </dl>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
        <span>{stats.data?.jobs_pending ? `${plural(stats.data.jobs_pending, 'job')} waiting` : 'Nothing waiting'}</span>
        {failed.length > 0 && (
          <>
            <span className="text-danger">{failed.length} couldn’t be processed</span>
            <button
              onClick={async () => {
                await api.retryFailed()
                qc.invalidateQueries({ queryKey: ['jobs'] })
              }}
              className="tap text-xs text-accent hover:underline"
            >
              Try again
            </button>
          </>
        )}
      </div>
      {failed.length > 0 && (
        <ul className="space-y-1 text-xs">
          {failed.slice(0, 5).map((j) => (
            <li key={j.id} className="truncate text-faint">
              <span className="text-danger">{jobLabel(j.type)}</span> {[j.title, j.error].filter(Boolean).join(': ')}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
