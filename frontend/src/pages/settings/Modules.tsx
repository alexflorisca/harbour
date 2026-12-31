import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LayoutGrid } from 'lucide-react'
import { toast } from 'sonner'
import { api, type Capabilities } from '../../api'
import { optionalModules } from '../../modules'
import { Card, Switch } from './parts'

export function Modules({ off }: { off: string[] | undefined }) {
  const qc = useQueryClient()
  const change = useMutation({
    mutationFn: ({ name, on }: { name: string; on: boolean }) => api.setModuleOn(name, on),
    onMutate: ({ name, on }) => {
      // Shown at once: the switch, and the sidebar and Home with it.
      qc.setQueryData<Capabilities>(
        ['capabilities'],
        (c) => c && { ...c, modules_off: on ? c.modules_off.filter((n) => n !== name) : [...c.modules_off, name] },
      )
    },
    onSuccess: ({ modules_off }) => {
      qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, modules_off })
      qc.invalidateQueries({ queryKey: ['brief'] })
    },
    onError: (e) => {
      qc.invalidateQueries({ queryKey: ['capabilities'] })
      toast.error('Couldn’t change that', { description: (e as Error).message })
    },
  })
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
