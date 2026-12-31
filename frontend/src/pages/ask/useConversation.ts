import { useSyncExternalStore } from 'react'
import { ask, type AskPerson, type AskSource, type NoteRef, type SpokenKind, type VoiceAction } from '../../api'

export interface Turn {
  question: string
  answer: string
  sources: AskSource[]
  cited: number[]
  /** Who the finished answer names. */
  people: AskPerson[]
  /** Matches that stayed on this computer. */
  kept?: AskSource[]
  status: 'searching' | 'answering' | 'done' | 'error'
  /** The AI is working out what to search for. */
  planning?: boolean
  /** What it then searched, in words. */
  steps?: string[]
  error?: string
  /** It asked for something to be added, so this is what to check and save rather than an answer. */
  toAdd?: { actions: VoiceAction[]; kinds: SpokenKind[]; notes: NoteRef[] }
  adding?: boolean
  /** What was saved, once it is, or "" for nothing. */
  saved?: string
  startedAt: number
}

// Kept outside the page, so opening a source and coming back finds the answer still there, or still being written.
let turns: Turn[] = []
let abort: AbortController | null = null
const listeners = new Set<() => void>()

function set(next: Turn[]) {
  turns = next
  listeners.forEach((l) => l())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

const isBusy = (all: Turn[]) => all.some((t) => t.status === 'searching' || t.status === 'answering')

async function submit(question: string, answerOnly = false) {
  question = question.trim()
  if (!question || isBusy(turns)) return
  const history = turns
    .filter((t) => t.status === 'done' && !t.toAdd)
    .flatMap((t) => [
      { role: 'user' as const, content: t.question },
      { role: 'assistant' as const, content: t.answer },
    ])
  const index = turns.length
  const { signal } = (abort = new AbortController())
  // A chat cleared while its answer was on the way must not have it land in the next one.
  const update = (patch: Partial<Turn> | ((t: Turn) => Partial<Turn>)) => {
    if (!signal.aborted) set(turns.map((t, j) => (j === index ? { ...t, ...(typeof patch === 'function' ? patch(t) : patch) } : t)))
  }
  set([...turns, { question, answer: '', sources: [], cited: [], people: [], status: 'searching', startedAt: Date.now() }])
  try {
    for await (const ev of ask(question, history, signal, answerOnly)) {
      if (ev.type === 'status') update(ev.data.step === 'adding' ? { adding: true } : { planning: true, adding: false })
      else if (ev.type === 'actions') update({ toAdd: ev.data, adding: false, status: 'done' })
      else if (ev.type === 'plan') update({ planning: false, steps: ev.data })
      else if (ev.type === 'sources') update({ sources: ev.data, status: 'answering', planning: false, adding: false })
      else if (ev.type === 'kept') update({ kept: ev.data })
      else if (ev.type === 'text') update((t) => ({ answer: t.answer + ev.data }))
      else if (ev.type === 'done') update({ cited: ev.data.cited, people: ev.data.people ?? [], status: 'done' })
      else update({ status: 'error', error: ev.data.message })
    }
  } catch (e) {
    update({ status: 'error', error: (e as Error).message })
  }
}

/** What was asked to be added in a turn is saved, or with "", left out. */
function settle(turn: Turn, saved: string) {
  set(turns.map((t) => (t === turn ? { ...t, saved } : t)))
}

/** Answers something that was taken for a request to add something. */
function answerInstead(turn: Turn) {
  if (isBusy(turns)) return
  set(turns.filter((t) => t !== turn))
  submit(turn.question, true)
}

function clear() {
  abort?.abort()
  set([])
}

/** The questions asked so far with their answers, which arrive a piece at a time. They last until the app is closed
 * or a new chat is started. */
export function useConversation() {
  const all = useSyncExternalStore(subscribe, () => turns)
  return { turns: all, busy: isBusy(all), submit, settle, answerInstead, clear }
}
