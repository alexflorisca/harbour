import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { X } from 'lucide-react'
import { useId, useState } from 'react'
import { api } from '@/api'

export interface Guest {
  name: string
  email: string
}

const ADDRESS = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/

/** Who is invited: people Harbour knows as they are typed, or any email address. */
export default function Guests({ guests, onChange }: { guests: Guest[]; onChange: (g: Guest[]) => void }) {
  const list = useId()
  const [typed, setTyped] = useState('')
  const [at, setAt] = useState(0)
  const [focused, setFocused] = useState(false)
  const q = typed.trim()
  const contacts = useQuery({
    queryKey: ['contacts', q.toLowerCase()],
    queryFn: () => api.contacts(q),
    enabled: focused && q.length > 1,
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  })
  const have = new Set(guests.map((g) => g.email.toLowerCase()))
  const offers =
    focused && q.length > 1
      ? (contacts.data ?? [])
          .flatMap((c) => c.emails.map((email) => ({ name: c.name, email })))
          .filter((g) => !have.has(g.email.toLowerCase()))
          .slice(0, 5)
      : []
  const chosen = Math.min(at, offers.length - 1)
  const add = (g: Guest) => {
    if (!have.has(g.email.toLowerCase())) onChange([...guests, g])
    setTyped('')
    setAt(0)
  }
  /** Makes what is typed into a guest, when it's a whole address. */
  const settle = () => ADDRESS.test(q) && add({ name: q, email: q })

  return (
    <div>
      <div className="flex flex-wrap items-center gap-1">
        {guests.map((g) => (
          <span
            key={g.email}
            title={g.email}
            className="inline-flex max-w-full items-center gap-0.5 rounded-full bg-raised py-0.5 pr-1 pl-2.5 text-sm"
          >
            <span className="truncate">{g.name || g.email}</span>
            <button
              type="button"
              onClick={() => onChange(guests.filter((x) => x !== g))}
              aria-label={`Remove ${g.name || g.email}`}
              className="press tap relative grid size-5 shrink-0 place-items-center rounded-full text-faint hover:text-ink"
            >
              <X size={12} />
            </button>
          </span>
        ))}
        <input
          value={typed}
          onChange={(e) => {
            setTyped(e.target.value.replace(/[,;]$/, ''))
            setAt(0)
            if (/[,;]$/.test(e.target.value)) settle()
          }}
          onFocus={() => setFocused(true)}
          onBlur={() => {
            setFocused(false)
            settle()
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return
            if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && offers.length) {
              e.preventDefault()
              setAt((chosen + (e.key === 'ArrowDown' ? 1 : offers.length - 1)) % offers.length)
            } else if (e.key === 'Enter' && q) {
              // Adds a guest rather than saving the event.
              e.preventDefault()
              if (ADDRESS.test(q)) settle()
              else if (offers.length) add(offers[chosen])
            } else if (e.key === 'Backspace' && !typed && guests.length) onChange(guests.slice(0, -1))
          }}
          role="combobox"
          aria-expanded={offers.length > 0}
          aria-controls={offers.length ? list : undefined}
          aria-activedescendant={offers.length ? `${list}-${chosen}` : undefined}
          aria-autocomplete="list"
          aria-label="Guests"
          placeholder={guests.length ? '' : 'Guests'}
          inputMode="email"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          className="h-7 min-w-24 flex-1 bg-transparent text-base outline-none placeholder:text-faint md:text-sm"
        />
      </div>
      {!focused && !!q && <p className="text-xs text-muted">That isn’t an email address yet.</p>}
      {offers.length > 0 && (
        <ul id={list} role="listbox" aria-label="People" className="popover mt-1 origin-top animate-pop p-1">
          {offers.map((g, i) => (
            <li
              key={g.email}
              id={`${list}-${i}`}
              role="option"
              aria-selected={i === chosen}
              // Before the field loses focus, which would close the list.
              onMouseDown={(e) => {
                e.preventDefault()
                add(g)
              }}
              onMouseMove={() => setAt(i)}
              className={clsx('cursor-pointer rounded-lg px-2.5 py-1.5 text-sm', i === chosen && 'bg-raised')}
            >
              <span className="block truncate">{g.name}</span>
              {g.name !== g.email && <span className="block truncate text-xs text-muted">{g.email}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
