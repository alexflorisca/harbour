import clsx from 'clsx'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUp, CalendarDays, Flag, Hash, Repeat, X } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { api, type Task } from '../api'
import { pickedIn, withoutPicked } from '../lib/mentions'
import { listSuggestions, parseTask, thingsIn } from '../lib/quickadd'
import { repeatLabel, whenLabel } from '../lib/tasks'
import { showError } from '../lib/showError'
import { toast } from 'sonner'

/** One line to add a task. Dates ("tomorrow", "fri", "14 dec"), times ("at 3pm"), repeats ("every monday") and a #list are picked out
 * as you type and shown highlighted; the × on a chip keeps those words as plain text instead. Typing # offers the
 * lists there are, so a list whose name has spaces can be picked whole, as typing @ does for people, notes and files. */
export default function QuickAdd({
  list,
  initial = '',
  placeholder = 'New task: “call the plumber tomorrow #home !1”',
  autoFocus,
  onAdded,
  ground = 'panel',
  className,
}: {
  list?: string | null
  /** Text to start from, such as a search that found no task. */
  initial?: string
  placeholder?: string
  autoFocus?: boolean
  onAdded?: (t: Task) => void
  /** What it is on, which its box stands out from. */
  ground?: 'panel' | 'bg'
  className?: string
}) {
  const qc = useQueryClient()
  const [value, setValue] = useState(initial)
  const [keepDates, setKeepDates] = useState(false)
  const [keepList, setKeepList] = useState(false)
  const [keepPriority, setKeepPriority] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const overlay = useRef<HTMLDivElement>(null)
  const [caret, setCaret] = useState<number | null>(null)
  const [picked, setPicked] = useState(0)
  const [dismissed, setDismissed] = useState(false)
  const lists = useQuery({ queryKey: ['tasks', 'lists'], queryFn: api.taskLists })
  const known = (lists.data ?? []).map((l) => l.name)
  const shoppingList = lists.data?.find((l) => l.shopping)?.name ?? 'Shopping'
  const { blank, back } = withoutPicked(value)
  const read = parseTask(blank, new Date(), { dates: !keepDates, lists: !keepList, priorities: !keepPriority, known, shopping: shoppingList })
  const parsed = { ...read, text: back(read.text) }
  // Lists with open tasks first, as those are the ones in use.
  const byUse = [...(lists.data ?? [])].sort((a, b) => Number(b.open > 0) - Number(a.open > 0)).map((l) => l.name)
  const suggest = keepList || dismissed || caret === null ? null : listSuggestions(value, caret, byUse)
  const choose = (name: string) => {
    if (!suggest) return
    const next = `${value.slice(0, suggest.start)}#${name} ${value.slice(suggest.end).replace(/^\s+/, '')}`
    const at = suggest.start + name.length + 2
    setValue(next)
    setCaret(at)
    setDismissed(true)
    moveCaret.current = at
  }
  const options = suggest?.names ?? []
  // After a list is picked, the caret goes just past it once the new text is in the box.
  const moveCaret = useRef<number | null>(null)
  useLayoutEffect(() => {
    if (moveCaret.current === null) return
    input.current?.setSelectionRange(moveCaret.current, moveCaret.current)
    moveCaret.current = null
  }, [value])
  const add = useMutation({
    mutationFn: api.addTask,
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ['tasks'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      if (t.already) toast(`${t.text} is already on the list`)
      else if (t.added_to) toast(`Now ${t.text}`)
      onAdded?.(t)
    },
    onError: showError,
  })

  const submit = () => {
    if (!parsed.text) return
    const typed = value
    // Cleared at once so the next task can be typed; put back if the save fails.
    const on = parsed.list ?? list ?? null
    const toBuy = on?.toLowerCase() === shoppingList.toLowerCase()
    for (const text of toBuy ? thingsIn(parsed.text) : [parsed.text])
      add.mutate(
        { text, due: parsed.due, time: parsed.time, repeat: parsed.repeat, list: on, priority: parsed.priority },
        { onError: () => setValue((v) => v || (toBuy ? `#${on} ${text}` : typed)) },
      )
    setValue('')
    setKeepDates(false)
    setKeepList(false)
    setKeepPriority(false)
  }

  const spans = [parsed.dateSpan, parsed.timeSpan, parsed.repeatSpan, parsed.listSpan, parsed.prioritySpan, ...pickedIn(value)]
    .filter(Boolean)
    .sort((a, b) => a![0] - b![0]) as [number, number][]
  const pieces: { text: string; mark: boolean }[] = []
  let at = 0
  for (const [start, end] of spans) {
    pieces.push({ text: value.slice(at, start), mark: false }, { text: value.slice(start, end), mark: true })
    at = end
  }
  pieces.push({ text: value.slice(at), mark: false })

  return (
    <div className={className}>
      <div className={clsx(
          'relative flex items-center rounded-xl border border-line transition focus-within:border-accent',
          ground === 'bg' ? 'bg-panel' : 'bg-bg',
        )}>
        <div className="relative min-w-0 flex-1">
          {/* Same font and padding as the input, so the highlights sit under the typed words. */}
          <div
            ref={overlay}
            aria-hidden
            className="pointer-events-none absolute inset-0 overflow-hidden py-2.5 pr-2 pl-3.5 text-[0.9375rem] whitespace-pre text-transparent md:text-sm"
          >
            {pieces.map((p, i) =>
              p.mark ? (
                <span key={i} className="rounded bg-accent-soft">
                  {p.text}
                </span>
              ) : (
                <span key={i}>{p.text}</span>
              ),
            )}
          </div>
          <input
            ref={input}
            autoFocus={autoFocus}
            value={value}
            onChange={(e) => {
              setValue(e.target.value)
              setCaret(e.target.selectionStart)
              setPicked(0)
              setDismissed(false)
            }}
            onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
            onBlur={() => setCaret(null)}
            onScroll={(e) => overlay.current && (overlay.current.scrollLeft = e.currentTarget.scrollLeft)}
            onKeyDown={(e) => {
              if (options.length) {
                if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                  e.preventDefault()
                  setPicked((p) => (p + (e.key === 'ArrowDown' ? 1 : options.length - 1)) % options.length)
                  return
                }
                if (e.key === 'Enter' || e.key === 'Tab') {
                  e.preventDefault()
                  choose(options[Math.min(picked, options.length - 1)])
                  return
                }
                if (e.key === 'Escape') {
                  e.preventDefault()
                  setDismissed(true)
                  return
                }
              }
              if (e.key === 'Enter') {
                e.preventDefault()
                submit()
              }
            }}
            enterKeyHint="done"
            aria-label="New task"
            placeholder={placeholder}
            className="relative w-full bg-transparent py-2.5 pr-2 pl-3.5 text-[0.9375rem] outline-none placeholder:text-faint md:text-sm"
          />
        </div>
        <button
          // Keeps the keyboard up for the next one.
          onMouseDown={(e) => e.preventDefault()}
          onClick={submit}
          disabled={!parsed.text}
          aria-label="Add task"
          className="press btn-accent mr-1.5 grid size-8 shrink-0 place-items-center rounded-full bg-accent text-white disabled:opacity-40"
        >
          <ArrowUp size={16} />
        </button>
        {suggest && (
          <div className="absolute top-full right-0 left-0 z-20 mt-1 overflow-hidden rounded-xl border border-line bg-bg py-1 shadow-lg">
            {options.map((name, i) => (
              <button
                key={name}
                // Keeps focus in the box, so the caret stays where the list goes.
                onMouseDown={(e) => {
                  e.preventDefault()
                  choose(name)
                }}
                onMouseEnter={() => setPicked(i)}
                className={`flex w-full items-center gap-1.5 px-3 py-1.5 text-left text-sm ${i === picked ? 'bg-raised' : ''}`}
              >
                <Hash size={13} className="shrink-0 text-faint" />
                {name}
              </button>
            ))}
            {suggest.typed && !suggest.exact && (
              <div className="px-3 py-1.5 text-xs text-muted">
                {options.length ? 'Or keep typing for a new list. ' : 'A new list. '}
                Join words with - for a name with spaces: #{suggest.typed.trim().replace(/\s+/g, '-')}
              </div>
            )}
          </div>
        )}
      </div>
      {(parsed.due || parsed.list || parsed.priority || keepDates || keepList || keepPriority) && value && (
        <div className="mt-1.5 flex flex-wrap gap-1.5 px-1 text-xs">
          {parsed.due && <Chip icon={<CalendarDays size={12} />} label={whenLabel(parsed)} onRemove={() => setKeepDates(true)} />}
          {parsed.repeat && <Chip icon={<Repeat size={12} />} label={repeatLabel(parsed.repeat)} onRemove={() => setKeepDates(true)} />}
          {parsed.list && <Chip icon={<Hash size={12} />} label={parsed.list} onRemove={() => setKeepList(true)} />}
          {!!parsed.priority && (
            <Chip icon={<Flag size={12} />} label={`Priority ${parsed.priority}`} onRemove={() => setKeepPriority(true)} />
          )}
        </div>
      )}
    </div>
  )
}

function Chip({ icon, label, onRemove }: { icon: React.ReactNode; label: string; onRemove?: () => void }) {
  return (
    <span className="flex items-center gap-1 rounded-lg bg-accent-soft py-0.5 pr-1 pl-1.5 text-accent">
      {icon}
      {label}
      {onRemove && (
        <button onClick={onRemove} title="Keep as text" className="tap rounded-lg p-0.5 hover:bg-accent/15">
          <X size={11} />
        </button>
      )}
    </span>
  )
}
