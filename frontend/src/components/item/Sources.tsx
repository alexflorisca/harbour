// The body of an item that came from Gmail or Google Drive.

import { AlertCircle, ChevronDown, ChevronRight, Download, FileText, Loader2, Paperclip, Mail } from 'lucide-react'
import { useState } from 'react'
import { driveContentUrl, emailAttachmentUrl, type DriveInfo, type EmailRef, type Item } from '../../api'
import { googleFileUrl } from '../../lib/driveLinks'
import { openLink } from '../../lib/openLink'
import { bytes, hitRegex } from '../../lib/format'
import { OpenInGoogle } from '../drive/FileOverlay'
import { DrivePreview, shownAs } from '../drive/Preview'
import ExtractedText from '../ExtractedText'
import { LinkedText } from '../LinkedText'
import { Collapsible, Banner } from './parts'

export function EmailBody({ item, email, query }: { item: Item; email: EmailRef; query: string }) {
  const text = item.extracted_text ?? ''
  const split = email.body_chars != null && email.body_chars < text.length ? email.body_chars : text.length
  const body = text.slice(0, split)
  const fromFiles = text.slice(split).trim()
  // Opened already when the search only matches inside an attachment, so the match is on screen.
  const hits = (t: string) => !!hitRegex(query)?.test(t)
  const [showFiles, setShowFiles] = useState(() => !hits(body) && hits(fromFiles))
  return (
    <div className="space-y-4">
      <button onClick={() => openLink(email.link)} className="btn-outline">
        <Mail size={15} /> View email
      </button>
      {email.message_id && !!email.attachments?.length && (
        <ul className="space-y-1.5">
          {email.attachments.map((a) => (
            <li key={a.part_id}>
              <a
                href={emailAttachmentUrl(email.message_id!, a.part_id)}
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-3 rounded-xl border border-line p-2.5 text-sm hover:bg-raised"
              >
                <Paperclip size={15} className="shrink-0 text-faint" />
                <span className="min-w-0 flex-1 truncate font-medium">{a.filename}</span>
                <span className="shrink-0 text-xs text-faint">
                  {bytes(a.size)}
                  {a.status === 'pending'
                    ? ' · reading…'
                    : a.status === 'failed'
                      ? ' · couldn’t read'
                      : a.status === 'done'
                        ? ' · searchable'
                        : ''}
                </span>
              </a>
            </li>
          ))}
        </ul>
      )}
      <LinkedText text={email.body ?? body} query={query} />
      {fromFiles && (
        <div>
          <button onClick={() => setShowFiles((v) => !v)} className="flex items-center gap-1 text-sm text-muted hover:text-ink">
            {showFiles ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            Text from attachments
          </button>
          {showFiles && (
            <div className="mt-2 border-l-2 border-line pl-3">
              <ExtractedText markdown="" text={fromFiles} query={query} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/** A file that lives in Google Drive: previewed by streaming it through Harbour, never stored locally. */
export function DriveBody({ item, drive, query }: { item: Item; drive: DriveInfo; query: string }) {
  const preview = !!shownAs(drive)
  const media = /^(video|audio)\//.test(drive.mime)
  const folder = drive.path.map((p) => p.name).join(' / ') || 'My Drive'

  return (
    <div className="space-y-4">
      <DrivePreview file={drive} query={query} />

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line p-3 text-sm">
        <div className="grid size-10 shrink-0 place-items-center rounded-lg bg-raised text-faint">
          <FileText size={18} />
        </div>
        <div className="min-w-0 flex-1 basis-40">
          <div className="truncate font-medium">{drive.name}</div>
          <div className="truncate text-xs text-faint">
            {drive.size ? `${bytes(drive.size)} · ` : ''}
            {folder}
          </div>
        </div>
        <div className="ml-auto flex shrink-0 gap-1.5">
          {!drive.native && (
            <a href={driveContentUrl(drive.id, true)} className="btn-outline btn-small flex">
              <Download size={13} /> Download
            </a>
          )}
          <OpenInGoogle file={drive} />
        </div>
      </div>

      {drive.text_state === 'pending' && (
        <Banner icon={<Loader2 size={15} className="animate-spin" />}>
          {media
            ? 'Waiting to be transcribed. Recordings take a while and go after everything else.'
            : 'Reading the text in this file. It waits behind anything you add yourself.'}
        </Banner>
      )}
      {drive.text_state === 'failed' && (
        <Banner icon={<AlertCircle size={15} />} tone="error">
          Couldn’t read the text in this file. It’s still found by its name.
        </Banner>
      )}
      {drive.text_state === 'none' && (
        <p className="text-xs text-faint">
          {media
            ? 'Only the name is searchable. To search what’s said, turn on transcription for its folder in the Google Drive browser.'
            : 'Only the name of this kind of file is searchable.'}
        </p>
      )}
      {item.extracted_text && (
        <Collapsible title={media ? 'Transcript' : 'Extracted text'} defaultOpen={media || (!preview && !googleFileUrl(drive))}>
          <ExtractedText markdown={item.extracted_markdown} text={item.extracted_text} query={query} />
        </Collapsible>
      )}
    </div>
  )
}
