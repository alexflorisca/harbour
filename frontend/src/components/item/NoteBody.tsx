import { useQueryClient } from '@tanstack/react-query'
import { Loader2, Mic, Paperclip, ScanLine } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type FileRef, type Item } from '../../api'
import { ask } from '../../lib/ask'
import { hitRegex } from '../../lib/format'
import { openInside } from '../../lib/openLink'
import { canScan, scanDocument } from '../../lib/scanner'
import ExtractedText from '../ExtractedText'
import NoteEditor from '../NoteEditor'
import Recorder from '../Recorder'
import { FileCard, RecordingCard } from './Attachments'
import { isMedia } from './media'
import { Collapsible } from './parts'
import { newEditor, noteSynced } from './useSaving'

/** Every note is the same: your own text, then whatever it holds (scanned pages, recordings, files), and ways to add more. */
export default function NoteBody({
  item,
  query,
  onChange,
}: {
  item: Item
  query: string
  onChange: (html: string, editor: number) => void
}) {
  const qc = useQueryClient()
  const [editor] = useState(newEditor)
  const fileInput = useRef<HTMLInputElement>(null)
  const [recording, setRecording] = useState(false)
  const [scanning, setScanning] = useState(false)
  const inlineIds = new Set([...item.body_html.matchAll(/\/api\/files\/([0-9a-f]+)\/content/g)].map((m) => m[1]))
  const attachments = item.files.filter((f) => f.role === 'original' && !inlineIds.has(f.id))
  const recordings = attachments.filter(isMedia)
  // Recordings show their own transcripts; the combined text is for everything else.
  const attachmentText = attachments.some((f) => !isMedia(f)) ? item.extracted_text.trim() : ''
  // A voice memo with nothing else in it is all transcript, so show it whole.
  const transcriptOpen = recordings.length === 1 && !item.body_text.trim()

  const reload = () => qc.invalidateQueries({ queryKey: ['item', item.id] })

  const attach = async (files: File[]) => {
    if (!files.length) return
    try {
      const added = await api.attach(item.id, files)
      if (!added.length)
        return void toast.success('Kept on this device', { description: 'It’s added to the note once Harbour can be reached.' })
    } catch (e) {
      toast.error('Couldn’t add it', { description: (e as Error).message })
      return
    }
    void reload()
    toast.success(files.length === 1 ? 'Added to this note' : `Added ${files.length} files to this note`)
  }

  const scan = async () => {
    setScanning(true)
    try {
      const file = await scanDocument()
      if (file) await attach([file])
    } catch (e) {
      toast.error('Couldn’t scan', { description: (e as Error).message })
    } finally {
      setScanning(false)
    }
  }

  const remove = async (f: FileRef) => {
    const what = isMedia(f) ? 'recording' : f.mime === 'application/pdf' || f.mime.startsWith('image/') ? 'page' : 'file'
    if (
      !(await ask({ title: `Remove this ${what}?`, body: `${f.filename} will be deleted from this note.`, action: 'Remove', danger: true }))
    )
      return
    try {
      await api.removeFile(f.id)
    } catch (e) {
      toast.error('Couldn’t remove it', { description: (e as Error).message })
      return
    }
    void reload()
  }

  const actionClass =
    'flex items-center gap-1.5 rounded-full border border-line px-3 py-2 text-sm text-muted transition hover:bg-raised hover:text-ink disabled:opacity-50 md:py-1 md:text-xs'

  return (
    <>
      <NoteEditor
        compact={attachments.length > 0}
        itemId={item.id}
        content={item.body_html}
        updatedAt={item.updated_at}
        version={item.body_version}
        onSynced={(version) => noteSynced(item.id, version)}
        onChange={(html) => onChange(html, editor)}
        onOpenItem={(id) => openInside(`/?item=${id}`, true)}
        onKeepPicture={async (url) => {
          const saved = await api.keepPicture(item.id, url)
          void reload()
          return saved.url
        }}
        onUploadImage={async (file) => {
          const [saved] = await api.attachNow(item.id, file)
          void reload()
          return saved.url
        }}
      />
      {attachments.length > 0 && (
        <ul className="mt-6 space-y-3">
          {attachments.map((f) => (
            <li key={f.id}>
              {isMedia(f) ? (
                <RecordingCard item={item} file={f} query={query} defaultOpen={transcriptOpen} onRemove={() => remove(f)} />
              ) : (
                <FileCard item={item} file={f} query={query} onRemove={() => remove(f)} />
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <button onClick={() => setRecording(true)} className={actionClass}>
          <Mic size={13} /> Record
        </button>
        {canScan && (
          <button onClick={scan} disabled={scanning} className={actionClass}>
            {scanning ? <Loader2 size={13} className="animate-spin" /> : <ScanLine size={13} />} Scan
          </button>
        )}
        <button onClick={() => fileInput.current?.click()} className={actionClass}>
          <Paperclip size={13} /> Attach
        </button>
        <input
          ref={fileInput}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            attach(Array.from(e.target.files ?? []))
            e.target.value = ''
          }}
        />
      </div>
      {attachmentText && (
        <Collapsible title="Text found in attachments" defaultOpen={!!hitRegex(query)?.test(attachmentText)}>
          <ExtractedText markdown={item.extracted_markdown} text={attachmentText} query={query} />
        </Collapsible>
      )}
      {recording && (
        <Recorder
          immersive
          hint="It will be added to this note and transcribed."
          onClose={() => setRecording(false)}
          onSave={(f) => attach([f])}
        />
      )}
    </>
  )
}
