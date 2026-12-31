import clsx from 'clsx'
import { ChevronDown } from 'lucide-react'
import { useCallback, useRef, useState, type ReactNode } from 'react'
import PopMenu, { PopMenuItem } from './PopMenu'

/**
 * Picks one of a few: a button that says what is chosen and opens the app's own menu of the choices, the same on every
 * device. It looks like a `field` unless it's given a look of its own (`className`, with `children` for what it shows).
 */
export default function Choose<K extends string | number>({
  label,
  value,
  options,
  onChange,
  heading,
  disabled,
  title,
  className,
  children,
}: {
  /** What is being chosen, for screen readers, and at the top of the menu with `heading`. */
  label: string
  value: K
  options: readonly { value: K; label: string }[]
  onChange: (value: K) => void
  /** Shows the label at the top of the menu, where the button doesn't make plain what it chooses. */
  heading?: boolean
  disabled?: boolean
  title?: string
  className?: string
  children?: ReactNode
}) {
  const button = useRef<HTMLButtonElement>(null)
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const close = useCallback(() => setAnchor(null), [])
  const chosen = options.find((o) => o.value === value)?.label
  return (
    <>
      <button
        ref={button}
        type="button"
        aria-haspopup="menu"
        aria-expanded={!!anchor}
        aria-label={chosen ? `${label}: ${chosen}` : label}
        title={title}
        disabled={disabled}
        onClick={(e) => {
          e.stopPropagation()
          setAnchor(button.current)
        }}
        className={className ?? 'field flex items-center gap-2 text-left'}
      >
        {children ?? (
          <>
            <span className="min-w-0 flex-1 truncate">{chosen}</span>
            <ChevronDown size={14} className={clsx('shrink-0 text-faint transition-transform', anchor && 'rotate-180')} />
          </>
        )}
      </button>
      {anchor && (
        <PopMenu label={label} heading={heading} anchor={anchor} width="w-max min-w-44 sm:max-w-80" onClose={close}>
          {options.map((o) => (
            <PopMenuItem
              key={o.value}
              checked={o.value === value}
              onClick={() => {
                close()
                button.current?.focus({ preventScroll: true })
                if (o.value !== value) onChange(o.value)
              }}
            >
              {o.label}
            </PopMenuItem>
          ))}
        </PopMenu>
      )}
    </>
  )
}
