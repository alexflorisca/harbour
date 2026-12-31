import { useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, driveContentUrl, drivePageUrl, drivePdfUrl } from '../../api'
import { useKeysBack } from '../../lib/frameKeys'
import { hasPdfViewer } from '../../lib/ios'
import { PhoneLinks } from '../TextLinks'
import { PdfPages } from '../item/Attachments'

export type Shown = 'pdf' | 'image' | 'video' | 'audio' | 'text' | null

const DRAWING = 'application/vnd.google-apps.drawing'
const OFFICE =
  /^(application\/(msword|rtf|vnd\.ms-(excel|powerpoint)|vnd\.openxmlformats-officedocument\..+|vnd\.oasis\.opendocument\..+)|text\/rtf)$/
const TEXT = /^(text\/|application\/(json|xml|javascript|x-yaml|x-sh)$)/
/** Longer text is downloaded rather than shown. */
const TEXT_LIMIT = 1024 * 1024

/** How a file can be shown here; null for a kind that can only be downloaded, or that Google shows itself. */
export function shownAs({ mime, size }: { mime: string; size?: number | null }): Shown {
  if (mime === 'application/pdf' || mime === DRAWING || OFFICE.test(mime)) return 'pdf'
  if (TEXT.test(mime)) return (size ?? 0) <= TEXT_LIMIT ? 'text' : null
  const kind = mime.split('/')[0]
  return kind === 'image' || kind === 'video' || kind === 'audio' ? kind : null
}

/** A file in Drive, streamed through Harbour and never stored in the library. */
export function DrivePreview({
  file,
  query = '',
}: {
  file: { id: string; name: string; mime: string; size?: number | null }
  query?: string
}) {
  const { id, name, mime } = file
  const frame = useRef<HTMLIFrameElement>(null)
  useKeysBack(frame)
  const url = driveContentUrl(id)
  switch (shownAs(file)) {
    case 'pdf': {
      if (!hasPdfViewer) {
        return (
          <PdfPages
            fileId={id}
            name={name}
            count={() => api.drivePageCount(id)}
            pageUrl={(page, width, { version }) => drivePageUrl(id, version, page, width)}
          />
        )
      }
      const src = OFFICE.test(mime) ? drivePdfUrl(id) : url
      return (
        <iframe
          ref={frame}
          title={name}
          src={`${src}#view=FitH${query ? `&search=${encodeURIComponent(query)}` : ''}`}
          className="h-[75vh] w-full rounded-xl border border-line bg-raised"
        />
      )
    }
    case 'image':
      return <img src={url} alt={name} className="w-full rounded-xl border border-line" />
    case 'video':
      return <video controls preload="metadata" src={url} className="max-h-[75vh] w-full rounded-xl bg-black" />
    case 'audio':
      return <audio controls preload="metadata" src={url} className="w-full" />
    case 'text':
      return <TextFile id={id} />
    default:
      return null
  }
}

function TextFile({ id }: { id: string }) {
  const text = useQuery({ queryKey: ['drive-text', id], queryFn: () => api.driveText(id) })
  if (text.isError) return <p className="text-sm text-muted">Couldn’t show this file. {(text.error as Error).message}</p>
  if (text.data === undefined) return <div className="h-40 animate-pulse rounded-xl bg-raised" />
  return (
    <pre className="rounded-xl border border-line p-4 text-sm leading-relaxed break-words whitespace-pre-wrap">
      <PhoneLinks text={text.data} />
    </pre>
  )
}
