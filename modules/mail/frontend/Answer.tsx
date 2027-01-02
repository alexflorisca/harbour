import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Forward, Loader2, Paperclip, Reply, Send, X } from 'lucide-react'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { toast } from 'sonner'
import { smartDate } from '@/lib/format'
import { api, type Message } from './api'
import { line, settle } from './addresses'
import { NudgeNote, NudgePicker } from './NudgePicker'
import { nudgeGone } from './sending'
import { halfWritten } from './halfWritten'
import { fileSize } from './size'
import { Recipients, type Lines } from './Recipients'

/** Replying to one message, or sending it on, written right under it with a line saying which one it is. */
export default function Answer({
  thread,
  message: m,
  kind,
  words,
  onDone,
}: {
  thread: string
  message: Message
  kind: 'reply' | 'forward'
  /** What is written so far, kept by the reader so it isn't lost when the reply moves to another message. */
  words: RefObject<string>
  onDone: () => void
}) {
  const qc = useQueryClient()
  const box = useRef<HTMLDivElement>(null)
  const forward = kind === 'forward'
  const [before] = useState(() => {
    const half = halfWritten.get(thread)
    return half?.id === m.id && half.kind === kind ? half : undefined
  })
  const [text, setText] = useState(() => words.current)
  const write = (now: string) => {
    words.current = now
    setText(now)
  }
  const [lines, setLines] = useState<Lines>(before?.lines ?? { to: line(forward ? [] : m.answer.to), cc: line(), bcc: line() })
  const [files, setFiles] = useState<File[]>(before?.files ?? [])
  const [nudge, setNudge] = useState<string | null>(before?.nudge ?? null)
  useEffect(() => {
    if (text.trim() || files.length) halfWritten.set(thread, { id: m.id, kind, text, lines, files, nudge })
    else halfWritten.delete(thread)
  }, [thread, m.id, kind, text, lines, files, nudge])
  const picker = useRef<HTMLInputElement>(null)
  const others = forward ? [] : m.answer.others
  const isOther = (address: string) => others.some((o) => o.address === address)
  const everyone = others.length > 0 && others.every((o) => lines.cc.people.some((p) => p.address === o.address))

  useEffect(() => {
    box.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [])

  const send = useMutation({
    mutationFn: (l: Lines) => {
      const who = { to: l.to.people, cc: l.cc.people, bcc: l.bcc.people }
      const body = { message: m.id, text: text.trim(), ...who, nudge_at: nudge }
      return forward ? api.forward(thread, body, files) : api.reply(thread, body, files)
    },
    onSuccess: ({ to }) => {
      toast(`${forward ? 'Forwarded' : 'Sent'} to ${to}`)
      halfWritten.delete(thread)
      write('')
      onDone()
      qc.invalidateQueries({ queryKey: ['mail'] })
    },
    onError: (e) => toast.error(`Not sent. ${(e as Error).message}`),
  })
  const ready = forward || !!text.trim()
  const go = () => {
    if (!ready || send.isPending || nudgeGone(nudge)) return
    const l = { to: settle(lines.to), cc: settle(lines.cc), bcc: settle(lines.bcc) }
    setLines(l)
    const unfinished = [l.to, l.cc, l.bcc].find((x) => x.draft.trim())
    if (unfinished) return void toast.error(`“${unfinished.draft.trim()}” isn’t an email address`)
    if (!l.to.people.length && !l.cc.people.length && !l.bcc.people.length) return void toast.error('Add someone to send it to')
    send.mutate(l)
  }
  const who = m.mine ? 'your own email' : m.from
  const Icon = forward ? Forward : Reply

  return (
    <div
      ref={box}
      role="group"
      aria-label={`${forward ? 'Forwarding' : 'Replying to'} ${who}`}
      onKeyDown={(e) => {
        if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
          e.preventDefault()
          go()
        }
      }}
      className="mt-3 animate-enter scroll-my-3 rounded-2xl bg-bg p-3 ring-1 ring-line/60"
    >
      <div className="rounded-xl bg-accent-soft px-3 py-2 text-sm">
        <p className="flex items-center gap-1.5 text-accent">
          <Icon size={14} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate font-medium">
            {forward ? 'Forwarding' : 'Replying to'} {who}
            {forward && !m.mine && '’s email'}
          </span>
          <time dateTime={m.at} className="shrink-0 text-xs">
            {smartDate(m.at)}
          </time>
        </p>
        {m.text && <p className="mt-0.5 line-clamp-2 text-xs text-muted">{m.text.slice(0, 300)}</p>}
        {forward && m.files.length > 0 && (
          <p className="mt-1 flex items-center gap-1 text-xs text-muted">
            <Paperclip size={12} className="shrink-0" />
            <span className="truncate">With {m.files.map((f) => f.name).join(', ')}</span>
          </p>
        )}
      </div>
      <div className="mt-1">
        <Recipients lines={lines} onChange={setLines} autoFocus={forward} />
      </div>
      <textarea
        autoFocus={!forward}
        value={text}
        onChange={(e) => write(e.target.value)}
        rows={5}
        placeholder={forward ? 'Add a note, if you like' : 'Write a reply'}
        aria-label={forward ? 'Note' : 'Reply'}
        className="mt-2 field-sizing-content max-h-[60vh] min-h-32 w-full resize-none bg-transparent text-base outline-none md:text-[0.9375rem]"
      />
      {files.length > 0 && (
        <ul aria-label="Files to send" className="flex flex-wrap gap-1.5 pb-2">
          {files.map((f, i) => (
            <li key={i} className="inline-flex max-w-full items-center gap-1 rounded-full bg-raised py-1 pr-1 pl-2.5 text-xs">
              <Paperclip size={12} className="shrink-0" /> <span className="truncate">{f.name}</span>
              <span className="shrink-0 text-faint">{fileSize(f.size)}</span>
              <button
                onClick={() => setFiles(files.filter((_, at) => at !== i))}
                aria-label={`Remove ${f.name}`}
                className="press tap relative grid size-5 shrink-0 place-items-center rounded-full text-faint hover:text-ink"
              >
                <X size={12} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {nudge && <NudgeNote at={nudge} onClear={() => setNudge(null)} />}
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <button
          onClick={() => picker.current?.click()}
          aria-label="Attach files"
          title="Attach files"
          className="press -ml-1 grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink"
        >
          <Paperclip size={16} />
        </button>
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          aria-label="Files to attach"
          onChange={(e) => {
            setFiles([...files, ...(e.target.files ?? [])])
            e.target.value = ''
          }}
        />
        <span className="-ml-2 flex">
          <NudgePicker at={nudge} onChange={setNudge} />
        </span>
        {others.length > 0 && (
          <label className="flex items-center gap-1.5 text-xs text-muted">
            <input
              type="checkbox"
              checked={everyone}
              onChange={(e) => {
                const on = e.target.checked
                setLines((l) => {
                  const rest = l.cc.people.filter((p) => !isOther(p.address))
                  return { ...l, cc: { ...l.cc, people: on ? [...others, ...rest] : rest } }
                })
              }}
              className="size-3.5"
            />{' '}
            Reply to everyone
          </label>
        )}
        <button
          onClick={() => {
            halfWritten.delete(thread)
            onDone()
          }}
          className="btn-text ml-auto"
        >
          Cancel
        </button>
        <button onClick={go} disabled={!ready || send.isPending} className="btn-primary">
          {send.isPending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} {forward ? 'Forward' : 'Send'}
        </button>
      </div>
    </div>
  )
}
