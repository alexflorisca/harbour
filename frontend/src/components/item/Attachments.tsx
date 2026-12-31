// Files attached to a note: PDFs page by page, other files, and recordings with their transcripts.

import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Download, FileText, X, Mic } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, pageImageUrl, type FileRef, type Item } from '../../api'
import { useClockOnBlack } from '../../lib/clock'
import { bytes, Highlight, hitRegex } from '../../lib/format'
import { hasPdfViewer } from '../../lib/ios'
import { readable } from './media'
import { RemoveButton } from './parts'
import { useGiveBack } from '../../lib/giveBack'
import { useKeepFocus } from '../../lib/keepFocus'
import { useEscape } from '../../lib/useKeydown'

/** A PDF, opened at the first page the search words are on, with a link to each other page they are on. */
export function PdfView({
  fileId,
  url,
  name,
  query,
  frameClass = 'h-[75vh]',
}: {
  fileId: string
  url: string
  name: string
  query: string
  /** The frame's height, for viewers that fill a dialog. */
  frameClass?: string
}) {
  const hits = useQuery({
    queryKey: ['pdf-find', fileId, query],
    queryFn: () => api.pdfFind(fileId, query),
    enabled: !!query.trim(),
    staleTime: Infinity,
  })
  const pages = hits.data?.pages ?? []
  const [chosen, setChosen] = useState<number | null>(null)
  const page = chosen ?? pages[0] ?? null
  const viewer = hasPdfViewer
  // The browser's viewer only reads the page from the address when it loads, so a new page means a new frame.
  const frameSrc = `${url}#${page ? `page=${page}&` : ''}view=FitH${query ? `&search=${encodeURIComponent(query)}` : ''}`
  const go = (p: number) => {
    setChosen(p)
    if (!viewer) document.getElementById(`pdf-page-${fileId}-${p - 1}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  return (
    <>
      {pages.length > 0 && !(pages.length === 1 && pages[0] === 1) && (
        <div className="flex flex-wrap items-center gap-1 text-xs text-muted">
          <span className="mr-1">Found on {pages.length === 1 ? 'page' : 'pages'}</span>
          {pages.slice(0, 30).map((p) => (
            <button
              key={p}
              onClick={() => go(p)}
              className={clsx(
                'min-w-7 rounded-lg px-1.5 py-0.5 tabular-nums',
                p === page ? 'bg-accent-soft font-medium text-accent' : 'hover:bg-raised hover:text-ink',
              )}
            >
              {p}
            </button>
          ))}
          {pages.length > 30 && <span>and {pages.length - 30} more</span>}
        </div>
      )}
      {viewer ? (
        <iframe
          key={page ?? 0}
          title={name}
          src={frameSrc}
          className={clsx(frameClass, 'w-full rounded-xl border border-line bg-raised')}
        />
      ) : (
        <PdfPages
          fileId={fileId}
          name={name}
          firstHit={hits.isSuccess ? (pages[0] ?? null) : undefined}
          count={() => api.pageCount(fileId)}
          pageUrl={(page, width) => pageImageUrl(fileId, page, width)}
        />
      )}
    </>
  )
}

/** PDF pages as images, for browsers with no inline PDF viewer (phones). */
export function PdfPages<Pages extends { count: number }>({
  fileId,
  name,
  firstHit,
  count,
  pageUrl,
}: {
  fileId: string
  name: string
  firstHit?: number | null
  count: () => Promise<Pages>
  pageUrl: (page: number, width: number, pages: Pages) => string
}) {
  const pages = useQuery({ queryKey: ['pages', fileId], queryFn: count })
  useEffect(() => {
    if (pages.data && firstHit && firstHit > 1)
      document.getElementById(`pdf-page-${fileId}-${firstHit - 1}`)?.scrollIntoView({ block: 'start' })
  }, [pages.data, firstHit, fileId])
  const [zoomed, setZoomed] = useState<number | null>(null)
  const width = Math.min(2000, Math.round(Math.min(window.innerWidth, 768) * window.devicePixelRatio))
  if (pages.isError) return <p className="text-sm text-muted">Couldn’t show this file. {(pages.error as Error).message}</p>
  if (!pages.data) {
    return <div className="aspect-[1/1.414] w-full animate-pulse rounded-xl bg-raised" />
  }
  const read = pages.data
  return (
    <div className="space-y-3">
      {Array.from({ length: read.count }, (_, i) => (
        <button key={i} id={`pdf-page-${fileId}-${i}`} onClick={() => setZoomed(i)} className="block w-full scroll-mt-4">
          <img
            src={pageUrl(i, width, read)}
            alt={`${name}, page ${i + 1}`}
            loading="lazy"
            className="aspect-[1/1.414] w-full rounded-xl border border-line bg-white object-contain"
            onLoad={(e) => e.currentTarget.classList.remove('aspect-[1/1.414]')}
          />
        </button>
      ))}
      {zoomed !== null && (
        <PageZoom src={pageUrl(zoomed, 2000, read)} alt={`${name}, page ${zoomed + 1}`} onClose={() => setZoomed(null)} />
      )}
    </div>
  )
}

function PageZoom({ src, alt, onClose }: { src: string; alt: string; onClose: () => void }) {
  useClockOnBlack()
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useEscape(onClose)
  useGiveBack(panel)
  useKeepFocus(panel)
  return (
    <div
      ref={setPanel}
      role="dialog"
      aria-modal
      aria-label={alt}
      className="fixed inset-0 z-50 overflow-auto bg-black pt-[env(safe-area-inset-top)]"
    >
      <button
        onClick={onClose}
        aria-label="Close"
        className="fixed top-[calc(0.75rem+env(safe-area-inset-top))] right-[calc(0.75rem+env(safe-area-inset-right))] z-10 grid size-10 place-items-center rounded-full bg-black/60 text-white"
      >
        <X size={20} />
      </button>
      <img src={src} alt={alt} className="w-[250%] max-w-none md:w-full" />
    </div>
  )
}

/** A file in a note: scanned pages and pictures are shown in place, anything else as a card to open. */
export function FileCard({ item, file, query, onRemove }: { item: Item; file: FileRef; query: string; onRemove: () => void }) {
  const viewable = readable(item, file)
  const isPdf = viewable.mime === 'application/pdf'
  const isImage = file.mime.startsWith('image/')
  return (
    <div className="space-y-2">
      {isPdf && <PdfView fileId={viewable.id} url={viewable.url} name={file.filename} query={query} />}
      {isImage && <img src={file.url} alt={file.filename} className="w-full rounded-xl border border-line" />}
      <div className="group relative flex items-center gap-3 rounded-xl border border-line p-2.5 pr-11 text-sm">
        <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-raised text-faint">
          <FileText size={16} />
        </div>
        <a href={file.url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 hover:underline">
          <div className="truncate font-medium">{file.filename}</div>
          <div className="text-xs text-faint">
            {file.processed === false ? 'Reading the text…' : bytes(file.size)}
            {viewable !== file && ' · text made searchable'}
          </div>
        </a>
        <a
          href={`${viewable.url}?download=true`}
          title="Download"
          aria-label="Download"
          className="shrink-0 rounded-lg p-2 text-faint hover:bg-raised hover:text-ink md:p-1.5"
        >
          <Download size={14} />
        </a>
        <RemoveButton onClick={onRemove} />
      </div>
    </div>
  )
}

/** A recording's transcript: its own once read; while it's being read, what the item has heard so far. */
function transcriptOf(item: Item, file: FileRef) {
  // What was said in a meeting, or in a recording from the phone, is the note itself.
  if (item.source === 'meeting' && file.processed !== false) return { text: '', live: false, inNote: true }
  if (item.source === 'recorder' && file.processed !== false && !file.text)
    return { text: '', live: false, inNote: !!item.body_text.trim() }
  if (file.processed !== false) return { text: file.text ?? '', live: false }
  const live = item.status === 'processing'
  // What's been heard so far is written to the note's text, which is only this recording's when it's the only file.
  const only = item.files.filter((f) => f.role === 'original').length === 1
  return { text: live && only ? item.extracted_text : '', live }
}

/** A recording in a note: its player, with the transcript under it. */
export function RecordingCard({
  item,
  file,
  query,
  defaultOpen,
  onRemove,
}: {
  item: Item
  file: FileRef
  query: string
  defaultOpen: boolean
  onRemove: () => void
}) {
  const { text, live, inNote } = transcriptOf(item, file)
  const long = text.length > 180
  const [open, setOpen] = useState(() => defaultOpen || !!hitRegex(query)?.test(text))
  return (
    <div className="group relative rounded-lg border border-line p-3">
      <div className="mb-2 flex items-center gap-2 pr-8 text-sm">
        <Mic size={14} className="shrink-0 text-faint" />
        <span className="truncate font-medium">{file.filename}</span>
        <span className="shrink-0 text-xs text-faint">{bytes(file.size)}</span>
      </div>
      <div className="absolute top-2 right-0">
        <RemoveButton onClick={onRemove} />
      </div>
      <audio controls preload="metadata" src={file.url} className="w-full" />
      {text ? (
        <div className="mt-2 text-sm leading-relaxed text-muted">
          <p className={clsx(long && !open && 'line-clamp-2')}>
            <Highlight text={text} query={query} phones />
          </p>
          {long && (
            <button onClick={() => setOpen(!open)} className="tap mt-0.5 text-xs text-faint hover:text-ink">
              {open ? 'Show less' : 'Show more'}
            </button>
          )}
        </div>
      ) : (
        <p className="mt-2 text-xs text-faint">
          {inNote
            ? 'What was said is written out in the note.'
            : live || file.processed === false
              ? 'Transcribing…'
              : 'No speech in this recording.'}
        </p>
      )}
    </div>
  )
}
