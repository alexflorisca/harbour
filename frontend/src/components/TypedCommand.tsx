import { useQueryClient } from '@tanstack/react-query'
import { ArrowUp, Loader2, Pencil } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Capabilities, type TypedPlan } from '../api'
import { alongParts } from '../lib/parts'
import ActionReview, { Sheet } from './ActionReview'
import SheetHeader from './SheetHeader'

const LABEL = 'Add with AI'
const EXAMPLES = ['Add Space Jam to my films', 'Lunch with Sam on Friday at 1', 'Email Jo that I’m running late']

/** What was typed last and never saved, kept while the app is open. The box always opens empty: this is offered under it. */
let unfinished = ''

/** Type what you want in plain words, then check what the AI made of it before anything is saved. */
export default function TypedCommand({ onClose }: { onClose: () => void }) {
  const [text, setText] = useState('')
  const [before] = useState(unfinished)
  const [plan, setPlan] = useState<TypedPlan | null>(null)
  const [thinking, setThinking] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  // The answer to a request that has been closed or changed since is no longer wanted.
  const asked = useRef(0)
  const qc = useQueryClient()
  const navigate = useNavigate()

  useEffect(() => {
    if (!plan) input.current?.focus()
  }, [plan])
  useEffect(
    () => () => {
      asked.current++
    },
    [],
  )

  const write = (value: string) => {
    unfinished = value || before
    setText(value)
    setProblem(null)
  }
  const start = (value: string) => {
    write(value)
    input.current?.focus()
  }
  const saved = () => {
    unfinished = ''
    onClose()
  }

  const read = async () => {
    const said = text.trim()
    if (!said || thinking) return
    const turn = ++asked.current
    setThinking(true)
    setProblem(null)
    try {
      const found = await api.typedPlan(said)
      if (turn !== asked.current) return
      if (found.question && qc.getQueryData<Capabilities>(['capabilities'])?.ask) {
        saved()
        navigate('/ask', { state: { q: said } })
      } else if (found.actions.length) setPlan(found)
      else setProblem('Couldn’t find anything to add or do in that. Try saying it another way.')
    } catch (e) {
      if (turn === asked.current) setProblem((e as Error).message)
    } finally {
      if (turn === asked.current) setThinking(false)
    }
  }

  if (plan)
    return (
      <ActionReview
        label={LABEL}
        source={
          <button type="button" onClick={() => setPlan(null)} className="press text-left italic hover:text-ink">
            “{text.trim()}” <Pencil size={12} className="ml-0.5 inline" aria-label="Change what you typed" />
          </button>
        }
        note={plan.by_rules}
        initial={plan.actions}
        kinds={plan.kinds}
        notes={plan.notes}
        onClose={onClose}
        onSaved={saved}
      />
    )

  return (
    <Sheet
      label={LABEL}
      onClose={onClose}
      onSubmit={(e) => {
        e.preventDefault()
        void read()
      }}
    >
      <div className="contents" onKeyDown={alongParts}>
        <SheetHeader title={LABEL} onClose={onClose} />
        <div className="mt-3 flex items-end gap-2 rounded-2xl border border-line bg-raised/50 p-1.5 pl-3.5 focus-within:border-accent">
          <textarea
            ref={input}
            value={text}
            onChange={(e) => write(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
              e.preventDefault()
              void read()
            }}
            rows={1}
            maxLength={4000}
            readOnly={thinking}
            enterKeyHint="go"
            placeholder="Say what you want to add or do"
            aria-label="What you want to add or do"
            className="field-sizing-content block max-h-48 min-h-10 min-w-0 flex-1 resize-none bg-transparent py-2 text-base outline-none"
          />
          <button
            type="submit"
            disabled={!text.trim() || thinking}
            aria-label={thinking ? 'Working it out' : 'Go'}
            className="press grid size-10 shrink-0 place-items-center rounded-full btn-accent bg-accent text-white disabled:opacity-40"
          >
            {thinking ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={18} />}
          </button>
        </div>
        <p role="status" className="mt-3 text-sm text-muted">
          {problem ?? (thinking ? 'Working it out…' : !text && 'In your own words. You check it before anything is saved.')}
        </p>
        {!text && (
          <div className="mt-3 flex flex-wrap gap-2">
            {/* It could be for the journal, so the words themselves aren't shown. */}
            {before && (
              <button
                type="button"
                onClick={() => start(before)}
                className="press rounded-full bg-accent-soft px-3 py-1.5 text-sm text-accent"
              >
                Carry on with what you typed before
              </button>
            )}
            {EXAMPLES.map((e) => (
              <button
                key={e}
                type="button"
                onClick={() => start(e)}
                className="press rounded-full bg-raised px-3 py-1.5 text-sm text-muted hover:text-ink"
              >
                {e}
              </button>
            ))}
          </div>
        )}
      </div>
    </Sheet>
  )
}
