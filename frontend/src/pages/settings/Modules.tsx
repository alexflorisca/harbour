import { LayoutGrid } from 'lucide-react'
import { useModuleSwitch } from '../../lib/useModuleSwitch'
import { optionalModules } from '../../modules'
import { Card, Switch } from './parts'

export function Modules({ off }: { off: string[] | undefined }) {
  const change = useModuleSwitch()
  return (
    <Card
      icon={<LayoutGrid size={18} />}
      title="Modules"
      description="Choose what Harbour shows. Notes, Tasks and Calendar are always here."
    >
      <ul className="-my-1 divide-y divide-line/70">
        {optionalModules.map((m) => {
          const s = m.optional!
          const on = !!off && !off.includes(m.name)
          return (
            <li key={m.name} className="flex items-center gap-3 py-3">
              <s.icon size={18} className="shrink-0 text-muted" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{s.label}</p>
                <p className="text-sm text-muted">{s.description}</p>
              </div>
              <Switch
                label={s.label}
                on={on}
                disabled={!off}
                onChange={(next) => {
                  change.mutate({ name: m.name, on: next })
                }}
              />
            </li>
          )
        })}
      </ul>
      <p className="pt-1 text-xs text-faint">
        Turning a module off hides it everywhere. Nothing is deleted, so turning it back on brings it all back.
      </p>
    </Card>
  )
}
