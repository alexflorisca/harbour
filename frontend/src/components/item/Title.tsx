import clsx from 'clsx'
import { SmilePlus } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { Item } from '../../api'
import { Emoji } from '../../lib/format'
import EmojiPicker from '../EmojiPicker'

/** The note's emoji before its title. Without one, a faint button in the margin on hover (and More > Add an icon). */
export function NoteIcon({
  item,
  open,
  setOpen,
  onPick,
}: {
  item: Item
  open: boolean
  setOpen: (open: boolean) => void
  onPick: (icon: string) => void
}) {
  const close = useCallback(() => setOpen(false), [setOpen])
  if (!item.icon && !open) {
    return (
      <button
        onClick={() => setOpen(true)}
        title="Add an icon"
        aria-label="Add an icon"
        className="tap absolute top-1.5 -left-8 hidden rounded-lg p-1 text-faint opacity-0 transition hover:bg-raised hover:text-ink group-hover/title:opacity-100 focus-visible:opacity-100 md:block"
      >
        <SmilePlus size={18} />
      </button>
    )
  }
  return (
    <div className={clsx(item.icon ? 'relative shrink-0' : 'absolute top-full left-0')}>
      {item.icon && (
        <button
          onClick={() => setOpen(!open)}
          title="Change the icon"
          aria-label={`Icon ${item.icon}, change it`}
          className="-ml-1 rounded-lg px-1 text-2xl leading-tight text-muted transition hover:bg-raised hover:text-ink md:text-3xl"
        >
          <Emoji emoji={item.icon} />
        </button>
      )}
      {open && <EmojiPicker value={item.icon} onPick={onPick} onClose={close} />}
    </div>
  )
}

export function TitleInput({ item, onSave }: { item: Item; onSave: (title: string) => void }) {
  const [title, setTitle] = useState(item.title)
  const saved = useRef(item.title)
  const typed = useRef(title)
  typed.current = title
  useEffect(() => {
    // Pick up titles set elsewhere or in the background (auto-organise) unless the user is mid-edit. The field having
    // the cursor isn't that: a note opened from an old copy has it there before the title arrives.
    if (typed.current === saved.current) {
      setTitle(item.title)
      saved.current = item.title
    }
  }, [item.title])
  const commit = () => {
    if (title !== saved.current) {
      saved.current = title
      onSave(title)
    }
  }
  // Switching notes without leaving the title field still saves it.
  const latest = useRef({ title, onSave })
  useEffect(() => {
    latest.current = { title, onSave }
  })
  // So does putting the app away, which may be the last it hears.
  useEffect(() => {
    const flush = () => {
      const { title, onSave } = latest.current
      if (title === saved.current) return
      saved.current = title
      onSave(title)
    }
    const hidden = () => document.visibilityState === 'hidden' && flush()
    document.addEventListener('visibilitychange', hidden)
    window.addEventListener('pagehide', flush)
    return () => {
      document.removeEventListener('visibilitychange', hidden)
      window.removeEventListener('pagehide', flush)
      flush()
    }
  }, [])
  return (
    <textarea
      id="item-title"
      rows={1}
      value={title}
      autoFocus={!item.title && item.kind === 'note'}
      onChange={(e) => setTitle(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault()
          commit()
          document.querySelector<HTMLElement>('.tiptap')?.focus()
        }
      }}
      placeholder="Untitled"
      aria-label="Title"
      enterKeyHint="next"
      data-note-title
      className="w-full resize-none bg-transparent text-2xl leading-tight font-bold tracking-tight outline-none [field-sizing:content] placeholder:text-faint md:text-3xl"
    />
  )
}
