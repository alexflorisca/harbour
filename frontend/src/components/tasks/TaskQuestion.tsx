import type { MouseEvent, ReactNode } from 'react'

export interface TaskAnswer {
  label: string
  /** Given the button, to open a menu by. */
  onClick: (by: HTMLElement) => void
}

/** A tap that gives the row focus shows its other controls, which would push these from under the finger before it ends. */
export const keepsStill = (e: MouseEvent) => e.preventDefault()

/** Something a task asks, under its words: one sentence and up to three answers, each a tap. A row asks one at a time. */
export function TaskQuestion({ children, choices }: { children: ReactNode; choices: TaskAnswer[] }) {
  return (
    <div onMouseDown={keepsStill} className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-xs text-muted max-md:-mr-9">
      <span className="min-w-0">{children}</span>
      {/* Together, so one isn't left alone on the next line. */}
      <span className="flex flex-wrap gap-1.5">
        {choices.map((c) => (
          <button key={c.label} onClick={(e) => c.onClick(e.currentTarget)} className="btn-outline btn-small md:py-0.5">
            {c.label}
          </button>
        ))}
      </span>
    </div>
  )
}
