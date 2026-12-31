import { useQuery, useQueryClient } from '@tanstack/react-query'
import Placeholder from '@tiptap/extension-placeholder'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { Loader2, Paperclip, Send, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import Choose from '@/components/Choose'
import { PlaceholderRows } from '@/components/Placeholder'
import { keys } from '@/lib/keys'
import { api, type Draft, type Person } from './api'
import { line, settle } from './addresses'
import { Recipients } from './Recipients'
import { discard, DRAFTS, followSending, nudgeGone } from './sending'
import { fileSize } from './size'
import { useDraft } from './useDraft'
import { showError } from '@/lib/showError'
import { plural } from '@/lib/format'
import { Formatting, Tool } from './Formatting'
import { NudgeNote, NudgePicker } from './NudgePicker'
import { Window } from './Window'

interface Props {
  /** The draft to carry on with, or null for a new email. */
  draftId: string | null
  /** What a new email starts with, such as who it's to. */
  start?: { to: Person[]; cc?: Person[]; bcc?: Person[]; subject?: string; text?: string }
  /** The account shown on the page, which a new email is sent from. */
  account: string | null
  onClose: () => void
}

/**
 * A new email, in a window at the bottom right that leaves the inbox usable beside it, as Gmail does: it folds to
 * its title bar and opens out to a bigger one. On phones it has the whole screen.
 */
export default function Compose({ draftId, ...rest }: Props) {
  // Read once: what is typed here is newer than anything the server sends back.
  const draft = useQuery({ queryKey: ['mail-draft', draftId], queryFn: () => api.draft(draftId!), enabled: !!draftId, gcTime: 0, staleTime: Infinity })
  if (draftId && !draft.data)
    return (
      <Window title="Draft" onClose={rest.onClose}>
        <div className="p-4">
          {draft.isError ? <p className="text-sm text-muted">Couldn’t open this draft. {(draft.error as Error).message}</p> : <PlaceholderRows rows={2} lines={2} />}
        </div>
      </Window>
    )
  return <Composer draft={draft.data ?? null} {...rest} />
}

/** Plain text as the editor's paragraphs. */
const paragraphs = (text: string) =>
  text
    .split(/\r?\n/)
    .map((l) => `<p>${l.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</p>`)
    .join('')

function Composer({ draft, start, account, onClose }: Omit<Props, 'draftId'> & { draft: Draft | null }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { isBlank, writing, change, state, files, changeFiles, saved, finish, retry, latest } = useDraft(
    draft
      ? { account: draft.account, lines: { to: line(draft.to), cc: line(draft.cc), bcc: line(draft.bcc) }, subject: draft.subject, html: draft.html, nudge: draft.nudge_at }
      : {
          account,
          lines: { to: line(start?.to), cc: line(start?.cc), bcc: line(start?.bcc) },
          subject: start?.subject ?? '',
          html: start?.text ? paragraphs(start.text) : '',
          nudge: null,
        },
    draft,
  )
  const senders = useQuery({ queryKey: DRAFTS, queryFn: api.drafts }).data?.senders ?? []
  const [uploading, setUploading] = useState<{ key: number; name: string }[]>([])
  const [sending, setSending] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const uploads = useRef(0)

  const attach = async (chosen: File[]) => {
    for (const file of chosen) {
      const key = ++uploads.current
      setUploading((u) => [...u, { key, name: file.name }])
      try {
        const added = await api.attachToDraft(await saved(), file)
        changeFiles((f) => [...f, added])
      } catch (e) {
        toast.error(`Couldn’t attach ${file.name}`, { description: (e as Error).message })
      }
      setUploading((u) => u.filter((x) => x.key !== key))
    }
  }
  const attachRef = useRef(attach)
  useEffect(() => {
    attachRef.current = attach
  })
  const detach = async (id: string) => {
    try {
      await api.detachFromDraft(await saved(), id)
      changeFiles((f) => f.filter((x) => x.id !== id))
    } catch (e) {
      showError(e)
    }
  }

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ link: { openOnClick: false, autolink: true }, heading: false, codeBlock: false, code: false, horizontalRule: false }),
      Placeholder.configure({ placeholder: 'Write your email' }),
    ],
    content: writing.html,
    autofocus: draft ? 'end' : false,
    editorProps: {
      attributes: { 'aria-label': 'Message', role: 'textbox', 'aria-multiline': 'true' },
      // Files pasted in are attached. Dropped ones are caught by the window.
      handlePaste: (_view, e) => {
        const pasted = [...(e.clipboardData?.files ?? [])]
        if (!pasted.length || e.clipboardData?.getData('text/html')) return false
        void attachRef.current(pasted)
        return true
      },
      handleDrop: (_view, e) => !!e.dataTransfer?.files.length,
      // Send, rather than a line break.
      handleKeyDown: (_view, e) => (e.metaKey || e.ctrlKey) && e.key === 'Enter',
    },
    onUpdate: ({ editor }) => change((w) => ({ ...w, html: editor.isEmpty ? '' : editor.getHTML() })),
  })

  const send = async () => {
    if (sending) return
    if (uploading.length) return void toast.error('Wait for the files to finish uploading')
    const { lines } = latest.current
    const l = { to: settle(lines.to), cc: settle(lines.cc), bcc: settle(lines.bcc) }
    const unfinished = [l.to, l.cc, l.bcc].find((x) => x.draft.trim())
    if (unfinished) return void toast.error(`“${unfinished.draft.trim()}” isn’t an email address`)
    const people = [...l.to.people, ...l.cc.people, ...l.bcc.people]
    if (!people.length) return void toast.error('Add someone to send it to')
    if (nudgeGone(latest.current.nudge)) return
    setSending(true)
    try {
      const id = await saved()
      await api.sendDraft(id)
      finish()
      const name = people[0].name || people[0].address
      const others = people.length - 1
      void followSending(qc, id, others ? `${name} and ${plural(others, 'other')}` : name, (d) => navigate(`/email?compose=${d}`))
      onClose()
    } catch (e) {
      toast.error(`Not sent. ${(e as Error).message}`)
      setSending(false)
    }
  }
  const drop = async () => {
    if (isBlank()) return onClose()
    try {
      const id = await saved()
      finish()
      onClose()
      await discard(qc, id)
    } catch (e) {
      showError(e)
    }
  }

  const sendButton = (
    <button
      onClick={send}
      disabled={sending}
      title={keys('Send (⌘↵)')}
      className="btn-primary shrink-0"
    >
      {sending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} Send
    </button>
  )
  return (
    <Window
      title={writing.subject.trim() || 'New email'}
      onClose={onClose}
      onSend={send}
      onFiles={attach}
      phoneAction={sendButton}
      status={
        state === 'failed' ? (
          <button onClick={retry} className="text-danger">
            Not saved. Try again
          </button>
        ) : state === 'idle' ? null : state === 'saving' ? (
          'Saving'
        ) : (
          'Saved'
        )
      }
    >
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4">
        {draft?.status === 'failed' && <p className="mt-2 rounded-xl bg-raised px-3 py-2 text-sm text-danger">Not sent. {draft.error}</p>}
        {senders.length > 1 && (
          <div className="flex items-center gap-2 border-b border-line/60 py-1.5 text-sm">
            <span className="shrink-0 text-muted">From</span>
            <Choose
              label="From"
              value={writing.account ?? 'main'}
              options={senders.map((s) => ({ value: s.id, label: s.label ? `${s.label} (${s.address})` : s.address }))}
              onChange={(account) => change((w) => ({ ...w, account }))}
              className="flex h-7 min-w-0 flex-1 items-center gap-2 text-left text-base md:text-sm"
            />
          </div>
        )}
        <Recipients lines={writing.lines} onChange={(f) => change((w) => ({ ...w, lines: f(w.lines) }))} autoFocus={!draft && !start?.to.length} />
        <input
          value={writing.subject}
          onChange={(e) => change((w) => ({ ...w, subject: e.target.value }))}
          onKeyDown={(e) => {
            if (e.key !== 'Enter' || e.metaKey || e.ctrlKey || e.nativeEvent.isComposing) return
            e.preventDefault()
            // At once, unlike the focus command, so the next letter typed isn't left in the subject.
            editor?.view.focus()
          }}
          autoFocus={!draft && !!start?.to.length}
          placeholder="Subject"
          aria-label="Subject"
          maxLength={1000}
          className="h-10 shrink-0 border-b border-line/60 bg-transparent text-base font-medium outline-none placeholder:font-normal placeholder:text-faint md:text-sm"
        />
        <EditorContent editor={editor} className="email-editor flex flex-1 cursor-text flex-col py-3 text-base md:text-[0.9375rem]" onClick={(e) => e.target === e.currentTarget && editor?.commands.focus('end')} />
        {(files.length > 0 || uploading.length > 0) && (
          <ul aria-label="Attachments" className="flex flex-wrap gap-1.5 pb-3">
            {files.map((f) => (
              <li key={f.id} className="inline-flex max-w-full items-center gap-1 rounded-full bg-raised py-1 pr-1 pl-2.5 text-xs">
                <Paperclip size={12} className="shrink-0" /> <span className="truncate">{f.name}</span>
                <span className="shrink-0 text-faint">{fileSize(f.size)}</span>
                <button
                  onClick={() => detach(f.id)}
                  aria-label={`Remove ${f.name}`}
                  className="press tap relative grid size-5 shrink-0 place-items-center rounded-full text-faint hover:text-ink"
                >
                  <X size={12} />
                </button>
              </li>
            ))}
            {uploading.map((u) => (
              <li key={u.key} className="inline-flex max-w-full items-center gap-1 rounded-full bg-raised px-2.5 py-1 text-xs text-muted">
                <Loader2 size={12} className="shrink-0 animate-spin" /> <span className="truncate">{u.name}</span>
              </li>
            ))}
          </ul>
        )}
        {writing.nudge && <NudgeNote at={writing.nudge} onClear={() => change((w) => ({ ...w, nudge: null }))} />}
      </div>
      <div className="flex shrink-0 items-center gap-0.5 overflow-x-auto border-t border-line/60 px-3 pt-2 pb-[calc(0.5rem+env(safe-area-inset-bottom))]">
        <span className="mr-2 hidden md:inline-flex">{sendButton}</span>
        {editor && <Formatting editor={editor} />}
        <Tool label="Attach files" onClick={() => picker.current?.click()}>
          <Paperclip size={16} />
        </Tool>
        <NudgePicker at={writing.nudge} onChange={(nudge) => change((w) => ({ ...w, nudge }))} />
        <span className="ml-auto" />
        <Tool label="Discard" onClick={drop}>
          <Trash2 size={16} />
        </Tool>
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          aria-label="Files to attach"
          onChange={(e) => {
            void attach([...(e.target.files ?? [])])
            e.target.value = ''
          }}
        />
      </div>
    </Window>
  )
}
