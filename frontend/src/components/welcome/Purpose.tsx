import { CreditCard, ListChecks, Mail, Plane, Receipt, Users, type LucideIcon } from 'lucide-react'

const JOINED: { from: LucideIcon; to: LucideIcon; text: string }[] = [
  { from: Mail, to: Plane, text: 'A booking email becomes a trip' },
  { from: Users, to: ListChecks, text: 'A meeting becomes tasks' },
  { from: CreditCard, to: Receipt, text: 'A payment finds its receipt' },
]

/** What Harbour is for, in a sentence and three examples. */
export function Purpose() {
  return (
    <>
      <p className="mt-2 animate-enter text-[1.625rem] leading-tight font-semibold tracking-[-0.02em] text-balance text-accent [animation-delay:60ms]">
        Make your information work for you
      </p>
      <p className="mt-3 animate-enter text-[0.9375rem] text-pretty text-muted [animation-delay:120ms]">
        All your notes, tasks, email, calendar and more connected and in one calm place. Everything only when it’s needed and easily
        searchable.
      </p>
      <ul className="mt-7 space-y-4">
        {JOINED.map(({ from: From, to: To, text }, i) => (
          <li key={text} className="flex animate-enter items-center gap-4" style={{ animationDelay: `${180 + i * 140}ms` }}>
            <span className="flex shrink-0 items-center" aria-hidden>
              <span className="grid size-10 place-items-center rounded-full bg-raised text-muted">
                <From size={18} strokeWidth={1.75} />
              </span>
              <span className="w-5 border-t-2 border-dotted border-accent/50" />
              <span
                className="grid size-10 animate-tick place-items-center rounded-full bg-accent-soft text-accent"
                style={{ animationDelay: `${520 + i * 140}ms` }}
              >
                <To size={18} strokeWidth={1.75} />
              </span>
            </span>
            <span className="text-[0.9375rem] font-medium">{text}</span>
          </li>
        ))}
      </ul>
    </>
  )
}
