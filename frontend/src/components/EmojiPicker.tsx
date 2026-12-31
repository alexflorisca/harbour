import { useEffect } from 'react'
import { firstEmoji } from '../lib/emoji'
import { Emoji } from '../lib/format'
import { row } from '../lib/rows'

/** A short set to tap; any other emoji can be typed or pasted (⌃⌘Space on a Mac, the emoji keyboard on a phone). */
const COMMON = [
  '📝', '📌', '⭐', '❤️', '🔥', '✔️', '💡', '🎯',
  '📚', '📖', '🧠', '🎓', '💬', '✉️', '📞', '📅',
  '🏠', '🏡', '🛒', '📦', '🔑', '🔧', '⚙️', '🧾',
  '💼', '💰', '💳', '📈', '🖥️', '📱', '🔒', '⚠️',
  '✈️', '🏝️', '🌍', '🧳', '🚗', '🚲', '⛰️', '🏕️',
  '🍳', '🥗', '🍕', '🍰', '☕', '🍷', '🎂', '🎁',
  '🎉', '🎵', '🎬', '🎮', '📷', '🎨', '✏️', '🧶',
  '👶', '👪', '🐶', '🐱', '🌱', '🌸', '🌳', '☀️',
  '🏃', '🧘', '💪', '⚽', '🏥', '💊', '🦷', '❓',
]

/** Pick an emoji for a note. Opens under its anchor; closes on a pick, Escape or a tap outside. */
export default function EmojiPicker({
  value,
  onPick,
  onClose,
}: {
  value: string
  onPick: (icon: string) => void
  onClose: () => void
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [onClose])
  const pick = (icon: string) => {
    onPick(icon)
    onClose()
  }
  return (
    <>
      <div className="fixed inset-0 z-20" onClick={onClose} />
      <div
        role="dialog"
        aria-label="Choose an icon"
        className="absolute top-full left-0 z-30 mt-1 w-[min(19rem,calc(100vw-2rem))] origin-top-left popover animate-pop p-2 text-sm text-ink"
      >
        <div className="grid grid-cols-8 gap-0.5">
          {COMMON.map((e) => (
            <button
              key={e}
              {...row()}
              onClick={() => pick(e)}
              aria-label={e}
              className={`grid aspect-square place-items-center rounded-lg text-xl leading-none transition ${e === value ? 'bg-accent-soft text-accent' : 'text-muted hover:bg-raised hover:text-ink'}`}
            >
              <Emoji emoji={e} />
            </button>
          ))}
        </div>
        <div className="mt-2 flex items-center gap-1.5 border-t border-line pt-2">
          <input
            aria-label="Type or paste any emoji"
            placeholder="Type or paste any emoji"
            enterKeyHint="done"
            onChange={(e) => {
              const found = firstEmoji(e.target.value)
              if (found) pick(found)
            }}
            className="field field-small flex-1"
          />
          {value && (
            <button onClick={() => pick('')} className="shrink-0 rounded-lg px-2.5 py-1.5 text-muted transition hover:bg-raised hover:text-ink">
              Remove
            </button>
          )}
        </div>
      </div>
    </>
  )
}
