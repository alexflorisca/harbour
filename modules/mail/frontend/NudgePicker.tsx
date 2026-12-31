import clsx from 'clsx'
import { Bell, X } from 'lucide-react'
import { useNudgeMenu } from './comeBack'
import { whenWords } from './when'

/** While writing: a bell that asks when to be reminded if nobody replies. */
export function NudgePicker({ at, onChange }: { at: string | null; onChange: (at: string | null) => void }) {
  const { menu, open } = useNudgeMenu({ now: at, onPick: onChange, onClear: () => onChange(null) })
  const label = 'Remind me if nobody replies'
  return (
    <>
      <button
        type="button"
        onClick={(e) => open(e.currentTarget)}
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-pressed={!!at}
        className={clsx(
          'press grid size-9 shrink-0 place-items-center rounded-full transition hover:bg-raised md:size-8',
          at ? 'bg-accent-soft text-accent' : 'text-muted hover:text-ink',
        )}
      >
        <Bell size={16} />
      </button>
      {menu}
    </>
  )
}

/** What was picked, in words, with a way to take it off. */
export function NudgeNote({ at, onClear }: { at: string; onClear: () => void }) {
  return (
    <p className="flex animate-fade items-center gap-1.5 py-1 text-xs text-muted">
      <Bell size={12} className="shrink-0 text-accent" />
      <span className="min-w-0">Comes back {whenWords(at)} if nobody replies</span>
      <button
        type="button"
        onClick={onClear}
        aria-label="Don’t remind me"
        className="press tap relative grid size-5 shrink-0 place-items-center rounded-full text-faint hover:text-ink"
      >
        <X size={12} />
      </button>
    </p>
  )
}
