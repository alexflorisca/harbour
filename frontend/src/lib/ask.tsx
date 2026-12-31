import clsx from 'clsx'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { createPortal } from 'react-dom'
import { sheetHost } from './leaving'
import { useGiveBack } from './giveBack'
import { useKeepFocus } from './keepFocus'
import { useSheetSwipe } from './useSheetSwipe'
import { useEscape } from './useKeydown'

type Question = {
  title: string
  body?: string
  action: string
  cancel?: string
  /** Deletes or disconnects something: the action is shown in red. */
  danger?: boolean
  /** Asks for text instead of a yes or no. */
  input?: { placeholder?: string; type?: string; value?: string }
}

type Pending = Question & { resolve: (answer: string | boolean | null) => void }

let current: Pending | null = null
const listeners = new Set<() => void>()
const set = (p: Pending | null) => {
  current = p
  listeners.forEach((l) => l())
}

function open(q: Question) {
  current?.resolve(q.input ? null : false)
  return new Promise<string | boolean | null>((resolve) => set({ ...q, resolve }))
}

/** Asks a yes-or-no question in a sheet, in place of the browser's confirm(). */
export const ask = (q: Omit<Question, 'input'>) => open(q) as Promise<boolean>

/** Asks for one line of text in a sheet, in place of the browser's prompt(). */
export const askText = (q: Question & { input: NonNullable<Question['input']> }) => open(q) as Promise<string | null>

/** Renders whatever `ask` or `askText` is waiting on. Mount once. */
export function AskHost() {
  const q = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => current,
  )
  if (!q) return null
  return <Sheet key={q.title} q={q} />
}

function Sheet({ q }: { q: Pending }) {
  const [text, setText] = useState(q.input?.value ?? '')
  const primary = useRef<HTMLButtonElement>(null)
  const done = (answer: string | boolean | null) => {
    set(null)
    q.resolve(answer)
  }
  const cancel = () => done(q.input ? null : false)
  const confirm = () => (q.input ? text.trim() && done(text.trim()) : done(true))

  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useSheetSwipe(panel, panel?.parentElement ?? null, text.trim() === (q.input?.value ?? ''), cancel)

  useGiveBack(panel)
  useKeepFocus(panel)
  useEscape(cancel)
  useEffect(() => {
    if (!q.input) primary.current?.focus()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return createPortal(
    <div className="animate-fade fixed inset-0 z-[60] flex items-end justify-center scrim md:items-center" onClick={cancel}>
      <div
        ref={setPanel}
        role="alertdialog"
        aria-modal
        aria-labelledby="ask-title"
        aria-describedby={q.body ? 'ask-body' : undefined}
        className="max-md:animate-sheet md:animate-pop w-full max-w-sm rounded-t-3xl bg-panel p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] md:pb-5 shadow-float md:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            confirm()
          }}
        >
          <div
            aria-hidden
            className={clsx(
              'mx-auto -mt-2 mb-3 h-[5px] w-9 rounded-full bg-line md:hidden',
              text.trim() !== (q.input?.value ?? '') && 'invisible',
            )}
          />
          <h2 id="ask-title" className="section-title text-balance">
            {q.title}
          </h2>
          {q.body && (
            <p id="ask-body" className="mt-1.5 text-sm text-muted">
              {q.body}
            </p>
          )}
          {q.input && (
            <input
              autoFocus
              aria-labelledby="ask-title"
              onFocus={(e) => e.target.select()}
              type={q.input.type ?? 'text'}
              value={text}
              onChange={(e) => setText(e.target.value)}
              enterKeyHint="done"
              placeholder={q.input.placeholder}
              className="field mt-4"
            />
          )}
          <div className={clsx('mt-5 flex gap-2', q.input && 'justify-end')}>
            <button type="button" onClick={cancel} className={q.input ? 'btn-text' : 'btn-outline flex-1'}>
              {q.cancel ?? 'Cancel'}
            </button>
            <button
              ref={primary}
              type="submit"
              disabled={!!q.input && !text.trim()}
              className={clsx(!q.input && 'flex-1', q.danger ? 'btn-danger' : 'btn-primary')}
            >
              {q.action}
            </button>
          </div>
        </form>
      </div>
    </div>,
    sheetHost(),
  )
}
