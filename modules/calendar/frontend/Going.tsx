import clsx from 'clsx'
import type { Answer } from './api'

/** Yes, Maybe or No to an invitation, with the answer already given lit. */
export default function Going({
  answer,
  onAnswer,
  className,
}: {
  answer: Answer | 'none'
  onAnswer: (a: Answer) => void
  className?: string
}) {
  return (
    <div className={clsx('flex items-center gap-1.5', className)} role="group" aria-label="Are you going?">
      <span className="mr-auto text-sm text-muted">Going?</span>
      {(['yes', 'maybe', 'no'] as const).map((a) => (
        <button
          key={a}
          aria-pressed={answer === a}
          onClick={() => answer !== a && onAnswer(a)}
          className={clsx(
            'press rounded-full px-4 py-1.5 text-sm font-medium transition',
            answer === a ? 'bg-accent-soft text-accent' : 'bg-raised text-muted hover:text-ink',
          )}
        >
          {{ yes: 'Yes', maybe: 'Maybe', no: 'No' }[a]}
        </button>
      ))}
    </div>
  )
}
