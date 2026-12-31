import clsx from 'clsx'
import type { ReactNode } from 'react'

/**
 * Opens and closes its children by animating their height, with the rows arriving one after another.
 * Children stay mounted while closed so closing can animate too; `inert` keeps them out of tab order.
 */
export default function Collapse({ open, className, children }: { open: boolean; className?: string; children: ReactNode }) {
  return (
    <div
      data-open={open}
      inert={!open}
      className={clsx(
        'collapse-body grid transition-[grid-template-rows,opacity] duration-500 ease-sheet',
        open ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0',
      )}
    >
      <div className="min-h-0 overflow-hidden">
        <div className={clsx('cascade', className)}>{children}</div>
      </div>
    </div>
  )
}
