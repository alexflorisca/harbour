import { useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Paperclip, Pencil } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import Card from '@/components/Card'
import { PhoneLinks } from '@/components/TextLinks'
import { ask } from '@/lib/ask'
import { plural } from '@/lib/format'
import { clearDraft, getDraft, keepDraft } from '@/lib/drafts'
import { showError } from '@/lib/showError'
import { addEntry, changeEntry, deleteEntry, fileUrl, type Entry, type EntryFile } from './api'
import { DayButton } from './DayButton'

const draftOf = (e: Entry) => `journal:${e.id}`

/** An entry, changed where it stands. */
export function EntryCard({ entry: e, today }: { entry: Entry; today: string }) {
  // Changes not saved when the journal was hidden are still there when it's shown again.
  const [editing, setEditing] = useState(() => !!getDraft(draftOf(e)))
  return (
    <div data-entry={e.id}>
      <Card>
        {editing ? (
          <EditEntry entry={e} today={today} onDone={() => setEditing(false)} onFailed={() => setEditing(true)} />
        ) : (
          <ReadEntry entry={e} onEdit={() => setEditing(true)} />
        )}
      </Card>
    </div>
  )
}

function ReadEntry({ entry: e, onEdit }: { entry: Entry; onEdit: () => void }) {
  const [whole, setWhole] = useState(false)
  const [long, setLong] = useState(false)
  const words = useRef<HTMLParagraphElement>(null)
  useLayoutEffect(() => {
    const el = words.current
    if (el && !whole) setLong(el.scrollHeight > el.clientHeight + 4)
  }, [e.text, whole])
  return (
    <div className="group relative">
      <p ref={words} className={clsx('pr-8 text-[0.9375rem] leading-[1.7] break-words whitespace-pre-wrap', !whole && 'line-clamp-12')}>
        <WithLinks text={e.text} />
      </p>
      {long && (
        <button onClick={() => setWhole(!whole)} className="mt-1 text-sm font-medium text-accent">
          {whole ? 'Show less' : 'Read on'}
        </button>
      )}
      {!!e.files?.length && <Files files={e.files} />}
      <button
        onClick={onEdit}
        aria-label="Edit entry"
        title="Edit entry"
        className="press tap absolute -top-1 -right-2 grid size-8 place-items-center rounded-full text-faint transition hover:bg-raised hover:text-ink on-hover"
      >
        <Pencil size={14} />
      </button>
    </div>
  )
}

/** Pictures as they are, anything else by name. */
function Files({ files }: { files: EntryFile[] }) {
  const pictures = files.filter((f) => f.mime.startsWith('image/'))
  const others = files.filter((f) => !f.mime.startsWith('image/'))
  return (
    <div className="mt-3 space-y-2">
      {pictures.map((f) => (
        <a key={f.id} href={fileUrl(f)} target="_blank" rel="noreferrer" className="block">
          <img src={fileUrl(f)} alt={f.filename} loading="lazy" className="max-h-96 max-w-full rounded-xl" />
        </a>
      ))}
      {others.map((f) => (
        <a
          key={f.id}
          href={fileUrl(f)}
          target="_blank"
          rel="noreferrer"
          className="flex w-fit max-w-full items-center gap-1.5 rounded-lg bg-raised px-2.5 py-1.5 text-sm text-muted hover:text-ink"
        >
          <Paperclip size={14} className="shrink-0" />
          <span className="truncate">{f.filename}</span>
        </a>
      ))}
    </div>
  )
}

const ADDRESS = /(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/

/** Text with its web addresses and phone numbers made links. */
function WithLinks({ text }: { text: string }) {
  return text.split(ADDRESS).map((part, i) =>
    i % 2 ? (
      <a
        key={i}
        href={part}
        target="_blank"
        rel="noreferrer"
        className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
      >
        {part}
      </a>
    ) : (
      <PhoneLinks key={i} text={part} />
    ),
  )
}

function EditEntry({ entry: e, today, onDone, onFailed }: { entry: Entry; today: string; onDone: () => void; onFailed: () => void }) {
  const qc = useQueryClient()
  const [draft] = useState(() => getDraft(draftOf(e)))
  const [text, setText] = useState(draft?.html ?? e.text)
  // What the edit began from, which may have been changed elsewhere since.
  const [was] = useState(draft?.version ?? e.text)
  const [day, setDay] = useState(e.day)

  const close = () => {
    clearDraft(draftOf(e))
    onDone()
  }
  // One with files can do without words.
  const enough = !!text.trim() || !!e.files?.length
  const save = () => {
    if (!enough) return
    close()
    if (text.trim() !== e.text || day !== e.day)
      changeEntry(qc, e.id, { text: text.trim(), day }, was).catch((err) => {
        // Back to editing, with what was written.
        keepDraft(draftOf(e), text, was)
        onFailed()
        showError(err)
      })
  }
  const files = e.files ?? []
  const remove = async () => {
    // Undo would send the words back, but not these.
    const sure =
      !files.length ||
      (await ask({
        title: `Delete this entry and its ${plural(files.length, 'file')}?`,
        body: 'This can’t be undone.',
        action: 'Delete',
        danger: true,
      }))
    if (!sure) return
    close()
    deleteEntry(qc, e.id).then(
      () =>
        files.length
          ? toast('Entry deleted')
          : toast('Entry deleted', { action: { label: 'Undo', onClick: () => void addEntry(qc, e).catch(showError) } }),
      showError,
    )
  }

  return (
    <form
      onSubmit={(ev) => {
        ev.preventDefault()
        save()
      }}
      onKeyDown={(ev) => {
        if (ev.key === 'Escape') (ev.preventDefault(), close())
        if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) save()
      }}
    >
      <textarea
        autoFocus
        value={text}
        onFocus={(ev) => ev.target.setSelectionRange(ev.target.value.length, ev.target.value.length)}
        onChange={(ev) => {
          setText(ev.target.value)
          keepDraft(draftOf(e), ev.target.value, was)
        }}
        maxLength={100_000}
        aria-label="Journal entry"
        className="field-sizing-content block max-h-[60vh] w-full resize-none bg-transparent text-[0.9375rem] leading-[1.7] outline-none"
      />
      <div className="mt-2 flex items-center gap-1">
        <DayButton day={day} today={today} onPick={setDay} />
        <span className="flex-1" />
        <button type="button" onClick={remove} className="btn-text">
          Delete
        </button>
        <button type="button" onClick={close} className="btn-text">
          Cancel
        </button>
        <button type="submit" disabled={!enough} className="btn-primary">
          Save
        </button>
      </div>
    </form>
  )
}
