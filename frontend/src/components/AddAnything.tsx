import { useQueryClient } from '@tanstack/react-query'
import { ArrowUp, Keyboard, Loader2, Mic, Pencil } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Capabilities, type TypedPlan } from '../api'
import { hearsCommands } from '../lib/hears'
import { alongParts } from '../lib/parts'
import ActionReview, { Sheet } from './ActionReview'
import Speaking from './recorder/Speaking'
import SheetHeader from './SheetHeader'

const LABEL = 'Quick add'
const EXAMPLES = ['Add Space Jam to my films', 'Lunch with Sam on Friday at 1', 'Email Jo that I’m running late']

const join = (...words: string[]) =>
  words
    .map((w) => w.trim())
    .filter(Boolean)
    .join(' ')

/** What was typed or said last and never saved, kept while the app is open. The box always opens empty: this is offered under it. */
let unfinished = ''

/** Quick add: type or say what you want in plain words, then check what the AI made of it before anything is saved.
 * It opens ready to type on a computer and already listening on a phone, unless `speak` asks for listening. */
export default function AddAnything({ speak, onClose }: { speak?: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const caps = qc.getQueryData<Capabilities>(['capabilities'])
  // Speech needs the server to read recordings.
  const canSpeak = hearsCommands(caps)
  const [speaking, setSpeaking] = useState(() => canSpeak && (speak || window.matchMedia('(pointer: coarse)').matches))
  // What has been heard since the microphone was turned on.
  const heard = useRef('')
  const spoken = useRef(false)
  const [text, setText] = useState('')
  const [before] = useState(unfinished)
  const [plan, setPlan] = useState<TypedPlan | null>(null)
  const [thinking, setThinking] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  // The answer to a request that has been closed or changed since is no longer wanted.
  const asked = useRef(0)
  const navigate = useNavigate()

  // Not while the words are read, as on a phone that would bring the keyboard up over them.
  useEffect(() => {
    if (!plan && !speaking && !thinking) input.current?.focus()
  }, [plan, speaking, thinking])
  useEffect(() => {
    // Without an AI the words are sorted by a model on the server, which takes a while to load.
    if (canSpeak && caps?.ask !== 'claude') api.voiceWarm().catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  // Also on going back to change the words, as the AI that was ready has answered.
  useEffect(() => {
    if (!plan) api.typedReady().catch(() => undefined)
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

  const listen = () => {
    heard.current = ''
    setProblem(null)
    setSpeaking(true)
  }
  /** Back to typing, with the words that were heard. */
  const type = () => {
    write(join(text, heard.current))
    setSpeaking(false)
  }

  const read = async (words = text) => {
    const said = words.trim()
    if (!said || thinking) return
    const turn = ++asked.current
    setThinking(true)
    setProblem(null)
    try {
      const found = await api.typedPlan(said, spoken.current)
      if (turn !== asked.current) return
      if (found.question && caps?.ask) {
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
            “{text.trim()}” <Pencil size={12} className="ml-0.5 inline" aria-label="Change the words" />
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
          {speaking ? (
            <Speaking
              before={text.trim()}
              canSend
              large
              sendLabel="Go"
              onWords={(words) => {
                heard.current = words
                spoken.current = true
                unfinished = join(text, words)
              }}
              onHeard={(words, send) => {
                const all = join(text, words)
                write(all)
                setSpeaking(false)
                if (send) void read(all)
              }}
              onCancel={type}
            />
          ) : (
            <>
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
                maxLength={20_000}
                readOnly={thinking}
                enterKeyHint="go"
                placeholder="Type what you want to add or do"
                aria-label="What you want to add or do"
                className="field-sizing-content block max-h-48 min-h-10 min-w-0 flex-1 resize-none bg-transparent py-2 text-base outline-none"
              />
              {canSpeak && (
                <button
                  type="button"
                  onClick={listen}
                  disabled={thinking}
                  aria-label="Speak instead"
                  title="Speak instead"
                  className="press grid size-10 shrink-0 place-items-center rounded-full text-muted hover:text-ink disabled:opacity-40"
                >
                  <Mic size={18} />
                </button>
              )}
              <button
                type="submit"
                disabled={!text.trim() || thinking}
                aria-label={thinking ? 'Working it out' : 'Go'}
                className="press grid size-10 shrink-0 place-items-center rounded-full btn-accent bg-accent text-white disabled:opacity-40"
              >
                {thinking ? <Loader2 size={18} className="animate-spin" /> : <ArrowUp size={18} />}
              </button>
            </>
          )}
        </div>
        <p role="status" className="mt-3 text-sm text-muted">
          {problem ??
            (speaking
              ? 'Say what you want to add or do. Take your time: it listens until you press the arrow.'
              : thinking
                ? 'Working it out…'
                : !text && 'In your own words. You check it before anything is saved.')}
        </p>
        {(speaking || !text) && (
          <div className="mt-3 flex flex-wrap gap-2">
            {speaking && (
              <button
                type="button"
                onClick={type}
                className="press flex items-center gap-1.5 rounded-full bg-raised px-3 py-1.5 text-sm text-muted hover:text-ink"
              >
                <Keyboard size={15} /> Type instead
              </button>
            )}
            {/* It could be for the journal, so the words themselves aren't shown. */}
            {before && !text && (
              <button
                type="button"
                onClick={() => start(before)}
                className="press rounded-full bg-accent-soft px-3 py-1.5 text-sm text-accent"
              >
                Carry on where you left off
              </button>
            )}
            {!speaking &&
              EXAMPLES.map((e) => (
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
