import { useMutation, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, EyeOff, Folder, Mic, Users } from 'lucide-react'
import type { ReactNode } from 'react'
import { toast } from 'sonner'
import { api, type DriveFolder } from '../../api'
import { DriveReconnect } from '../drive/Reconnect'
import { useDriveMenu } from '../drive/useDriveMenu'
import MoreMenu from '../item/MoreMenu'
import { TILE_GRID, WIDE_TILE_GRID } from './grid'
import { showError } from '../../lib/showError'
import { plural } from '../../lib/format'

/** Says that a choice was made on a folder above this one, so it can't be changed here. */
function SetAbove({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <p className="flex items-center gap-2 px-3 py-1.5 text-xs text-faint">
      {icon} {children}
    </p>
  )
}

function FolderToggle({
  icon,
  on,
  saving,
  onChange,
  children,
}: {
  icon: ReactNode
  on: boolean
  saving: boolean
  onChange: (on: boolean) => void
  children: ReactNode
}) {
  return (
    <label className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-muted hover:bg-panel md:py-1.5 md:text-xs">
      <input type="checkbox" checked={on} disabled={saving} onChange={(e) => onChange(e.target.checked)} className="size-4 md:size-3.5" />
      {icon}
      <span>{children}</span>
    </label>
  )
}

function TranscribeToggle({ data }: { data: DriveFolder }) {
  const qc = useQueryClient()
  const { setting, media, available } = data.transcribe
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => api.driveTranscribe(data.folder.id, enabled),
    onSuccess: (_r, enabled) => {
      for (const key of ['items', 'drive', 'stats']) qc.invalidateQueries({ queryKey: [key] })
      toast.success(enabled ? 'Transcribing videos and recordings in this folder' : 'Transcription turned off for this folder', {
        description: enabled ? 'It runs in the background, after everything else.' : undefined,
      })
    },
    onError: showError,
  })
  if (!available || !media) return null
  const label = plural(media, 'video or recording', 'videos and recordings')
  if (setting === 'inherited') return <SetAbove icon={<Mic size={13} />}>{label} here are transcribed, set on a folder above.</SetAbove>
  return (
    <FolderToggle icon={<Mic size={13} className="shrink-0" />} on={setting === 'on'} saving={toggle.isPending} onChange={toggle.mutate}>
      Transcribe {label}
      {setting !== 'on' && <span className="text-faint"> so what’s said is searchable</span>}
    </FolderToggle>
  )
}

function LeaveOutToggle({ data }: { data: DriveFolder }) {
  const qc = useQueryClient()
  const toggle = useMutation({
    mutationFn: (leftOut: boolean) => api.driveLeaveOut(data.folder.id, leftOut),
    onSuccess: (r, leftOut) => {
      for (const key of ['items', 'drive', 'stats']) qc.invalidateQueries({ queryKey: [key] })
      toast.success(
        leftOut
          ? `Folder left out; ${r.dropped.toLocaleString()} files removed from Harbour`
          : 'Folder brought back; its files are read in the background',
      )
    },
    onError: showError,
  })
  if (!data.path.length) return null
  if (data.left_out === 'inherited') return <SetAbove icon={<EyeOff size={13} />}>Left out of Harbour, set on a folder above.</SetAbove>
  return (
    <FolderToggle
      icon={<EyeOff size={13} className="shrink-0" />}
      on={data.left_out === 'on'}
      saving={toggle.isPending}
      onChange={toggle.mutate}
    >
      Leave this folder out of Harbour
    </FolderToggle>
  )
}

/** Where a Drive folder is, what Harbour does with it, and the folders in it. */
export default function DriveFolderHeader({
  data,
  grid,
  wide,
  onOpen,
}: {
  data: DriveFolder
  grid: boolean
  wide: boolean
  onOpen: (id: string | null) => void
}) {
  // Someone else's, so not in Harbour's index.
  const shared = data.path[0]?.id === 'shared'
  const above = data.path[data.path.length - 2]?.id ?? null
  const { actions, sheets } = useDriveMenu(
    data.path.length && data.folder.id !== 'shared' ? { ...data.folder, is_folder: true, can: data.can } : null,
    { trashed: () => onOpen(above) },
  )
  return (
    <div className="mb-2 space-y-1">
      {data.reconnect && <DriveReconnect account={data.account} />}
      {data.path.length > 0 && (
        <nav className="flex flex-wrap items-center gap-1 px-2 pb-1 text-sm text-muted md:text-xs">
          <button onClick={() => onOpen(null)} className="rounded-lg px-1 py-1 hover:text-ink md:py-0">
            My Drive
          </button>
          {data.path.map((p, i) => (
            <span key={p.id} className="flex items-center gap-1">
              <ChevronRight size={12} className="text-faint" />
              <button
                onClick={() => onOpen(p.id)}
                className={clsx('rounded-lg px-1 py-1 md:py-0', i === data.path.length - 1 ? 'font-medium text-ink' : 'hover:text-ink')}
              >
                {p.name}
              </button>
            </span>
          ))}
          {actions.some(Boolean) && (
            <div className="ml-auto">
              <MoreMenu actions={actions} label="Folder actions" />
            </div>
          )}
        </nav>
      )}
      {sheets}
      {!shared && <LeaveOutToggle data={data} />}
      {!data.path.length && (
        <button
          onClick={() => onOpen('shared')}
          className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-[0.9375rem] hover:bg-panel active:bg-panel md:py-2 md:text-sm"
        >
          <Users size={16} className="shrink-0 text-accent" /> Shared with me
        </button>
      )}
      {!data.left_out && <TranscribeToggle data={data} />}
      {grid ? (
        <ul className={clsx('px-1 pt-1', wide ? WIDE_TILE_GRID : TILE_GRID)}>
          {data.folders.map((f) => (
            <li key={f.id}>
              <button
                onClick={() => onOpen(f.id)}
                className="flex w-full flex-col items-center gap-1.5 rounded-xl px-2 pt-4 pb-3 text-center hover:bg-panel active:bg-panel"
              >
                <Folder size={56} strokeWidth={1.25} className="fill-accent/15 text-accent" />
                <span className="line-clamp-2 w-full text-sm leading-snug font-medium">{f.name}</span>
                {f.count !== null && <span className="text-xs text-faint">{plural(f.count, 'item')}</span>}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <ul className="space-y-px">
          {data.folders.map((f) => (
            <li key={f.id}>
              <button
                onClick={() => onOpen(f.id)}
                className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-[0.9375rem] hover:bg-panel active:bg-panel md:py-2 md:text-sm"
              >
                <Folder size={16} className="shrink-0 fill-accent/15 text-accent" />
                <span className="truncate">{f.name}</span>
                <span className="ml-auto text-xs text-faint">{f.count}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
