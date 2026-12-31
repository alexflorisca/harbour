import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { X } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { api, type Person } from './api'
import { parsePeople, settle, withPeople, type Line } from './addresses'

export interface Lines {
  to: Line
  cc: Line
  bcc: Line
}

/** Who an email goes to: To, with Cc and Bcc a tap away until they are wanted. */
export function Recipients({
  lines,
  onChange,
  autoFocus,
}: {
  lines: Lines
  onChange: (change: (l: Lines) => Lines) => void
  autoFocus?: boolean
}) {
  const [asked, setAsked] = useState<'cc' | 'bcc' | null>(null)
  const [open, setOpen] = useState<Set<'cc' | 'bcc'>>(new Set())
  const shown = (k: 'cc' | 'bcc') => open.has(k) || lines[k].people.length > 0 || !!lines[k].draft
  const set = (k: keyof Lines) => (change: (l: Line) => Line) => onChange((all) => ({ ...all, [k]: change(all[k]) }))
  const hidden = (['cc', 'bcc'] as const).filter((k) => !shown(k))
  return (
    <div className="divide-y divide-line/60 border-b border-line/60">
      <AddressLine
        label="To"
        value={lines.to}
        onChange={set('to')}
        autoFocus={autoFocus}
        extra={hidden.map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => {
              setOpen(new Set(open).add(k))
              setAsked(k)
            }}
            className="btn-text btn-small"
          >
            {LABEL[k]}
          </button>
        ))}
      />
      {(['cc', 'bcc'] as const).filter(shown).map((k) => (
        <AddressLine key={k} label={LABEL[k]} value={lines[k]} onChange={set(k)} autoFocus={asked === k} />
      ))}
    </div>
  )
}

/** Suggestions below the fold, or under a phone's keyboard, are no use. */
const intoView = (el: HTMLElement | null) => el?.scrollIntoView({ block: 'nearest' })

const LABEL = { cc: 'Cc', bcc: 'Bcc' }

function AddressLine({
  label,
  value,
  onChange,
  autoFocus,
  extra,
}: {
  label: string
  value: Line
  onChange: (change: (l: Line) => Line) => void
  autoFocus?: boolean
  extra?: ReactNode
}) {
  const id = useId()
  const [focused, setFocused] = useState(false)
  const [at, setAt] = useState(0)
  const [dismissed, setDismissed] = useState(false)
  const typed = value.draft.trim()
  const people = useQuery({
    queryKey: ['mail', 'people', typed.toLowerCase()],
    queryFn: () => api.people(typed),
    enabled: focused && !!typed,
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  })
  const have = new Set(value.people.map((p) => p.address.toLowerCase()))
  const offers = focused && typed && !dismissed ? (people.data?.people ?? []).filter((p) => !have.has(p.address.toLowerCase())) : []
  const chosen = Math.min(at, offers.length - 1)
  const add = (p: Person) => {
    onChange((l) => withPeople(l, [p]))
    setAt(0)
  }
  const wrong = !focused && !!typed

  return (
    <div className="py-1.5">
      <div className="flex items-start gap-2">
        <label htmlFor={id} className="w-7 shrink-0 pt-1 text-sm text-muted">
          {label}
        </label>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
          {value.people.map((p) => (
            <span
              key={p.address}
              title={p.address}
              className="inline-flex max-w-full items-center gap-0.5 rounded-full bg-raised py-0.5 pr-1 pl-2.5 text-sm"
            >
              <span className="truncate">{p.name || p.address}</span>
              <button
                type="button"
                onClick={() => onChange((l) => ({ ...l, people: l.people.filter((x) => x !== p) }))}
                aria-label={`Remove ${p.name || p.address} from ${label}`}
                className="press tap relative grid size-5 shrink-0 place-items-center rounded-full text-faint hover:text-ink"
              >
                <X size={12} />
              </button>
            </span>
          ))}
          <input
            id={id}
            autoFocus={autoFocus}
            value={value.draft}
            onFocus={() => setFocused(true)}
            onBlur={() => {
              setFocused(false)
              onChange(settle)
            }}
            onChange={(e) => {
              const text = e.target.value
              setDismissed(false)
              setAt(0)
              // A comma, or several addresses pasted at once, makes them into people.
              onChange((l) => (/[,;\n]/.test(text) && parsePeople(text) ? settle({ ...l, draft: text }) : { ...l, draft: text }))
            }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return
              if (e.key === 'ArrowDown' && offers.length) {
                e.preventDefault()
                setAt((chosen + 1) % offers.length)
              } else if (e.key === 'ArrowUp' && offers.length) {
                e.preventDefault()
                setAt((chosen + offers.length - 1) % offers.length)
              } else if ((e.key === 'Enter' || e.key === 'Tab') && typed && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
                // A whole address typed out is meant as it is; otherwise the highlighted person is.
                const whole = parsePeople(value.draft)
                if (whole || offers.length) e.preventDefault()
                if (whole) onChange(settle)
                else if (offers.length) add(offers[chosen])
              } else if (e.key === 'Enter' && !e.metaKey && !e.ctrlKey) {
                e.preventDefault()
              } else if (e.key === 'Escape' && offers.length) {
                // Closes the suggestions, not the email.
                e.stopPropagation()
                setDismissed(true)
              } else if (e.key === 'Backspace' && !value.draft && value.people.length) {
                onChange((l) => ({ ...l, people: l.people.slice(0, -1) }))
              }
            }}
            role="combobox"
            aria-expanded={offers.length > 0}
            aria-controls={`${id}-offers`}
            aria-activedescendant={offers.length ? `${id}-${chosen}` : undefined}
            aria-autocomplete="list"
            aria-invalid={wrong}
            type="text"
            inputMode="email"
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            className="h-7 min-w-16 flex-1 bg-transparent text-base outline-none md:text-sm"
          />
        </div>
        {!!extra && <span className="flex shrink-0">{extra}</span>}
      </div>
      {wrong && <p className="pl-9 text-xs text-muted">That isn’t an email address yet.</p>}
      {offers.length > 0 && (
        <ul ref={intoView} id={`${id}-offers`} role="listbox" aria-label="People" className="popover mt-1 ml-9 animate-pop origin-top p-1">
          {offers.map((p, i) => (
            <li
              key={p.address}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === chosen}
              // Before the field loses focus, which would close the list.
              onMouseDown={(e) => {
                e.preventDefault()
                add(p)
              }}
              onMouseMove={() => setAt(i)}
              className={clsx('cursor-pointer rounded-lg px-2.5 py-2 text-sm md:py-1.5', i === chosen && 'bg-raised')}
            >
              <span className="block truncate">{p.name || p.address}</span>
              {p.name && <span className="block truncate text-xs text-muted">{p.address}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
