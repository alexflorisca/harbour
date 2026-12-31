import type { ReactNode } from 'react'

const PILL = 'btn-fix ml-auto shrink-0'

/** Something wrong with an account, with what puts it right beside it. */
export function Problem({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2 rounded-xl bg-accent-soft px-3 py-2 text-sm">{children}</div>
}

export function ReconnectButton({ onClick }: { onClick: () => void }) {
  return (
    <button onClick={onClick} className={PILL}>
      Reconnect
    </button>
  )
}

export function FixLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" className={PILL}>
      {children}
    </a>
  )
}
