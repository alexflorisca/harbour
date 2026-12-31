import clsx from 'clsx'
import { createContext, useContext, useState, type FormEvent, type MouseEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { isOnTop, sheetHost } from '../lib/leaving'
import { useSheetSwipe, type SwipeSides } from '../lib/useSheetSwipe'
import { useGiveBack } from '../lib/giveBack'
import { useKeepFocus } from '../lib/keepFocus'
import { trashPressed } from '../lib/shortcuts'
import { useEscape, useKeydown } from '../lib/useKeydown'

/** How many things are open under what is drawn here and including it, from the shell's `Overlays`. */
export const Depth = createContext<number | undefined>(undefined)

/**
 * A bottom sheet on phones and a dialog on desktop, on the one scrim.
 * Esc, a tap on the scrim or, on phones, sliding it down closes it. Pass `onSubmit` to make the sheet a form, which a
 * tap on the scrim leaves open once something is typed: on a phone that is how the keyboard is put away.
 */
export default function Sheet({
  label,
  onClose,
  size = 'md',
  bare,
  swipeToClose = true,
  sideways,
  onSubmit,
  onTrash,
  children,
}: {
  label: string
  onClose: () => void
  /** `md` for questions and small forms, `card` for one thing to read under its picture (an event), centred, `lg` for pickers and readers, `page` for something with a page
   * of its own (a note), always the same height so it doesn't jump, `wide` for columns to look over, `viewer` for a scan or picture that fills the screen. */
  size?: 'md' | 'card' | 'lg' | 'page' | 'wide' | 'viewer'
  /** Leave out the padding, for sheets with their own header and scrolling list. */
  bare?: boolean
  /** On phones, sliding the sheet down closes it. Turn it off while closing would lose something typed, chosen or recorded. */
  swipeToClose?: boolean
  /** On a touch screen, what sliding the sheet to either side does. Off along with `swipeToClose`. */
  sideways?: SwipeSides
  onSubmit?: (e: FormEvent<HTMLFormElement>) => void
  /** What ⌘⌫ does: moves what is open to the trash. */
  onTrash?: () => void
  children: ReactNode
}) {
  const depth = useContext(Depth)
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  // With several open, Escape is for the one on top.
  useEscape(() => (panel && isOnTop(panel) ? onClose() : false))
  useKeydown((e) => {
    if (!onTrash || !panel || !isOnTop(panel) || document.querySelector('[role="menu"]') || !trashPressed(e)) return
    e.preventDefault()
    onTrash()
  })
  useGiveBack(panel)
  useKeepFocus(panel)
  useSheetSwipe(panel, panel?.parentElement ?? null, swipeToClose, onClose, sideways)
  const props = {
    ref: setPanel,
    role: 'dialog',
    'aria-modal': true,
    'aria-label': label,
    onMouseDown: (e: MouseEvent) => e.stopPropagation(),
    className: clsx(
      'max-md:animate-sheet md:animate-pop flex w-full flex-col rounded-t-3xl bg-panel shadow-float md:rounded-2xl',
      size === 'page'
        ? 'h-[94dvh] max-w-3xl md:h-full md:max-h-[56rem]'
        : size === 'viewer'
          ? 'max-h-[94vh] max-w-3xl md:max-h-full'
          : size === 'wide'
            ? 'max-h-[92vh] max-w-5xl md:max-h-full'
            : size === 'lg'
              ? 'max-h-[92vh] max-w-2xl md:max-h-[min(80vh,100%)]'
              : size === 'card'
                ? 'max-h-[85vh] max-w-xl md:max-h-[min(85vh,100%)]'
                : 'max-h-[85vh] max-w-md md:max-h-[min(85vh,100%)]',
      bare ? 'pb-[env(safe-area-inset-bottom)] md:pb-0' : 'p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] md:pb-5',
    ),
  } as const
  const body = (
    <>
      {/* The handle says the sheet can be slid down, so it goes while it can't, leaving its space. */}
      <div
        aria-hidden
        className={clsx(
          'relative z-10 mx-auto mb-3 h-[5px] w-9 shrink-0 rounded-full bg-line md:hidden',
          bare ? 'mt-2.5' : '-mt-2',
          !swipeToClose && 'invisible',
        )}
      />
      {children}
    </>
  )
  // Above the floating add button and the drawer, wherever the page sits.
  return createPortal(
    <div
      data-depth={depth}
      className={clsx(
        'group/scrim scrim animate-fade fixed inset-0 z-[60] flex items-end justify-center',
        size === 'md' || size === 'lg' ? 'md:items-start md:p-4 md:pt-[12vh]' : 'md:items-center md:p-6',
      )}
      onMouseDown={() => (swipeToClose || !onSubmit) && onClose()}
    >
      <div {...props}>
        {onSubmit ? (
          <form onSubmit={onSubmit} className="contents">
            {body}
          </form>
        ) : (
          body
        )}
      </div>
      {/* After the panel, which has to come first (lib/leaving.ts), and drawn under it. */}
      {sideways && <SideHints sides={sideways} />}
    </div>,
    sheetHost(),
  )
}

/** What letting go would do, in the space a sheet slid sideways leaves. It fills with colour once it would. */
function SideHints({ sides }: { sides: SwipeSides }) {
  return (['right', 'left'] as const).map((to) => {
    const side = sides[to]
    return (
      side && (
        <div
          key={to}
          aria-hidden
          className={clsx(
            'pointer-events-none absolute top-(--swipe-y) left-(--swipe-x) -z-10 flex -translate-1/2 scale-75 flex-col items-center gap-1.5 text-xs font-medium text-ink opacity-0 transition duration-200 ease-out group-data-[armed=true]/scrim:scale-100',
            to === 'right' ? 'group-data-[swiping=right]/scrim:opacity-100' : 'group-data-[swiping=left]/scrim:opacity-100',
          )}
        >
          <span className="grid size-12 place-items-center rounded-full bg-panel text-ink shadow-float transition-colors duration-150 group-data-[armed=true]/scrim:bg-accent group-data-[armed=true]/scrim:text-white">
            {side.icon}
          </span>
          {side.label}
        </div>
      )
    )
  })
}
