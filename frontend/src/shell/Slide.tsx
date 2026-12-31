import clsx from 'clsx'
import type { ReactNode } from 'react'

/** A desktop column that eases to a new width, keeping its content at full size underneath so nothing reflows. */
export function Slide({ width, hidden, children }: { width: string; hidden: boolean; children: ReactNode }) {
  return (
    <div inert={hidden} className={clsx('flex shrink-0 overflow-hidden transition-[width] duration-500 ease-sheet', width)}>
      {children}
    </div>
  )
}
