import { createPortal } from 'react-dom'
import { sheetHost } from '../lib/leaving'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type ListItem } from '../api'
import { itemIcon } from '../lib/format'
import { useKeepFocus } from '../lib/keepFocus'
import { useEscape } from '../lib/useKeydown'

/** A small search box for choosing an item to link to from a note. */
export default function NoteLinkPicker({
  exclude,
  onPick,
  onClose,
}: {
  exclude: string
  onPick: (item: ListItem) => void
  onClose: () => void
}) {
  const [input, setInput] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  useEffect(() => {
    const t = setTimeout(() => setQ(input.trim()), 100)
    return () => clearTimeout(t)
  }, [input])
  const results = useQuery({
    queryKey: ['link-picker', q],
    queryFn: () => (q ? api.list({ q, limit: 8 }) : api.list({ limit: 8 })),
    placeholderData: keepPreviousData,
  })
  const items = (results.data?.items ?? []).filter((i) => i.id !== exclude)
  // False while the list still shows the previous search's results.
  const current = !results.isPlaceholderData && q === input.trim()

  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useEscape(onClose)
  useKeepFocus(panel)
  return createPortal(
    <div className="animate-fade fixed inset-0 z-[61] flex items-start justify-center pt-[18vh] scrim" onMouseDown={onClose}>
      <div
        ref={setPanel}
        role="dialog"
        aria-modal
        aria-label="Link to"
        className="animate-pop w-[480px] max-w-[92vw] overflow-hidden rounded-2xl bg-panel shadow-float"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-line px-3">
          <Search size={15} className="text-faint" />
          <input
            autoFocus
            value={input}
            onChange={(e) => {
              setInput(e.target.value)
              setActive(0)
            }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                setActive((a) => Math.min(a + 1, items.length - 1))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setActive((a) => Math.max(a - 1, 0))
              } else if (e.key === 'Enter' && items[active] && current) {
                e.preventDefault()
                onPick(items[active])
              }
            }}
            role="combobox"
            aria-expanded={items.length > 0}
            aria-controls="link-picker"
            aria-activedescendant={items[active] && `link-picker-${active}`}
            aria-autocomplete="list"
            aria-label="Find a note, file or email to link to"
            enterKeyHint="search"
            placeholder="Find a note, file or email to link to"
            className="h-11 flex-1 bg-transparent text-sm outline-none placeholder:text-faint"
          />
        </div>
        <ul id="link-picker" role="listbox" aria-label="Found" className="max-h-80 overflow-y-auto p-1">
          {items.map((item, i) => {
            const Icon = itemIcon(item)
            return (
              <li key={item.id} role="presentation">
                <button
                  id={`link-picker-${i}`}
                  role="option"
                  aria-selected={i === active}
                  tabIndex={-1}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => onPick(item)}
                  className={clsx('flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm', i === active && 'bg-raised')}
                >
                  <Icon size={14} className="shrink-0 text-faint" />
                  <span className="truncate">{item.title || 'Untitled'}</span>
                </button>
              </li>
            )
          })}
          {results.data && !items.length && (
            <li role="option" aria-disabled aria-selected={false} className="px-3 py-4 text-center text-sm text-muted">
              Nothing matches “{q.trim()}”
            </li>
          )}
        </ul>
      </div>
    </div>,
    sheetHost(),
  )
}
