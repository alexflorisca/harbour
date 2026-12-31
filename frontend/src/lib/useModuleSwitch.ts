import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Capabilities } from '../api'

const KEY = ['module-switch']

/** Turns a module on or off, for Settings and the welcome. */
export function useModuleSwitch() {
  const qc = useQueryClient()
  return useMutation({
    mutationKey: KEY,
    // One after another, so switches flicked quickly don't undo each other.
    scope: { id: 'modules' },
    mutationFn: ({ name, on }: { name: string; on: boolean }) => api.setModuleOn(name, on),
    onMutate: ({ name, on }) => {
      void qc.cancelQueries({ queryKey: ['capabilities'] })
      // Shown at once: the switch, and the sidebar and Home with it.
      qc.setQueryData<Capabilities>(
        ['capabilities'],
        (c) => c && { ...c, modules_off: on ? c.modules_off.filter((n) => n !== name) : [...c.modules_off, name] },
      )
    },
    onSuccess: ({ modules_off }) => {
      // With more on their way, the server's answer is behind what is shown.
      if (qc.isMutating({ mutationKey: KEY }) === 1) qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, modules_off })
      qc.invalidateQueries({ queryKey: ['brief'] })
    },
    onError: (e) => {
      qc.invalidateQueries({ queryKey: ['capabilities'] })
      toast.error('Couldn’t change that', { description: (e as Error).message })
    },
  })
}
