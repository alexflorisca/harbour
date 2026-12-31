import { useQuery } from '@tanstack/react-query'
import { ArrowUp, Loader2, Mic, RotateCcw, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { EmptyState } from '../components/EmptyState'
import PageHeader from '../components/PageHeader'
import Speaking from '../components/recorder/Speaking'
import { NoGmail, TurnView } from './ask/Turn'
import { useConversation } from './ask/useConversation'
import { ChooseAi } from '../components/ChooseAi'

const EXAMPLES = ['When does my car insurance renew?', 'What did the boiler engineer say?', 'Summarise my notes on the house move']

export default function AskPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const { turns, busy, submit, clear } = useConversation()
  const [input, setInput] = useState('')
  const [speaking, setSpeaking] = useState(false)
  // Set once a question has been spoken: on a phone, typing again would bring up the keyboard over the words.
  const [spoke, setSpoke] = useState(false)
  const latest = useRef<HTMLDivElement>(null)
  const noGmail = !!caps.data && !caps.data.gmail_connected

  const send = (question: string) => {
    if (question.trim() && !busy) setInput('')
    submit(question)
  }

  const heard = (text: string, sendNow: boolean) => {
    setSpeaking(false)
    const question = [input.trim(), text].filter(Boolean).join(' ')
    if (sendNow && !busy) send(question)
    else setInput(question)
  }

  // A question handed over from search arrives in router state, never the URL, so a link can't ask on the user's behalf.
  const initial = (location.state as { q?: string } | null)?.q
  useEffect(() => {
    if (initial && caps.data?.ask) {
      navigate('/ask', { replace: true, state: null })
      send(initial)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initial, caps.data?.ask])

  // One typed on the phone's home screen is only written in the box, to send with a tap. It stays in router state until the
  // box is changed or sent, as an update to the app can reload it just after it opens.
  const written = (location.state as { write?: string } | null)?.write
  const filled = useRef<string>(undefined)
  useEffect(() => {
    if (written && filled.current !== written) setInput(written)
    else if (written && input !== written) navigate('/ask', { replace: true, state: null })
    filled.current = written
  }, [written, input, navigate])

  // A new question scrolls to the top so its answer reads downwards from it. Braces matter: scrollIntoView can
  // return a promise, which React would take for a cleanup function and crash on. Coming back to the page, the last
  // question is there at once.
  const settled = useRef(false)
  useEffect(() => {
    latest.current?.scrollIntoView({ behavior: settled.current ? 'smooth' : 'instant', block: 'start' })
    settled.current = true
  }, [turns.length])

  if (caps.data && !caps.data.ask) {
    return (
      <Shell>
        <EmptyState scene="beam" title="Ask needs an AI" action={<ChooseAi />}>
          Claude, ChatGPT, Gemini or another, or a model on this computer.
        </EmptyState>
      </Shell>
    )
  }

  return (
    <Shell
      action={
        turns.length > 0 && (
          <button onClick={clear} className="btn-text btn-small">
            <RotateCcw size={12} /> New chat
          </button>
        )
      }
    >
      <div className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-8 px-5 py-8">
          {turns.length === 0 && (
            <div className="text-center">
              <EmptyState scene="beam" title="Ask anything" className="pt-[4vh]">
                Answers come from your notes, documents, emails, voice memos, calendar, tasks and everything else in Harbour, with links to
                each source. You can also say “remind me to…” or “add… to my shopping list”.
              </EmptyState>
              {noGmail && (
                <div className="mt-3 flex justify-center">
                  <NoGmail />
                </div>
              )}
              {caps.data?.ask === 'local' && (
                <p className="mt-2 text-xs text-faint">
                  Answered by the small model on this computer: fine for looking things up, weaker at reasoning across notes, and it only
                  sees your latest question.
                </p>
              )}
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {EXAMPLES.map((e) => (
                  <button
                    key={e}
                    onClick={() => send(e)}
                    className="tap rounded-full border border-line bg-panel px-3 py-1.5 text-[0.8125rem] text-muted transition hover:border-faint hover:text-ink md:text-xs"
                  >
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          {turns.map((t, i) => (
            <div key={i} ref={i === turns.length - 1 ? latest : undefined} className="scroll-mt-6 animate-enter">
              <TurnView turn={t} local={caps.data?.ask === 'local'} noGmail={noGmail} />
            </div>
          ))}
          {turns.length > 0 && <div className="h-[60vh]" aria-hidden />}
        </div>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          send(input)
        }}
        data-ask-box
        className="border-line bg-panel px-4 pt-3 md:border-t pb-[calc(0.75rem+env(safe-area-inset-bottom))] md:pb-3"
      >
        <div className="mx-auto flex max-w-2xl items-end gap-2 rounded-2xl border border-line bg-bg px-3 py-2 shadow-card transition focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
          {speaking ? (
            <Speaking before={input.trim()} canSend={!busy} sendLabel="Ask" onHeard={heard} onCancel={() => setSpeaking(false)} />
          ) : (
            <>
              <textarea
                value={input}
                autoFocus={!spoke || window.matchMedia('(pointer: fine)').matches}
                onFocus={(e) => e.target.setSelectionRange(e.target.value.length, e.target.value.length)}
                rows={1}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    send(input)
                  }
                }}
                aria-label="Your question"
                placeholder={turns.length ? 'Ask a follow-up…' : 'Ask a question…'}
                className="field-sizing-content max-h-40 min-w-0 flex-1 resize-none bg-transparent py-1 text-[0.9375rem] outline-none placeholder:text-faint"
              />
              {caps.data?.transcription && (
                <button
                  type="button"
                  onClick={() => {
                    setSpoke(true)
                    setSpeaking(true)
                  }}
                  aria-label="Speak your question"
                  title="Speak your question"
                  className="grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink"
                >
                  <Mic size={17} />
                </button>
              )}
              <button
                type="submit"
                disabled={!input.trim() || busy}
                aria-label="Ask"
                className="press btn-accent grid size-8 shrink-0 place-items-center rounded-full bg-accent text-white disabled:opacity-40"
              >
                {busy ? <Loader2 size={15} className="animate-spin" /> : <ArrowUp size={16} />}
              </button>
            </>
          )}
        </div>
      </form>
    </Shell>
  )
}

function Shell({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <main className="flex min-w-0 flex-1 flex-col bg-panel">
      <PageHeader title="Ask" icon={Sparkles} actions={action} />
      {children}
    </main>
  )
}
