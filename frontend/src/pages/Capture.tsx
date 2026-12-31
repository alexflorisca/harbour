import { useMutation } from '@tanstack/react-query'
import clsx from 'clsx'
import { Check, Loader2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { desktop } from '../lib/desktop'
import { textToHtml } from '../lib/html'
import { JOTTED, parseTask, thingsIn } from '../lib/quickadd'
import { keys } from '../lib/keys'

declare global {
  interface Window {
    webkit?: { messageHandlers?: { recall?: { postMessage: (m: unknown) => void } } }
  }
}

/** Tells the desktop app's quick note window to hide. Does nothing in a browser. */
const native = (type: 'saved' | 'close') =>
  desktop ? desktop.send(type) : window.webkit?.messageHandlers?.recall?.postMessage({ type })

const isLink = (t: string) => /^https?:\/\/\S+$/.test(t)
/** "shopping-onions", on a line of its own. */
const isShopping = (t: string) => JOTTED.test(t) && !t.includes('\n')
const TASK_RE = /^(?:todo|task|\[\s?\])[:\s]\s*/i

function saveTask(t: string) {
  const p = parseTask(t.replace(TASK_RE, ''))
  if (JOTTED.test(t)) return Promise.all(thingsIn(p.text).map((text) => api.addTask({ text, due: p.due, list: p.list })))
  return api.addTask({ text: p.text, due: p.due, time: p.time, repeat: p.repeat, list: p.list })
}

/** A bare box for jotting a note, loaded by the desktop apps' quick note window. A lone link is saved as the web page. */
export default function CapturePage() {
  const [text, setText] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)
  const save = useMutation({
    mutationFn: (t: string): Promise<unknown> =>
      TASK_RE.test(t) || isShopping(t) ? saveTask(t) : isLink(t) ? api.clip({ url: t }) : api.createNote({ body_html: textToHtml(t) }),
    onSuccess: () => {
      setText('')
      setTimeout(() => native('saved'), 500)
    },
  })

  const { reset } = save
  // The desktop apps send recall:focus each time they show the window.
  useEffect(() => {
    const focus = () => {
      reset()
      box.current?.focus()
    }
    focus()
    window.addEventListener('recall:focus', focus)
    return () => window.removeEventListener('recall:focus', focus)
  }, [reset])

  const submit = () => {
    const t = text.trim()
    if (t && !save.isPending) save.mutate(t)
  }

  return (
    <main className={clsx('flex h-dvh flex-col bg-panel p-3', desktop && 'border border-line')}>
      <textarea
        ref={box}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          if (save.isSuccess) save.reset()
        }}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            e.preventDefault()
            submit()
          } else if (e.key === 'Escape') {
            native('close')
          }
        }}
        placeholder="Jot something down, or paste a link…"
        aria-label="New note"
        className="flex-1 resize-none bg-transparent text-[0.9375rem] leading-relaxed outline-none placeholder:text-faint"
      />
      <div className="flex items-center gap-2 pt-2 text-xs text-faint">
        {save.isError ? (
          <span className="text-danger">{(save.error as Error).message}</span>
        ) : save.isSuccess ? (
          <span className="flex items-center gap-1 text-accent">
            <Check size={13} /> Saved
          </span>
        ) : (
          <span>
            {TASK_RE.test(text.trim())
              ? 'Adds a task'
              : isShopping(text.trim())
                ? 'Goes on your shopping list'
              : isLink(text.trim())
                ? 'Saves the web page'
                : 'Titled and filed automatically · start with “todo” for a task'}
          </span>
        )}
        <button
          onClick={submit}
          disabled={!text.trim() || save.isPending}
          className="btn-primary btn-small ml-auto flex"
        >
          {save.isPending && <Loader2 size={13} className="animate-spin" />}
          Save <kbd className="text-2xs opacity-70 touch:hidden">{keys('⌘↵')}</kbd>
        </button>
      </div>
    </main>
  )
}
