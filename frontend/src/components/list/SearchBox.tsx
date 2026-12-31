import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Hash, Search, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import { useNav } from '../../lib/nav'
import { complete } from '../../lib/operators'

/** The list's search box, which completes operators such as `tag:` as they're typed. */
export default function SearchBox({
  label,
  wide,
  onStep,
  onEnter,
}: {
  /** What it searches, such as “Search Recipes”. */
  label: string
  wide: boolean
  /** An arrow key was pressed: move through the list below. */
  onStep: (delta: 1 | -1) => unknown
  /** Enter was pressed, and the list is for what the box says. */
  onEnter: () => void
}) {
  const nav = useNav()
  const [draft, setDraft] = useState(nav.q)

  // The URL catches up with typing in a transition, so letters typed meanwhile must not be overwritten by the
  // value we pushed ourselves; only a change from elsewhere (back button, saved search) replaces the box.
  const pushed = useRef(nav.q)
  useEffect(() => {
    if (nav.q !== pushed.current) {
      pushed.current = nav.q
      setDraft(nav.q)
    }
  }, [nav.q])
  useEffect(() => {
    const t = setTimeout(() => {
      if (draft === nav.q) return
      pushed.current = draft
      nav.go({ q: draft }, { replace: true })
    }, 80)
    return () => clearTimeout(t)
  }, [draft, nav])

  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks })
  const tags = useQuery({ queryKey: ['tags'], queryFn: api.tags })
  const [hint, setHint] = useState(0)
  const [hideHints, setHideHints] = useState(false)
  const hints = hideHints
    ? []
    : complete(
        draft,
        (tags.data ?? []).map((t) => t.name),
        (notebooks.data ?? []).map((n) => n.name),
      )
  const pickHint = (value: string) => {
    setDraft(value)
    setHint(0)
  }

  return (
    <div className={clsx('relative', wide && 'max-w-xl')}>
      <Search size={15} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-faint md:left-2.5 md:size-3.5" />
      <input
        data-list-search
        aria-label={label}
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value)
          api.warmSearch()
          setHint(0)
          setHideHints(false)
        }}
        onBlur={() => setHideHints(true)}
        onFocus={() => {
          setHideHints(false)
          api.warmSearch()
        }}
        onKeyDown={(e) => {
          if (hints.length && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
            e.preventDefault()
            setHint((h) => (h + (e.key === 'ArrowDown' ? 1 : hints.length - 1)) % hints.length)
          } else if (hints.length && (e.key === 'Enter' || e.key === 'Tab')) {
            e.preventDefault()
            pickHint(hints[hint].value)
          } else if (hints.length && e.key === 'Escape') {
            e.preventDefault()
            setHideHints(true)
          } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            onStep(e.key === 'ArrowDown' ? 1 : -1)
          } else if (e.key === 'Enter' && draft === nav.q) onEnter()
        }}
        placeholder={label}
        type="search"
        enterKeyHint="search"
        className="w-full rounded-xl border text-ellipsis border-line bg-panel py-2.5 pr-10 pl-9 text-base outline-none max-md:border-transparent max-md:bg-raised [&::-webkit-search-cancel-button]:hidden md:rounded-lg md:py-1.5 md:pr-7 md:pl-8 md:text-sm transition placeholder:text-faint focus:border-accent focus:ring-2 focus:ring-accent/20"
      />
      {hints.length > 0 && (
        <ul className="absolute top-full right-0 left-0 z-20 mt-1 overflow-hidden origin-top popover animate-pop py-1 text-sm">
          {hints.map((h, i) => (
            <li key={h.value}>
              <button
                // mousedown, so the pick lands before the input's blur hides the list
                onMouseDown={(e) => {
                  e.preventDefault()
                  pickHint(h.value)
                }}
                className={clsx('flex w-full items-center gap-2 px-3 py-1.5 text-left', i === hint && 'bg-raised')}
              >
                <Hash size={13} className="text-faint" />
                {h.label}
                {h.hint && <span className="ml-auto text-xs text-faint">{h.hint}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {draft && (
        <button
          onClick={() => setDraft('')}
          aria-label="Clear search"
          className="tap absolute top-1/2 right-1 -translate-y-1/2 p-2 text-faint hover:text-ink md:right-2 md:p-0"
        >
          <X size={15} />
        </button>
      )}
    </div>
  )
}
