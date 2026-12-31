import clsx from 'clsx'
import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import MenuButton from './MenuButton'
import SearchButton from './SearchButton'

/**
 * The header every page opens with: the menu button on phones, the page's icon on desktop,
 * a large title, quiet actions on the right with search always last, and an optional second row (tabs).
 * Pass `hairline` from useScrolledHairline so the divider appears once content scrolls beneath it.
 */
export default function PageHeader({
  title,
  icon: Icon,
  hairline = 'border-b border-transparent md:border-line',
  ground = 'panel',
  clear,
  beside,
  actions,
  children,
}: {
  title: ReactNode
  icon?: LucideIcon
  hairline?: string
  /** The page's ground: `bg` for pages of cards, `panel` for lists. The header is `panel` on desktop either way. */
  ground?: 'panel' | 'bg'
  /** Lets the picture behind the page through (`Backdrop`). */
  clear?: boolean
  /** Right after the title: a `HeaderPicker` that narrows the whole page. */
  beside?: ReactNode
  actions?: ReactNode
  children?: ReactNode
}) {
  return (
    <header
      className={clsx(
        'shrink-0 px-4 pt-[calc(0.75rem+env(safe-area-inset-top))] pb-3 transition-[border-color] md:pt-3',
        ground === 'bg' && !clear && 'md:bg-panel',
        children && 'space-y-3',
        clear ? 'relative border-b border-transparent' : hairline,
      )}
    >
      <div className="flex min-h-8 items-center gap-2">
        <MenuButton />
        {Icon && <Icon size={16} className="hidden shrink-0 text-accent md:block" />}
        <h1 className={clsx('page-title', beside ? 'mr-1 shrink-0' : 'min-w-0 truncate')}>{title}</h1>
        {beside}
        <div className="ml-auto flex shrink-0 items-center gap-1">
          {actions}
          <SearchButton />
        </div>
      </div>
      {children}
    </header>
  )
}

/**
 * A quiet header action: muted text on no fill that lifts to `raised` on hover. `primary` fills it with the accent, for
 * the one thing a page is there to start.
 * With a label it is a small pill; without one, a round icon button. Labels hide on narrow phones when `compact`.
 */
export function HeaderButton({
  icon: Icon,
  label,
  onClick,
  title,
  busy,
  active,
  disabled,
  compact,
  primary,
  href,
  ...rest
}: {
  icon: LucideIcon
  label?: string
  onClick?: () => void
  title?: string
  /** Spins the icon while something runs (refresh, sync). */
  busy?: boolean
  /** Marks a toggle that is on. */
  active?: boolean
  disabled?: boolean
  compact?: boolean
  primary?: boolean
  href?: string
  'aria-label'?: string
  'aria-pressed'?: boolean
  'aria-expanded'?: boolean
}) {
  const className = clsx(
    'flex h-8 items-center justify-center gap-1.5 rounded-full text-xs font-medium disabled:opacity-40',
    label ? 'px-3' : 'w-8',
    primary
      ? 'btn-accent bg-accent text-white'
      : ['press transition hover:bg-raised hover:text-ink disabled:hover:bg-transparent', active ? 'text-accent' : 'text-muted'],
  )
  const body = (
    <>
      <Icon
        className={clsx('shrink-0', !label ? 'size-5 md:size-4' : compact ? 'size-5 sm:size-3.5' : 'size-3.5', busy && 'animate-spin')}
      />
      {label && <span className={clsx(compact && 'hidden sm:inline')}>{label}</span>}
    </>
  )
  const aria = rest['aria-label'] ?? (label ? undefined : title)
  if (href)
    return (
      <a href={href} target="_blank" rel="noreferrer" title={title} aria-label={aria} className={className}>
        {body}
      </a>
    )
  return (
    <button type="button" onClick={onClick} title={title} disabled={disabled} {...rest} aria-label={aria} className={className}>
      {body}
    </button>
  )
}
