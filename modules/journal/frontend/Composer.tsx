import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUp, Mic, PencilLine } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api as app } from '@/api'
import Speaking from '@/components/recorder/Speaking'
import { clearDraft, getDraft, keepDraft } from '@/lib/drafts'
import { tap } from '@/lib/haptics'
import { useReach } from '@/lib/reach'
import { showError } from '@/lib/showError'
import { useLatest } from '@/lib/useLatest'
import { addEntry, newEntry } from './api'
import { DayButton } from './DayButton'

const DRAFT = 'journal'

/** Where a new entry is typed or spoken. What isn't saved yet is kept on the device, and hides with the journal.
 * The cursor goes in each time `writing` goes up. */
export function Composer({ shown, today, writing }: { shown: boolean; today: string; writing: number }) {
  const qc = useQueryClient()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: app.capabilities })
  const reach = useReach()
  const box = useRef<HTMLTextAreaElement>(null)
  const [text, setText] = useState(() => getDraft(DRAFT)?.html ?? '')
  // Follows today until another day is chosen.
  const [chosen, setChosen] = useState<string | null>(null)
  const [speaking, setSpeaking] = useState(false)
  const [covered, setCovered] = useState(!!text && !shown)
  const day = chosen ?? today

  const start = () => {
    setCovered(false)
    requestAnimationFrame(() => box.current?.focus())
  }
  useEffect(() => {
    if (writing) start()
  }, [writing])

  const latest = useRef(text)
  const write = (next: string) => {
    latest.current = next
    setText(next)
    if (next) keepDraft(DRAFT, next)
    else clearDraft(DRAFT)
  }

  // While the journal is hidden, unsaved words are too. Someone in the middle of speaking isn't interrupted.
  const cover = useLatest(() => !shown && text.trim() && !speaking && setCovered(true))
  useEffect(() => {
    if (shown) setCovered(false)
    else cover.current()
  }, [shown, cover])
  useEffect(() => {
    const onChange = () => document.visibilityState === 'hidden' && cover.current()
    document.addEventListener('visibilitychange', onChange)
    return () => document.removeEventListener('visibilitychange', onChange)
  }, [cover])

  const save = (words: string) => {
    if (!words.trim()) return
    write('')
    setChosen(null)
    tap()
    // Hidden, nothing else would say it was kept.
    if (!shown) toast('Added to your journal')
    addEntry(qc, newEntry(day, words.trim())).catch((e) => {
      // With whatever was typed since.
      write([words, latest.current.trim()].filter(Boolean).join('\n\n'))
      showError(e)
    })
  }

  const joined = (heard: string) => [text.trim(), heard].filter(Boolean).join(' ')

  if (covered)
    return (
      <button
        onClick={start}
        className="press flex w-full animate-fade items-center gap-2.5 rounded-2xl bg-panel px-4 py-3.5 text-left text-[0.9375rem] text-muted shadow-card transition hover:text-ink"
      >
        <PencilLine size={16} className="shrink-0 text-accent" /> Carry on with your unfinished entry
      </button>
    )

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save(text)
      }}
      className="animate-enter rounded-2xl bg-panel px-4 pt-3.5 pb-2.5 shadow-card"
    >
      {speaking ? (
        <div className="flex min-h-26 items-end gap-2">
          <Speaking
            before={text.trim()}
            canSend
            sendLabel="Save entry"
            onWords={(heard) => keepDraft(DRAFT, joined(heard))}
            onHeard={(heard, sendNow) => {
              setSpeaking(false)
              if (sendNow) save(joined(heard))
              else write(joined(heard))
            }}
            onCancel={() => {
              setSpeaking(false)
              write(text)
            }}
          />
        </div>
      ) : (
        <>
          <textarea
            ref={box}
            value={text}
            onChange={(e) => write(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                e.preventDefault()
                save(text)
              }
            }}
            maxLength={100_000}
            placeholder="What’s on your mind?"
            aria-label="New journal entry"
            className="field-sizing-content block max-h-[50vh] min-h-16 w-full resize-none bg-transparent text-[0.9375rem] leading-[1.7] outline-none placeholder:text-faint"
          />
          <div className="mt-1 flex items-center gap-1.5">
            <DayButton day={day} today={today} onPick={(d) => setChosen(d === today ? null : d)} />
            <span className="flex-1" />
            {caps.data?.transcription && reach === 'ok' && (
              <button
                type="button"
                onClick={() => setSpeaking(true)}
                aria-label="Speak your entry"
                title="Speak your entry"
                className="press grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink"
              >
                <Mic size={17} />
              </button>
            )}
            <button
              type="submit"
              disabled={!text.trim()}
              aria-label="Save entry"
              title="Save entry"
              className="press btn-accent grid size-8 shrink-0 place-items-center rounded-full bg-accent text-white disabled:opacity-40"
            >
              <ArrowUp size={16} />
            </button>
          </div>
        </>
      )}
    </form>
  )
}
