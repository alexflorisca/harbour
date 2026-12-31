import { useQuery } from '@tanstack/react-query'
import { FileSpreadsheet, FileText, Film, Image, Music, Presentation, type LucideIcon } from 'lucide-react'
import { api, type DriveListed } from '../../api'
import { driveFileUrl, googleFileUrl } from '../../lib/driveLinks'
import { friendlyDate } from '../../lib/format'
import { openLink } from '../../lib/openLink'

function iconFor(mime: string): LucideIcon {
  if (/spreadsheet|excel|csv/.test(mime)) return FileSpreadsheet
  if (/presentation|powerpoint/.test(mime)) return Presentation
  if (mime.startsWith('image/')) return Image
  if (mime.startsWith('video/')) return Film
  if (mime.startsWith('audio/')) return Music
  return FileText
}

/** Files that are someone else's, which Harbour shows but doesn't keep. */
export function SharedFiles({ files }: { files: DriveListed[] }) {
  return (
    <ul className="space-y-px">
      {files.map((f) => {
        const Icon = iconFor(f.mime)
        return (
          <li key={f.id}>
            <button
              onClick={() => openLink(googleFileUrl(f) ?? driveFileUrl(f.id))}
              className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-panel active:bg-panel md:py-2"
            >
              <Icon size={16} className="shrink-0 text-faint" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[0.9375rem] md:text-sm">{f.name}</span>
                <span className="block truncate text-xs text-faint">
                  {[f.owner, f.modified_time && friendlyDate(f.modified_time)].filter(Boolean).join(' · ')}
                </span>
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

/** What a search of Drive finds among files other people shared, under one's own. */
export function SharedMatches({ q }: { q: string }) {
  const found = useQuery({
    queryKey: ['drive-find', q],
    queryFn: ({ signal }) => api.driveFind(q, signal),
    enabled: q.trim().length > 2,
    staleTime: 60_000,
  })
  if (!found.data?.length) return null
  return (
    <section className="mt-4">
      <h2 className="group-label px-3 pb-1">Shared with you</h2>
      <SharedFiles files={found.data} />
    </section>
  )
}
