import clsx from 'clsx'
import { useState, type ReactNode } from 'react'
import { useKeepFocus } from '../lib/keepFocus'
import { useEscape } from '../lib/useKeydown'

/** The sidebar on a phone: slides in from the left, over the page. */
export function Drawer({ open, onClose, children }: { open: boolean; onClose: () => void; children: ReactNode }) {
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useEscape(onClose, open)
  useKeepFocus(panel, open, true)
  return (
    <>
      <div
        className={clsx('fixed inset-0 z-40 scrim transition-opacity duration-500', open ? 'opacity-100' : 'pointer-events-none opacity-0')}
        onClick={onClose}
      />
      <div
        ref={setPanel}
        role={open ? 'dialog' : undefined}
        aria-modal={open || undefined}
        aria-label={open ? 'Menu' : undefined}
        className={clsx(
          'fixed inset-y-0 left-0 z-50 flex w-[85vw] max-w-80 transition-[translate,box-shadow] duration-500 ease-sheet',
          open ? 'translate-x-0 shadow-float' : '-translate-x-full',
        )}
        inert={!open}
      >
        {children}
      </div>
    </>
  )
}
