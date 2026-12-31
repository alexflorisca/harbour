import clsx from 'clsx'
import { Check } from 'lucide-react'
import { useModuleSwitch } from '../../lib/useModuleSwitch'
import { optionalModules } from '../../modules'

const place = (m: (typeof optionalModules)[number]) => m.links?.[0]?.position ?? Infinity
/** As they come in the sidebar. */
const parts = [...optionalModules].sort((a, b) => place(a) - place(b))

/** Which parts of Harbour to have. They're all on to begin with, and each is turned off or on with a tap. */
export function Parts({ off }: { off: string[] }) {
  const change = useModuleSwitch()
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(8.9rem,100%),1fr))] gap-3">
      {parts.map((m, i) => {
        const { icon: Icon, label } = m.optional!
        const on = !off.includes(m.name)
        return (
          <li key={m.name} className="animate-enter" style={{ animationDelay: `${120 + i * 50}ms` }}>
            <button
              aria-pressed={on}
              onClick={() => change.mutate({ name: m.name, on: !on })}
              className={clsx(
                'press flex w-full items-center gap-2.5 rounded-2xl border px-3 py-3.5 lg:px-4 text-left text-[0.9375rem] font-medium',
                on ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink',
              )}
            >
              <Icon size={20} strokeWidth={1.75} className="shrink-0" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{label}</span>
              {on && <Check size={16} strokeWidth={2.5} className="shrink-0 animate-tick" aria-hidden />}
            </button>
          </li>
        )
      })}
    </ul>
  )
}
