// Small pieces shared by the Settings tabs.
import clsx from 'clsx'
import { Check, Copy, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { copyText } from '../../lib/copy'

export function Card({
  icon,
  title,
  description,
  children,
}: {
  icon: ReactNode
  title: string
  description: ReactNode
  children: ReactNode
}) {
  return (
    <section className="rounded-2xl bg-panel shadow-card">
      <div className="flex gap-3 border-b border-line/70 px-4 py-4 md:px-5">
        <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">{icon}</div>
        <div>
          <h2 className="font-semibold tracking-tight">{title}</h2>
          <p className="text-sm text-muted">{description}</p>
        </div>
      </div>
      <div className="space-y-4 px-4 py-4 md:px-5">{children}</div>
    </section>
  )
}

export function Switch({
  label,
  on,
  disabled,
  onChange,
}: {
  label: string
  on: boolean
  disabled?: boolean
  onChange: (on: boolean) => void
}) {
  return (
    <button
      role="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={clsx(
        'tap relative h-6 w-10 shrink-0 rounded-full transition-colors duration-300 disabled:opacity-50',
        on ? 'bg-accent' : 'bg-faint',
      )}
    >
      <span
        aria-hidden
        className={clsx(
          'absolute top-0.5 left-0.5 size-5 rounded-full bg-white shadow-card transition-transform duration-300 ease-sheet',
          on && 'translate-x-4',
        )}
      />
    </button>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-1 text-xs font-medium text-muted">{label}</div>
      {children}
    </div>
  )
}

export function CodeCopy({ text, block }: { text: string; block?: boolean }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    if (!(await copyText(text))) return
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  if (!block) {
    return (
      <button onClick={copy} className="rounded bg-raised px-1 text-left font-mono text-xs break-all text-ink hover:bg-line" title="Copy">
        {text} {copied && <Check size={11} strokeWidth={3} className="inline animate-tick text-accent" />}
      </button>
    )
  }
  return (
    <div className="flex items-start rounded-lg bg-raised">
      <pre tabIndex={0} className="fade-ends min-w-0 flex-1 overflow-x-auto px-3 py-2 font-mono text-xs leading-relaxed">{text}</pre>
      <button
        onClick={copy}
        className="tap relative m-1 shrink-0 rounded-lg p-1.5 text-faint hover:bg-line hover:text-ink"
        aria-label="Copy"
      >
        {copied ? <Check size={13} className="animate-tick text-accent" /> : <Copy size={13} />}
      </button>
    </div>
  )
}

export function Status({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <div className="rounded-lg bg-raised px-3 py-2">
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="mt-0.5 flex items-center gap-1.5">
        {ok ? <Check size={13} className="text-accent" /> : <X size={13} className="text-faint" />}
        {value}
      </dd>
    </div>
  )
}
