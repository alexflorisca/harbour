import { useQuery } from '@tanstack/react-query'
import { Hash, Plus, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../api'

interface Props {
  value: string[]
  onChange: (tags: string[]) => void
  /** Shows everything with a tag, when there is somewhere to show it. */
  onOpen?: (tag: string) => void
  /** Other tags, between these and the button to add one. */
  children?: ReactNode
}

export default function TagInput({ value, onChange, onOpen, children }: Props) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const tags = useQuery({ queryKey: ['tags'], queryFn: api.tags })
  const suggestions = draft
    ? (tags.data ?? []).filter((t) => t.name.toLowerCase().includes(draft.toLowerCase()) && !value.includes(t.name)).slice(0, 6)
    : []

  // Edits build on the last list sent, not the last render, so tags added in quick succession all stick.
  const latest = useRef(value)
  useEffect(() => {
    latest.current = value
  }, [value])
  const change = (tags: string[]) => {
    latest.current = tags
    onChange(tags)
  }
  const add = (name: string) => {
    const clean = name.trim().replace(/^#/, '').toLowerCase()
    if (clean && !latest.current.includes(clean)) change([...latest.current, clean])
    setDraft('')
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {value.map((t) => (
        <span
          key={t}
          className="group flex items-center gap-0.5 rounded-lg bg-raised py-1.5 pr-1 pl-2 text-sm text-muted md:py-0.5 md:pl-1.5 md:text-xs"
        >
          <Hash size={10} />
          {onOpen ? (
            <button onClick={() => onOpen(t)} className="hover:text-ink">
              {t}
            </button>
          ) : (
            t
          )}
          <button
            onClick={() => change(latest.current.filter((x) => x !== t))}
            className="tap rounded-lg p-1 opacity-80 hover:opacity-100 md:p-0"
            aria-label={`Remove ${t}`}
          >
            <X size={12} />
          </button>
        </span>
      ))}
      {children}
      {editing ? (
        <div className="relative">
          <input
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ',') {
                e.preventDefault()
                add(suggestions[0] && draft && suggestions[0].name.startsWith(draft.toLowerCase()) ? suggestions[0].name : draft)
              } else if (e.key === 'Escape') {
                e.preventDefault()
                setEditing(false)
              } else if (e.key === 'Backspace' && !draft && value.length) {
                change(latest.current.slice(0, -1))
              }
            }}
            onBlur={() => {
              if (draft) add(draft)
              setTimeout(() => setEditing(false), 150)
            }}
            enterKeyHint="done"
            aria-label="Add tag"
            placeholder="Add tag"
            className="field w-32 px-2 py-1.5 text-base md:w-28 md:px-1.5 md:py-0.5 md:text-xs"
          />
          {suggestions.length > 0 && (
            <ul className="absolute top-full left-0 z-20 mt-1 w-44 overflow-hidden origin-top popover animate-pop p-1">
              {suggestions.map((s) => (
                <li key={s.id}>
                  <button
                    onMouseDown={(e) => {
                      e.preventDefault()
                      add(s.name)
                    }}
                    className="flex w-full items-center gap-1 rounded-lg px-2 py-2.5 text-left text-sm hover:bg-raised md:py-1 md:text-xs"
                  >
                    <Hash size={10} /> {s.name}
                    <span className="ml-auto text-faint">{s.count}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <button
          onClick={() => setEditing(true)}
          className="flex items-center gap-0.5 rounded-lg px-2.5 py-1.5 text-sm text-faint hover:bg-raised hover:text-ink md:px-1.5 md:py-0.5 md:text-xs"
        >
          <Plus size={11} /> Tag
        </button>
      )}
    </div>
  )
}
