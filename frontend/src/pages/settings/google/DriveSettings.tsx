import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, Loader2, RefreshCw } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type DriveStatus } from '../../../api'
import { ago } from '../../../lib/format'
import { showError } from '../../../lib/showError'
import { withoutTheWay } from './services'
import { Problem, ReconnectButton, FixLink } from './Problem'

/** Does something, says when it's under way, and looks again. */
type Run = (fn: () => Promise<unknown>, done: string) => () => Promise<void>

const n = (x: number) => x.toLocaleString()

export function DriveSettings({ onReconnect }: { onReconnect: () => void }) {
  const qc = useQueryClient()
  const status = useQuery({
    queryKey: ['drive', 'status'],
    queryFn: api.driveStatus,
    refetchInterval: (q) => {
      const d = q.state.data
      return d && (d.index.syncing || d.index.text_pending || d.backup.running) ? 3000 : 30000
    },
  })
  const refresh = () => qc.invalidateQueries({ queryKey: ['drive'] })
  const run: Run = (fn, done) => async () => {
    try {
      await fn()
      toast.success(done)
      refresh()
    } catch (e) {
      showError(e)
    }
  }

  // Home's line about a backup that stopped leads here, below the accounts.
  const { hash } = useLocation()
  const top = useRef<HTMLDivElement>(null)
  const loaded = !!status.data
  useEffect(() => {
    if (loaded && hash === '#drive') top.current?.scrollIntoView({ block: 'center' })
  }, [loaded, hash])

  const s = status.data
  if (!s) {
    return (
      <div className="flex justify-center p-4 text-faint">
        <Loader2 size={16} className="animate-spin" />
      </div>
    )
  }
  const { index } = s

  return (
    <div ref={top} className="space-y-5">
      {s.error ? (
        <Problem>
          {withoutTheWay(s.error)}
          <ReconnectButton onClick={onReconnect} />
        </Problem>
      ) : (
        index.error && (
          <Problem>
            <span className="min-w-0 flex-1">{index.error.text}</span>
            {index.error.link && <FixLink href={index.error.link}>Open Google</FixLink>}
            {index.error.reconnect && <ReconnectButton onClick={onReconnect} />}
          </Problem>
        )
      )}

      <SearchIndex status={s} run={run} />
      <Backup backup={s.backup} run={run} onReconnect={onReconnect} />
    </div>
  )
}

/** How much of each account's Drive can be searched. */
function SearchIndex({ status, run }: { status: DriveStatus; run: Run }) {
  const navigate = useNavigate()
  const { index } = status
  const others = (status.accounts ?? []).filter((a) => a.account !== 'main')
  const main = (status.accounts ?? []).find((a) => a.account === 'main')
  const textDone = index.text_done - index.media_done
  const textTotal = textDone + index.text_pending - index.media_pending + index.text_failed
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <h3 className="group-label">Search index</h3>
        <button
          onClick={run(api.driveSync, 'Syncing with Google Drive')}
          className="tap ml-auto flex items-center gap-1 text-xs text-muted hover:text-ink"
        >
          <RefreshCw size={12} className={clsx(index.syncing && 'animate-spin')} /> Sync now
        </button>
        <button onClick={() => navigate('/?view=drive')} className="tap flex items-center gap-1 text-xs text-accent hover:underline">
          Browse <ChevronRight size={12} />
        </button>
      </div>
      {others.map((o) => (
        <p key={o.account} className="text-sm">
          {o.email}:{' '}
          {o.indexed
            ? `${n(o.files)} files searchable, text read from ${n(o.text_done)}${o.text_pending ? `, ${n(o.text_pending)} waiting` : ''}.`
            : o.syncing
              ? `reading… ${n(o.scanned)} files so far.`
              : o.error
                ? o.error.text
                : 'waiting to be read.'}
        </p>
      ))}
      {main === undefined && others.length > 0 ? null : !index.indexed ? (
        <p className="text-sm text-muted">
          {index.syncing ? `Reading your Drive… ${n(index.scanned)} files so far.` : 'Waiting to read your Drive.'}
        </p>
      ) : (
        <>
          <p className="text-sm">
            {others.length > 0 && main ? `${main.email}: ` : ''}
            {n(index.files)} files in {n(index.folders)} folders are searchable by name.
            {textTotal > 0 && (
              <>
                {' '}
                Text read from {n(textDone)} of {n(textTotal)} documents and images.
              </>
            )}
          </p>
          {textTotal > 0 && index.text_pending > 0 && (
            <div className="h-1.5 overflow-hidden rounded-full bg-raised">
              <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${(100 * textDone) / textTotal}%` }} />
            </div>
          )}
          <p className="text-xs text-faint">
            {index.last_sync ? `Checked for changes ${ago(index.last_sync)}. ` : ''}
            {index.transcribe_folders > 0
              ? `${n(index.media_done)} videos and recordings transcribed${index.media_pending ? `, ${n(index.media_pending)} waiting` : ''}. `
              : 'Videos and audio are found by name; turn on transcription for a folder in the Google Drive browser. '}
            {index.text_failed > 0 && `${n(index.text_failed)} couldn’t be read.`}
          </p>
        </>
      )}
    </div>
  )
}

/** Copying everything to a folder in Drive, for a new machine to start from. */
function Backup({ backup, run, onReconnect }: { backup: DriveStatus['backup']; run: Run; onReconnect: () => void }) {
  return (
    <div className="space-y-2 border-t border-line pt-4">
      <div className="flex items-center gap-2">
        <h3 className="group-label">Backup</h3>
        {backup.enabled && backup.allowed && (
          <button
            onClick={run(api.driveBackupNow, 'Backing up to Google Drive')}
            className="tap ml-auto flex items-center gap-1 text-xs text-muted hover:text-ink"
          >
            <RefreshCw size={12} className={clsx(backup.running && 'animate-spin')} /> Back up now
          </button>
        )}
      </div>
      {!backup.allowed ? (
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
          Harbour needs one more permission to create its backup folder.
          <button onClick={onReconnect} className="btn-primary btn-small">
            Reconnect Google Drive
          </button>
        </div>
      ) : (
        <>
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={backup.enabled}
              onChange={(e) => run(() => api.driveBackup(e.target.checked), e.target.checked ? 'Backup turned on' : 'Backup turned off')()}
              className="size-4"
            />
            Copy everything to a “Harbour backup” folder in my Drive
          </label>
          {backup.enabled && (
            <p className="text-xs text-faint">
              {n(backup.files_backed_up)} of {n(backup.files_total)} files copied
              {backup.last_snapshot ? `, database copied ${ago(backup.last_snapshot)}` : ''}. Files stay on this machine too; new ones are
              copied every 15 minutes and the database once a day.
            </p>
          )}
          {backup.error && backup.enabled && <p className="text-xs text-danger">Last backup didn’t finish: {backup.error}</p>}
          <p className="text-xs text-faint">
            To restore on a new machine, connect Drive there, stop the server and run{' '}
            <code className="rounded bg-raised px-1">uv run harbour restore</code>.
          </p>
        </>
      )}
    </div>
  )
}
